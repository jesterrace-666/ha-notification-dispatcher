"""Notification routing logic."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import time
import hashlib
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_CONTINUE_ON_ERROR,
    ATTR_DATA,
    ATTR_DISPATCHER_TARGET_KEY,
    ATTR_DRY_RUN,
    ATTR_ENTITY_ID,
    ATTR_MESSAGE,
    ATTR_NOTIFICATION_ID,
    ATTR_RECIPIENTS,
    ATTR_TARGET,
    ATTR_TARGET_ALL,
    ATTR_TITLE,
    ATTR_TYPE,
    CONF_ALLOW_WEEKDAYS,
    CONF_ALLOW_WEEKENDS,
    CONF_ALWAYS_NOTIFY,
    CONF_DAY_WINDOWS,
    CONF_DND_ENABLED,
    CONF_DND_END,
    CONF_DND_START,
    CONF_DND_WINDOW,
    CONF_ENABLED_TYPES,
    CONF_GROUP_ID,
    CONF_GROUP_MEMBERS,
    CONF_GROUPS,
    CONF_NAME,
    CONF_DEVICE_BINDINGS,
    CONF_NOTIFY_TARGETS,
    CONF_ONLY_WHEN_HOME,
    CONF_PERSON_ENTITY_ID,
    CONF_PROFILE_ID,
    CONF_PROFILES,
    CONF_TARGET_KEY,
    CONF_WEEKDAY_END,
    CONF_WEEKDAY_START,
    CONF_WEEKDAY_WINDOW,
    CONF_WEEKEND_END,
    CONF_WEEKEND_START,
    CONF_WEEKEND_WINDOW,
    DEFAULT_DND_END,
    DEFAULT_DND_START,
    DEFAULT_DND_WINDOW,
    DEFAULT_NOTIFICATION_TYPE,
    DEFAULT_WEEKDAY_END,
    DEFAULT_WEEKDAY_START,
    DEFAULT_WEEKDAY_WINDOW,
    DEFAULT_WEEKEND_WINDOW,
    NOTIFICATION_TYPES,
    SYSTEM_GROUP_FALLBACK_ID,
    SYSTEM_GROUP_FALLBACK_TARGET_KEY,
    SYSTEM_TARGET_HOME_ASSISTANT_PERSISTENT_KEY,
    TARGET_ALL,
    TYPE_CRITICAL,
    TYPE_INFO,
    TYPE_LIVE,
    TYPE_REMINDER,
    TYPE_WARNING,
    WEEKDAYS,
)
from .history import Delivery, DispatchNote, NotificationHistory, linked_user_id
from .live import LiveActivities, LiveRequest, supports_live
from .presentation import Audience, compact_title, is_notification_message, mobile_body
from .push_actions import PushActions, endpoint

_LOGGER = logging.getLogger(__name__)
TARGET_ALL_ALIASES = {TARGET_ALL, "alle"}
TARGET_PERSISTENT_ALIASES = {
    SYSTEM_TARGET_HOME_ASSISTANT_PERSISTENT_KEY,
    "home_assistant",
    "system",
    "permanent_notification",
    "persistent_notification",
    "global_notification",
}

FALLBACK_DELIVERY_REASONS = {
    "day_disabled",
    "outside_day_window",
    "person_not_home",
    "weekday_disabled",
    "outside_weekday_window",
    "weekend_disabled",
    "outside_weekend_window",
    "dnd_active",
}


@dataclass(frozen=True)
class DeliveryDecision:
    """A delivery decision for one profile."""

    should_deliver: bool
    reason: str


class NotificationDispatcher:
    """Dispatch notifications according to person profile rules."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        history: NotificationHistory | None = None,
    ) -> None:
        """Initialize the dispatcher."""
        self.hass = hass
        self.entry = entry
        self.history = history
        self.live = LiveActivities(hass, entry.entry_id)
        self.actions = PushActions(self, history) if history is not None else None

    async def async_send(self, call_data: dict[str, Any]) -> dict[str, Any]:
        """Send a notification according to configured profiles."""
        notification_type = str(
            call_data.get(ATTR_TYPE, DEFAULT_NOTIFICATION_TYPE)
        ).lower()
        if notification_type not in NOTIFICATION_TYPES:
            raise ServiceValidationError(
                f"Unsupported notification type: {notification_type}"
            )

        target_keys = _target_keys_from_call(self.hass, call_data, notification_type)
        if "notification_icon" in call_data or "icon_color" in call_data:
            data = dict(_coerce_payload_data(call_data.get(ATTR_DATA)))
            if icon := call_data.get("notification_icon"):
                data["notification_icon"] = icon
            if color := call_data.get("icon_color"):
                accent = "#{:02X}{:02X}{:02X}".format(*color)
                data.update(notification_icon_color=accent, color=accent)
            call_data = {**call_data, ATTR_DATA: data}

        if notification_type != TYPE_LIVE:
            if any(k in call_data for k in ("live_id", "live_mode", "live_progress", "live_remaining")) or (
                _coerce_payload_data(call_data.get(ATTR_DATA)).get("live_update")
            ):
                raise ServiceValidationError("Live activity options require type: live")
            return await self._async_dispatch(call_data, notification_type, target_keys)

        request = LiveRequest.from_call(
            self.entry.entry_id, self._live_audience(target_keys), call_data
        )
        dry_run = bool(call_data.get(ATTR_DRY_RUN, False))
        async with self.live.lock:
            if self.live.closed:
                raise ServiceValidationError("Notification Dispatcher entry is not loaded")
            if request.ending:
                return await self._async_finish_live(request, call_data, target_keys, dry_run)
            if not dry_run:
                await self.live.async_clear_disabled(self._live_owner_disabled)
            self.live.continue_activity(request)
            try:
                return await self._async_dispatch(call_data, notification_type, target_keys, request)
            finally:
                if not dry_run:
                    await self.live.async_remember(request)

    def _live_owner_disabled(self, owner: str) -> bool:
        return any(
            TYPE_LIVE not in p.get(CONF_ENABLED_TYPES, ())
            and linked_user_id(self.hass, p.get(CONF_PERSON_ENTITY_ID, "")) == owner
            for p in self.entry.options.get(CONF_PROFILES, ())
        )

    async def async_refresh_live(self) -> None:
        async with self.live.lock:
            if not self.live.closed:
                await self.live.async_clear_disabled(self._live_owner_disabled)

    async def _async_finish_live(
        self, request: LiveRequest, call: dict, target_keys: list[str], dry_run: bool,
    ) -> dict:
        row = self.live.active.get(request.tag, {})
        people = row.get("people", {})
        if people and not dry_run:
            # Claim completion before calling external services. A duplicate end or
            # a restart during cleanup must never replay a personal notification.
            del row["people"]
            await self.live.store.async_save(self.live.active)
        result = await self.live.async_end(
            request.tag, dry_run=dry_run,
            continue_on_error=bool(call.get(ATTR_CONTINUE_ON_ERROR, True)),
        )
        message = str(call.get(ATTR_MESSAGE) or "").strip()
        if not people or not is_notification_message(message):
            return result
        lang = self.hass.config.language or "en"
        appearance = row.get("appearance", {}) | request.payload
        completion = await self._async_dispatch(
            {
                ATTR_TITLE: request.title or row["title"],
                ATTR_MESSAGE: message or ("Vorgang beendet." if lang.startswith("de") else "Activity ended."),
                ATTR_DATA: {k: appearance[k] for k in ("notification_icon", "notification_icon_color", "color") if k in appearance},
                ATTR_DRY_RUN: dry_run,
                ATTR_CONTINUE_ON_ERROR: call.get(ATTR_CONTINUE_ON_ERROR, True),
            },
            TYPE_INFO, target_keys, completion_people=people,
        )
        for key in completion:
            result[key].extend(completion[key])
        return result

    async def _async_dispatch(
        self, call_data: dict, notification_type: str, target_keys: list[str],
        live: LiveRequest | None = None,
        *, completion_people: dict | None = None,
    ) -> dict[str, Any]:
        message = str(call_data.get(ATTR_MESSAGE, "")).strip()
        if not message:
            raise ServiceValidationError("Message must not be empty")
        persistent_requested = _persistent_target_requested(target_keys)
        profile_target_keys = _profile_target_keys(target_keys)
        try:
            profiles = self._select_profiles(profile_target_keys, notification_type) if profile_target_keys else []
        except ServiceValidationError:
            if completion_people is None:
                raise
            profiles = []  # Removed group members cannot inherit a completion.
        if completion_people is not None:
            persistent_requested = False
            profiles = [
                p for p in profiles if TYPE_LIVE not in p.get(CONF_ENABLED_TYPES, ())
                and completion_people.get(p.get(CONF_PROFILE_ID)) == [
                    p.get(CONF_PERSON_ENTITY_ID), linked_user_id(self.hass, p.get(CONF_PERSON_ENTITY_ID, "")),
                ]
            ]
            if not profiles:
                return {"sent": [], "skipped": [], "failed": [], "persistent": []}

        should_send_persistent = (
            notification_type in {TYPE_WARNING, TYPE_CRITICAL} or persistent_requested
        )
        if not profiles and not should_send_persistent:
            raise ServiceValidationError("No matching notification profiles configured")

        raw_title = call_data.get(ATTR_TITLE)
        if notification_type == TYPE_CRITICAL or TARGET_ALL in profile_target_keys:
            audience, group_labels = Audience.ALL, {}
        else:
            audience = Audience.MULTIPLE if len(profiles) > 1 else Audience.PERSONAL
            group_labels = _addressed_group_labels(self.entry, profile_target_keys)
        extra_data = _coerce_payload_data(call_data.get(ATTR_DATA))
        dry_run = bool(call_data.get(ATTR_DRY_RUN, False))
        continue_on_error = bool(call_data.get(ATTR_CONTINUE_ON_ERROR, True))

        result: dict[str, list[dict[str, Any]]] = {
            "sent": [],
            "skipped": [],
            "failed": [],
            "persistent": [],
        }
        if live:
            result["waiting"] = [
                {"profile": _profile_name(p)} for p in profiles
                if TYPE_LIVE not in p.get(CONF_ENABLED_TYPES, ())
                and TYPE_INFO in p.get(CONF_ENABLED_TYPES, ())
            ]
        note = DispatchNote(
            dt_util.utcnow().isoformat(), notification_type, str(raw_title or ""), message,
            allow_panel_actions=call_data.get("_allow_panel_actions", False),
            **({
                "id": live.row_id,
                "progress": int(call_data["live_progress"]) if "live_progress" in call_data else None,
                "remaining": int(call_data["live_remaining"].total_seconds()) if "live_remaining" in call_data else None,
            } if live else {}),
        )
        # Bind owners before any service awaits; later person/account edits cannot
        # transfer an earlier dispatch to another user's inbox.
        owners = {
            entity_id: linked_user_id(self.hass, entity_id)
            for profile in self.entry.options.get(CONF_PROFILES, [])
            if (entity_id := profile.get(CONF_PERSON_ENTITY_ID))
        }
        direct = [
            Delivery(p, owners.get(p.get(CONF_PERSON_ENTITY_ID))) for p in profiles
        ]
        if live:
            live.people = {
                r.profile[CONF_PROFILE_ID]: [r.profile.get(CONF_PERSON_ENTITY_ID), r.owner]
                for r in direct if r.profile.get(CONF_PROFILE_ID)
            }
        routes = list(direct)
        blocked: list[Delivery] = []
        system_attempted = False

        async def send_system_once() -> bool:
            """Share one HA bell entry across automatic, selected, and profile targets."""
            nonlocal system_attempted
            if system_attempted:
                return bool(result["persistent"])
            system_attempted = True
            notification_id = live.tag if live else _persistent_notification_id(notification_type, raw_title)
            delivery = {
                "target": "persistent_notification.create",
                ATTR_NOTIFICATION_ID: notification_id,
            }
            if dry_run:
                result["persistent"].append({**delivery, "dry_run": True})
                return True

            try:
                await self._async_send_persistent_notification(
                    title=compact_title(Audience.SYSTEM, note.kind, note.title),
                    message=message,
                    notification_id=notification_id,
                )
            except Exception as err:
                result["failed"].append({**delivery, "error": str(err)})
                if not continue_on_error:
                    raise
                return False
            else:
                if live:
                    live.bell = True
                result["persistent"].append(delivery)
                return True

        try:
            if should_send_persistent:
                await send_system_once()
            payload_data = live.payload if live else _deep_merge(
                _default_payload_data(notification_type), extra_data
            )
            for route in direct:
                route.groups = group_labels.get(route.profile.get(CONF_PROFILE_ID), "")
                route.scope = (Audience.GROUP if route.groups else audience).name.lower()
                decision = self._delivery_decision(route.profile, notification_type)
                if not decision.should_deliver:
                    route.reason = decision.reason
                    result["skipped"].append(
                        {
                            "profile": _profile_name(route.profile),
                            "reason": decision.reason,
                        }
                    )
                    if decision.reason in FALLBACK_DELIVERY_REASONS and completion_people is None:
                        route.fallback = "not_attempted"
                        blocked.append(route)
                    continue
                await self._async_send_profile(
                    result=result,
                    route=route,
                    note=note,
                    audience=Audience.GROUP if route.groups else audience,
                    detail=route.groups,
                    payload_data=payload_data,
                    live=live,
                    completion=completion_people is not None,
                    send_system_once=send_system_once,
                    dry_run=dry_run,
                    continue_on_error=continue_on_error,
                )
            if blocked:
                await self._async_send_fallback(
                    result=result,
                    routes=routes,
                    note=note,
                    blocked=blocked,
                    owners=owners,
                    payload_data=payload_data,
                    live=live,
                    send_system_once=send_system_once,
                    dry_run=dry_run,
                    continue_on_error=continue_on_error,
                )
        finally:
            if self.history is not None and not dry_run:
                self.history.record(routes, note)

        _LOGGER.debug("Notification dispatcher result: %s", result)
        return result

    def _live_audience(self, target_keys: list[str]) -> list[str]:
        """Keep editor and YAML aliases equivalent without expanding a changing group."""
        keys = set(_profile_target_keys(target_keys))
        if not keys:
            return ["system"]
        if TARGET_ALL in keys:
            return [TARGET_ALL]
        audience = set()
        for profile in self.entry.options.get(CONF_PROFILES, []):
            aliases = {_normalize_target_key(profile.get(field)) for field in (
                CONF_PROFILE_ID, CONF_NAME, CONF_PERSON_ENTITY_ID, CONF_TARGET_KEY
            )}
            if keys & aliases:
                audience.add(f"person:{profile.get(CONF_PROFILE_ID) or _profile_target_key(profile)}")
        for group in self.entry.options.get(CONF_GROUPS, []):
            if keys & _group_target_keys(group):
                audience.add(f"group:{group.get(CONF_GROUP_ID) or _normalize_target_key(group.get(CONF_NAME))}")
        return sorted(audience or keys)

    def _select_profiles(
        self, target_keys: list[str], notification_type: str
    ) -> list[dict[str, Any]]:
        """Return profiles matching the requested recipients."""
        profiles = list(self.entry.options.get(CONF_PROFILES, []))

        if notification_type == TYPE_CRITICAL or set(target_keys) & TARGET_ALL_ALIASES:
            return profiles

        matched: list[dict[str, Any]] = []
        matched_keys: set[str] = set()
        requested_keys = set(target_keys)
        group_member_ids, matched_group_keys = self._group_member_ids(requested_keys)

        for profile in profiles:
            keys = {
                str(profile.get(CONF_PROFILE_ID, "")).casefold(),
                str(profile.get(CONF_NAME, "")).casefold(),
                str(profile.get(CONF_PERSON_ENTITY_ID, "")).casefold(),
                _profile_target_key(profile),
            }
            profile_matches = requested_keys & keys
            if profile_matches or profile.get(CONF_PROFILE_ID) in group_member_ids:
                matched.append(profile)
                matched_keys.update(profile_matches)

        if not matched:
            if matched_group_keys:
                raise ServiceValidationError(
                    f"Notification group has no configured people: "
                    f"{', '.join(sorted(matched_group_keys))}"
                )
            raise ServiceValidationError(
                f"Unknown notification target: {', '.join(target_keys)}"
            )

        unknown = requested_keys - matched_keys - matched_group_keys
        if unknown:
            _LOGGER.warning(
                "Skipping unknown notification targets: %s",
                ", ".join(sorted(unknown)),
            )

        return matched

    def _group_member_ids(self, requested_keys: set[str]) -> tuple[set[str], set[str]]:
        """Return profile ids selected by matching groups."""
        member_ids: set[str] = set()
        matched_group_keys: set[str] = set()

        for group in self.entry.options.get(CONF_GROUPS, []):
            group_keys = _group_target_keys(group)
            matches = requested_keys & group_keys
            if not matches:
                continue
            matched_group_keys.update(matches)
            member_ids.update(
                str(member_id)
                for member_id in _ensure_list(group.get(CONF_GROUP_MEMBERS))
                if str(member_id)
            )

        return member_ids, matched_group_keys

    def _delivery_decision(
        self, profile: dict[str, Any], notification_type: str, *,
        personal_repeat: bool = False,
    ) -> DeliveryDecision:
        """Decide whether a profile should receive the notification."""
        if notification_type == TYPE_CRITICAL and not personal_repeat:
            return DeliveryDecision(True, "critical")

        enabled_types = set(_ensure_list(profile.get(CONF_ENABLED_TYPES)))
        if notification_type != TYPE_CRITICAL and notification_type not in enabled_types:
            return DeliveryDecision(False, "type_not_enabled")

        if profile.get(CONF_ONLY_WHEN_HOME, False) and not self._is_home(profile):
            return DeliveryDecision(False, "person_not_home")

        if profile.get(CONF_ALWAYS_NOTIFY, False):
            # New 24/7 profiles have no DND; honor an explicitly stored legacy DND.
            explicit_dnd = profile.get(CONF_DND_WINDOW) or profile.get(CONF_DND_ENABLED)
            if explicit_dnd and _in_dnd(profile, dt_util.now().time().replace(tzinfo=None)):
                return DeliveryDecision(False, "dnd_active")
            return DeliveryDecision(True, "always_notify")

        now = dt_util.now()
        now_time = now.time().replace(tzinfo=None)
        is_weekday = now.weekday() < 5

        if CONF_DAY_WINDOWS in profile:
            reason = _weekly_denial(profile[CONF_DAY_WINDOWS], now.weekday(), now_time)
            if reason:
                return DeliveryDecision(False, reason)
        elif is_weekday:
            weekday_window = _profile_time_window(
                profile,
                CONF_WEEKDAY_WINDOW,
                CONF_ALLOW_WEEKDAYS,
                CONF_WEEKDAY_START,
                CONF_WEEKDAY_END,
                DEFAULT_WEEKDAY_WINDOW,
            )
            if weekday_window is None:
                return DeliveryDecision(False, "weekday_disabled")
            if not _time_in_allowed_window(now_time, *weekday_window):
                return DeliveryDecision(False, "outside_weekday_window")
        else:
            weekend_window = _profile_time_window(
                profile,
                CONF_WEEKEND_WINDOW,
                CONF_ALLOW_WEEKENDS,
                CONF_WEEKEND_START,
                CONF_WEEKEND_END,
                DEFAULT_WEEKEND_WINDOW,
            )
            if weekend_window is None:
                return DeliveryDecision(False, "weekend_disabled")
            if not _time_in_allowed_window(now_time, *weekend_window):
                return DeliveryDecision(False, "outside_weekend_window")

        if _in_dnd(profile, now_time):
            return DeliveryDecision(False, "dnd_active")

        return DeliveryDecision(True, "matched")

    def personal_push_denial(
        self, push: dict, owner: str, kind: str, target: str
    ) -> str | None:
        """Re-evaluate the current profile, never re-expand a group or invoke fallback."""
        profile = next(
            (p for p in self.entry.options.get(CONF_PROFILES, [])
             if p.get(CONF_PROFILE_ID) == push["profile"]),
            None,
        )
        if (
            not profile
            or profile.get(CONF_PERSON_ENTITY_ID) != push["person"]
            or linked_user_id(self.hass, push["person"]) != owner
        ):
            return "recipient_changed"
        try:
            if target not in self._profile_targets(profile):
                return "recipient_changed"
            decision = self._delivery_decision(profile, kind, personal_repeat=True)
        except (ServiceValidationError, ValueError):
            return "invalid_profile"
        return None if decision.should_deliver else decision.reason

    def _is_home(self, profile: dict[str, Any]) -> bool:
        """Return whether the configured person is home."""
        person_entity_id = profile.get(CONF_PERSON_ENTITY_ID)
        if not person_entity_id:
            return False

        state = self.hass.states.get(person_entity_id)
        return state is not None and state.state == "home"

    def _profile_targets(self, profile: dict[str, Any]) -> list[str]:
        """Return normalized notify targets for a profile."""
        targets = profile.get(CONF_NOTIFY_TARGETS, [])
        if isinstance(targets, str):
            targets = [targets]

        return [
            _normalize_notify_target(target)
            for target in targets
            if str(target).strip()
        ]

    async def _async_send_profile(
        self,
        *,
        result: dict[str, list[dict[str, Any]]],
        route: Delivery,
        note: DispatchNote,
        audience: Audience,
        detail: str,
        payload_data: dict[str, Any],
        live: LiveRequest | None,
        completion: bool = False,
        send_system_once: Callable[[], Awaitable[bool]],
        dry_run: bool,
        continue_on_error: bool,
    ) -> None:
        """Send a notification to all targets of a profile."""
        profile = route.profile
        title = compact_title(audience, note.kind, note.title)
        message = mobile_body(note.message, detail)
        try:
            targets = self._profile_targets(profile)
        except ServiceValidationError:
            route.failed += 1
            route.reason = "invalid_notify_target"
            raise
        if not targets:
            route.reason = "no_notify_targets"
            result["skipped"].append(
                {
                    "profile": _profile_name(profile),
                    "reason": "no_notify_targets",
                }
            )
            return

        completion_devices: set[str] = set()
        for target in targets:
            if completion and target == "notify.persistent_notification":
                continue
            device = endpoint(self.hass, target) if route.owner or live else None
            if live or completion:
                current = next((p for p in self.entry.options.get(CONF_PROFILES, ())
                                if p.get(CONF_PROFILE_ID) == profile.get(CONF_PROFILE_ID)), None)
                if (not current or current.get(CONF_PERSON_ENTITY_ID) != profile.get(CONF_PERSON_ENTITY_ID)
                    or linked_user_id(self.hass, current.get(CONF_PERSON_ENTITY_ID, "")) != route.owner
                    or target not in self._profile_targets(current)):
                    reason = "recipient_changed"
                elif live and device and device.owner and self._live_owner_disabled(device.owner):
                    reason = "type_not_enabled"
                elif completion and TYPE_LIVE in current.get(CONF_ENABLED_TYPES, ()):
                    reason = "recipient_changed"
                elif completion and device and route.owner and device.owner != route.owner:
                    reason = "recipient_changed"
                else:
                    decision = self._delivery_decision(current, note.kind)
                    reason = None if decision.should_deliver else decision.reason
                if reason:
                    route.reason = reason
                    result["skipped"].append({"profile": _profile_name(profile), "target": target, "reason": reason})
                    continue
                profile = current
                if completion and device:
                    if device.entry_id in completion_devices:
                        continue
                    completion_devices.add(device.entry_id)
            bindings = profile.get(CONF_DEVICE_BINDINGS, {})
            pin = bindings.get(target, bindings.get(target.removeprefix("notify.")))
            if pin is not None:
                device = device or endpoint(self.hass, target)
                owner = linked_user_id(self.hass, profile.get(CONF_PERSON_ENTITY_ID, ""))
                if not owner or not device or device.owner != owner or pin != [owner, device.entry_id]:
                    route.reason = "recipient_changed"
                    result["skipped"].append({"profile": _profile_name(profile), "target": target, "reason": route.reason})
                    continue
            if live and target != "notify.persistent_notification":
                device = device or endpoint(self.hass, target)
                if device is None or not supports_live(device):
                    route.reason = "live_unsupported"
                    result["skipped"].append(
                        {"profile": _profile_name(profile), "target": target, "reason": route.reason}
                    )
                    continue
            if dry_run and target != "notify.persistent_notification":
                sent = {
                    "profile": _profile_name(profile),
                    "target": target,
                    "dry_run": True,
                }
                result["sent"].append(sent)
                route.accepted += 1
                continue

            try:
                if target == "notify.persistent_notification":
                    if await send_system_once():
                        route.accepted += 1
                    else:
                        route.failed += 1
                        route.reason = "notify_failed"
                    continue
                actionable = False
                if live and device:
                    if device.entry_id not in live.devices:
                        await self.hass.services.async_call(
                            "notify", device.service,
                            {"title": title, "message": message, "data": dict(payload_data)},
                            blocking=True,
                        )
                        live.devices[device.entry_id] = [device.service, device.owner]
                else:
                    actionable = (
                        self.actions is not None
                        and await self.actions.async_send_initial(
                            route, target, title, message, payload_data, detail=detail,
                            allow_panel_actions=note.allow_panel_actions,
                        )
                    )
                    if not actionable:
                        await self._async_send_to_target(
                            target=target, title=title, message=message, payload_data=payload_data
                        )
            except Exception as err:
                # Notify integrations can also propagate transport or schema errors.
                route.failed += 1
                route.reason = "notify_failed"
                if target == "notify.persistent_notification":
                    raise  # The shared system path already recorded this failure.
                failed = {
                    "profile": _profile_name(profile),
                    "target": target,
                    "error": str(err),
                }
                result["failed"].append(failed)
                if not continue_on_error:
                    raise
                _LOGGER.warning(
                    "Failed to send notification to %s for %s: %s",
                    target,
                    _profile_name(profile),
                    err,
                )
            else:
                route.accepted += 1
                if device and route.owner and device.owner == route.owner and device.name not in route.devices:
                    route.devices.append(device.name)
                if actionable and self.history is not None:
                    self.history.record([route], note, stage=True)
                sent = {"profile": _profile_name(profile), "target": target}
                result["sent"].append(sent)

    async def _async_send_fallback(
        self,
        *,
        result: dict[str, list[dict[str, Any]]],
        routes: list[Delivery],
        note: DispatchNote,
        blocked: list[Delivery],
        owners: dict[str, str | None],
        payload_data: dict[str, Any],
        live: LiveRequest | None,
        send_system_once: Callable[[], Awaitable[bool]],
        dry_run: bool,
        continue_on_error: bool,
    ) -> None:
        """Send skipped notifications to the built-in fallback group."""
        members = self._fallback_member_ids()
        attempted = {
            r.profile[CONF_PROFILE_ID]: r
            for r in routes
            if (r.accepted or r.failed or r.reason == "no_notify_targets")
            and CONF_PROFILE_ID in r.profile
        }
        assigned: dict[Delivery, list[Delivery]] = {source: [] for source in blocked}
        forward: list[Delivery] = []
        for profile in self.entry.options.get(CONF_PROFILES, []):
            profile_id = profile.get(CONF_PROFILE_ID)
            if profile_id not in members:
                continue
            sources = [
                source
                for source in blocked
                if source.profile.get(CONF_PROFILE_ID) != profile_id
            ]
            if not sources:
                continue
            route = attempted.get(profile_id)
            if route is None:
                names = tuple(
                    dict.fromkeys(_profile_name(source.profile) for source in sources)
                )
                route = Delivery(
                    profile, owners.get(profile.get(CONF_PERSON_ENTITY_ID)), names
                )
                forward.append(route)
                routes.append(route)
            for source in sources:
                assigned[source].append(route)
        if not any(assigned.values()):
            result["skipped"].append(
                {"profile": "Fallback", "reason": "fallback_empty"}
            )
        try:
            for route in forward:
                decision = self._delivery_decision(route.profile, note.kind)
                if not decision.should_deliver:
                    route.reason = decision.reason
                    result["skipped"].append(
                        {"profile": _profile_name(route.profile), "reason": decision.reason}
                    )
                    continue
                await self._async_send_profile(
                    result=result,
                    route=route,
                    note=note,
                    audience=Audience.FALLBACK,
                    detail=_fallback_detail(route.origins),
                    payload_data=payload_data,
                    live=live,
                    send_system_once=send_system_once,
                    dry_run=dry_run,
                    continue_on_error=continue_on_error,
                )
        finally:
            for source, backups in assigned.items():
                source.fallback = _fallback_status(backups)

    def _fallback_member_ids(self) -> set[str]:
        """Return configured member ids of the built-in fallback group."""
        for group in _ensure_mapping_list(self.entry.options.get(CONF_GROUPS, [])):
            if not _is_fallback_group(group):
                continue
            return {
                str(member_id)
                for member_id in _ensure_list(group.get(CONF_GROUP_MEMBERS))
                if str(member_id).strip()
            }
        return set()

    async def _async_send_to_target(
        self,
        *,
        target: str,
        title: str,
        message: str,
        payload_data: dict[str, Any],
    ) -> None:
        """Send one notification to a notify service or notify entity."""
        service_data: dict[str, Any] = {"message": message}
        if title:
            service_data["title"] = title

        if self.hass.states.get(target) is not None:
            if payload_data:
                device = endpoint(self.hass, target)
                legacy_service = (
                    device.service if device else _legacy_notify_service_for_entity(self.hass, target)
                )
                if legacy_service is not None:
                    legacy_data = dict(service_data)
                    legacy_data["data"] = payload_data
                    await self.hass.services.async_call(
                        "notify",
                        legacy_service,
                        legacy_data,
                        blocking=True,
                    )
                    return
                _LOGGER.debug(
                    "Notify entity %s has no compatible legacy service for payload data;"
                    " sending without extra payload",
                    target,
                )

            service_data["entity_id"] = target
            await self.hass.services.async_call(
                "notify",
                "send_message",
                service_data,
                blocking=True,
            )
            return

        if payload_data:
            service_data["data"] = payload_data

        domain, service = target.split(".", 1)
        await self.hass.services.async_call(
            domain,
            service,
            service_data,
            blocking=True,
        )

    async def _async_send_persistent_notification(
        self, *, title: str, message: str, notification_id: str
    ) -> None:
        """Send a persistent Home Assistant notification."""
        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {
                "title": title,
                "message": message,
                ATTR_NOTIFICATION_ID: notification_id,
            },
            blocking=True,
        )


def _normalize_notify_target(target: Any) -> str:
    """Normalize user-provided notify target names."""
    normalized = str(target).strip()
    if "." not in normalized:
        normalized = f"notify.{normalized}"
    if not normalized.startswith("notify."):
        raise ServiceValidationError(
            f"Notify target must start with notify.: {normalized}"
        )
    if normalized == "notify.":
        raise ServiceValidationError(
            "Notify target must include a service or entity name"
        )
    return normalized


def _legacy_notify_service_for_entity(
    hass: HomeAssistant, entity_id: str
) -> str | None:
    """Return a compatible legacy notify service for a notify entity."""
    if not entity_id.startswith("notify."):
        return None

    state = hass.states.get(entity_id)
    if state is None:
        return None

    entity_key = entity_id.split(".", 1)[1]
    candidates: list[str] = []
    for value in (
        state.attributes.get("service"),
        entity_key,
        f"mobile_app_{entity_key}" if not entity_key.startswith("mobile_app_") else "",
    ):
        candidate = str(value or "").strip()
        if candidate and candidate not in candidates:
            candidates.append(candidate)

    for service in candidates:
        if hass.services.has_service("notify", service):
            return service

    return None


def _target_keys_from_call(
    hass: HomeAssistant,
    call_data: dict[str, Any],
    notification_type: str,
) -> list[str]:
    """Return the requested target keys from service data."""
    if notification_type == TYPE_CRITICAL:
        return [TARGET_ALL]

    raw_values = _ensure_list(call_data.get(ATTR_TARGET))
    if not raw_values:
        raw_values = _ensure_list(call_data.get(ATTR_ENTITY_ID))
    if not raw_values:
        raw_values = _ensure_list(call_data.get(ATTR_RECIPIENTS))
    target_keys: list[str] = (
        [TARGET_ALL] if call_data.get(ATTR_TARGET_ALL) is True else []
    )
    for raw_value in raw_values:
        for extracted_value in _extract_target_values(raw_value):
            resolved_value = _target_key_from_entity_id(hass, extracted_value)
            target_key = _normalize_target_key(resolved_value)
            if not target_key:
                continue
            if target_key in TARGET_ALL_ALIASES:
                if TARGET_ALL not in target_keys:
                    target_keys.append(TARGET_ALL)
                continue
            if target_key not in target_keys:
                target_keys.append(target_key)

    if not target_keys:
        raise ServiceValidationError("Select at least one recipient")

    return target_keys


def _persistent_target_requested(target_keys: list[str]) -> bool:
    """Return whether the Home Assistant permanent target was requested."""
    requested_keys = {_normalize_target_key(key) for key in target_keys}
    return bool(requested_keys & TARGET_PERSISTENT_ALIASES)


def _profile_target_keys(target_keys: list[str]) -> list[str]:
    """Return recipient keys that map to people or groups."""
    keys: list[str] = []
    for key in target_keys:
        normalized_key = _normalize_target_key(key)
        if not normalized_key or normalized_key in TARGET_PERSISTENT_ALIASES:
            continue
        keys.append(key)
    return keys


def _persistent_notification_id(notification_type: str, title: Any) -> str:
    """Return a deterministic persistent notification id from type and title."""
    normalized_title = _normalize_target_key(title)
    if not normalized_title:
        normalized_title = "notification"

    digest_source = f"{notification_type}|{normalized_title}".encode("utf-8")
    digest = hashlib.sha1(digest_source).hexdigest()[:10]
    return f"notification_dispatcher_{notification_type}_{normalized_title[:40]}_{digest}"


def _ensure_list(value: Any) -> list[Any]:
    """Return Home Assistant service data as a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _extract_target_values(value: Any) -> list[Any]:
    """Extract one or many selector values."""
    if isinstance(value, list):
        return value

    if not isinstance(value, dict):
        return [value]

    if "entity_id" in value:
        entity_value = value["entity_id"]
        if isinstance(entity_value, list):
            return entity_value
        return [entity_value]

    for key in ("value", "id"):
        if key in value:
            raw_value = value[key]
            if isinstance(raw_value, list):
                return raw_value
            return [raw_value]

    return [value]


def _target_key_from_entity_id(hass: HomeAssistant, value: Any) -> Any:
    """Resolve dispatcher selector entities to their configured target key."""
    entity_id = str(value or "").strip()
    if not entity_id.startswith("sensor."):
        return value

    state = hass.states.get(entity_id)
    if state is None:
        return value

    target_key = state.attributes.get(ATTR_DISPATCHER_TARGET_KEY)
    if isinstance(target_key, str) and target_key.strip():
        return target_key

    return value


def _profile_target_key(profile: dict[str, Any]) -> str:
    """Return a profile target key, with compatibility for older options."""
    return _normalize_target_key(
        profile.get(CONF_TARGET_KEY) or profile.get(CONF_NAME)
    )


def _group_target_keys(group: dict[str, Any]) -> set[str]:
    """Return all keys that can select a configured group."""
    return {
        key
        for key in {
            str(group.get(CONF_GROUP_ID, "")).casefold(),
            _normalize_target_key(group.get(CONF_NAME)),
            _normalize_target_key(group.get(CONF_TARGET_KEY)),
        }
        if key
    }


def _normalize_target_key(value: Any) -> str:
    """Normalize a target key."""
    return (
        str(value or "")
        .strip()
        .casefold()
        .replace(" ", "_")
        .replace("-", "_")
    )


def _profile_name(profile: dict[str, Any]) -> str:
    """Return the configured person name."""
    return str(
        profile.get(CONF_NAME)
        or profile.get(CONF_PERSON_ENTITY_ID)
        or "Person"
    )


def _fallback_detail(names: tuple[str, ...]) -> str:
    """Keep the push compact; all original names are visible to its recipient."""
    handle = "_".join(names[0].lstrip("@").split())
    more = f" +{len(names) - 1}" if len(names) > 1 else ""
    return f"FB: @{handle}{more}"


def _fallback_status(backups: list[Delivery]) -> str:
    if not backups:
        return "empty"
    if any(b.accepted for b in backups):
        if any(not b.accepted or b.failed for b in backups):
            return "partial"
        return "sent" if any(b.origins for b in backups) else "already_sent"
    if any(b.failed or b.reason in {"no_notify_targets", "live_unsupported"} for b in backups):
        return "failed"
    if all(
        b.reason in FALLBACK_DELIVERY_REASONS or b.reason == "type_not_enabled"
        for b in backups
    ):
        return "blocked"
    return "not_attempted"


def _addressed_group_labels(entry: ConfigEntry, target_keys: list[str]) -> dict[str, str]:
    """Only disclose a selected group's name to its own members."""
    requested_keys = set(target_keys)
    labels: dict[str, list[str]] = {}
    for group in _ensure_mapping_list(entry.options.get(CONF_GROUPS, [])):
        if not (requested_keys & _group_target_keys(group)):
            continue
        name = str(group.get(CONF_NAME) or "Gruppe").strip() or "Gruppe"
        label = "@" + " ".join(name.lstrip("@").split())
        for member in _ensure_list(group.get(CONF_GROUP_MEMBERS)):
            labels.setdefault(str(member), []).append(label)
    return {member: " · ".join(dict.fromkeys(names)) for member, names in labels.items()}


def _is_fallback_group(group: dict[str, Any]) -> bool:
    """Return whether a group is the built-in fallback group."""
    group_id = str(group.get(CONF_GROUP_ID, "")).strip()
    if group_id == SYSTEM_GROUP_FALLBACK_ID:
        return True

    target_key = _normalize_target_key(group.get(CONF_TARGET_KEY))
    return target_key == SYSTEM_GROUP_FALLBACK_TARGET_KEY


def _ensure_mapping_list(value: Any) -> list[dict[str, Any]]:
    """Return options data as a list of mappings."""
    if isinstance(value, dict):
        raw_items: list[Any] = list(value.values())
    elif isinstance(value, list):
        raw_items = value
    else:
        raw_items = []

    items: list[dict[str, Any]] = []
    for item in raw_items:
        if isinstance(item, dict):
            items.append(item)
    return items


def _profile_time_window(
    profile: dict[str, Any],
    window_key: str,
    enabled_key: str,
    start_key: str,
    end_key: str,
    default_window: str,
    *,
    disabled_value: bool = True,
) -> tuple[Any, Any] | None:
    """Return a compact or legacy profile time window."""
    if window_key in profile:
        return _split_time_window(profile.get(window_key), default_window)

    if profile.get(enabled_key, disabled_value) is False:
        return None

    start = profile.get(start_key)
    end = profile.get(end_key)
    if start and end:
        return start, end

    return _split_time_window(default_window, default_window)


def _split_time_window(value: Any, fallback: str) -> tuple[str, str] | None:
    """Split a compact time window into start and end."""
    raw = str(value or "").strip()
    if not raw:
        return None

    if "-" not in raw:
        raw = fallback

    start, end = raw.split("-", 1)
    return start.strip(), end.strip()


def _parse_time(value: Any, fallback: str) -> time:
    """Parse a Home Assistant time selector value."""
    if isinstance(value, time):
        return value.replace(tzinfo=None)

    raw = str(value or fallback)
    parts = raw.split(":")
    try:
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
        second = int(float(parts[2])) if len(parts) > 2 else 0
    except (TypeError, ValueError, IndexError) as err:
        raise ServiceValidationError(f"Invalid time value: {raw}") from err

    return time(hour=hour, minute=minute, second=second)


def _weekly_denial(windows: dict[str, str], weekday: int, at: time) -> str | None:
    """An overnight window belongs to its start day, including Sunday into Monday."""
    minute = at.strftime("%H:%M")
    previous = windows.get(WEEKDAYS[weekday - 1])
    if previous:
        start, end = previous.split("-")
        if start > end and minute <= end:
            return None
    today = windows.get(WEEKDAYS[weekday])
    if not today:
        return "day_disabled"
    start, end = today.split("-")
    if start == end or start <= minute <= end or (start > end and minute >= start):
        return None
    return "outside_day_window"


def _time_in_allowed_window(now_time: time, start: Any, end: Any) -> bool:
    """Return whether now is in an allowed delivery window."""
    start_time = _parse_time(start, DEFAULT_WEEKDAY_START)
    end_time = _parse_time(end, DEFAULT_WEEKDAY_END)

    if start_time == end_time:
        return True
    if start_time < end_time:
        return start_time <= now_time <= end_time
    return now_time >= start_time or now_time <= end_time


def _time_in_blocked_window(now_time: time, start: Any, end: Any) -> bool:
    """Return whether now is in a blocked DND window."""
    start_time = _parse_time(start, DEFAULT_DND_START)
    end_time = _parse_time(end, DEFAULT_DND_END)

    if start_time == end_time:
        return False
    if start_time < end_time:
        return start_time <= now_time <= end_time
    return now_time >= start_time or now_time <= end_time


def _in_dnd(profile: dict[str, Any], now_time: time) -> bool:
    window = _profile_time_window(
        profile, CONF_DND_WINDOW, CONF_DND_ENABLED, CONF_DND_START, CONF_DND_END,
        DEFAULT_DND_WINDOW,
    )
    return window is not None and _time_in_blocked_window(now_time, *window)


def _default_payload_data(notification_type: str) -> dict[str, Any]:
    """Return mobile-app friendly defaults for a notification type."""
    if notification_type == TYPE_CRITICAL:
        return {
            "push": {
                "sound": {
                    "name": "default",
                    "critical": 1,
                    "volume": 1.0,
                },
                "interruption-level": "critical",
            },
            "ttl": 0,
            "priority": "high",
            "importance": "high",
        }

    if notification_type == TYPE_WARNING:
        return {
            "priority": "high",
            "importance": "high",
        }

    if notification_type == TYPE_REMINDER:
        return {"tag": "reminder"}

    if notification_type == TYPE_INFO:
        return {}

    return {}


def _coerce_payload_data(value: Any) -> dict[str, Any]:
    """Coerce optional payload data to a dictionary."""
    if isinstance(value, dict):
        return value
    if value is None:
        return {}
    if isinstance(value, str) and value.strip().casefold() in {"", "none", "null"}:
        return {}
    return {}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Merge notification data so caller-provided values win."""
    merged = deepcopy(base)
    for key, value in override.items():
        if (
            isinstance(value, dict)
            and isinstance(merged.get(key), dict)
        ):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged
