"""Recipient-bound Companion notification buttons and durable personal reminders."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from secrets import token_hex
from typing import TYPE_CHECKING

from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .const import CONF_PERSON_ENTITY_ID, CONF_PROFILE_ID
from .history import Delivery, NotificationHistory
from .presentation import is_notification_message, repeat_text

if TYPE_CHECKING:
    from .dispatcher import NotificationDispatcher

_LOGGER = logging.getLogger(__name__)
EVENT_ACTION = "mobile_app_notification_action"
PREFIX = "ND1:"
DELAYS = ("5", "30", "60")


def _panel_choices(data: dict, device: Endpoint) -> dict:
    """Mirror only plain event buttons the Companion device can actually show."""
    actions = data.get("actions")
    if not isinstance(actions, list) or device.os not in {"android", "ios", "ipados", "iphone os"}:
        return {}
    choices = {}
    for item in actions[:3 if device.os == "android" else 4]:
        if not isinstance(item, dict) or item.keys() - {"action", "title", "icon", "destructive", "action_data"}:
            continue
        code, title = item.get("action"), item.get("title")
        if not isinstance(code, str) or not code.strip() or code.startswith(PREFIX) or code.upper() in {"URI", "REPLY"}:
            continue
        if isinstance(title, str) and title.strip() and isinstance(item.get("action_data", {}), dict):
            choices[token_hex(16)] = item
    return choices


@dataclass(frozen=True, slots=True)
class Endpoint:
    service: str
    entry_id: str
    owner: str
    os: str
    os_version: str = ""
    name: str = ""


def companion_services(hass: HomeAssistant) -> dict:
    """Resolve push actions to app registrations, never by device/display name."""
    mobile = hass.data.get("mobile_app", {})
    if not mobile:
        return {}
    targets = dict(getattr(mobile.get("notify"), "registered_targets", {}) or {})
    # After platform reloads the registered action can be bound to a different
    # service instance than mobile_app's cached reference. Its webhook is the
    # one the HA action will actually use.
    for service, action in hass.services.async_services_for_domain("notify").items():
        if not service.startswith("mobile_app_"):
            continue
        handler = getattr(action.job.target, "__self__", None)
        if type(handler).__module__ == "homeassistant.components.mobile_app.notify":
            webhook = getattr(handler, "registered_targets", {}).get(service)
            if webhook:
                targets[service] = webhook
            else:
                targets.pop(service, None)
    registrations = dict(mobile.get("config_entries", {}))
    if any(webhook not in registrations for webhook in targets.values()):
        for reg in hass.config_entries.async_entries("mobile_app"):
            if reg.domain == "mobile_app" and (webhook := reg.data.get("webhook_id")):
                registrations.setdefault(webhook, reg)
    return {name: registrations[webhook] for name, webhook in targets.items()
            if webhook in registrations and hass.services.has_service("notify", name)}


def endpoint(hass: HomeAssistant, target: str, services: dict | None = None) -> Endpoint | None:
    """Resolve only a single, currently registered Companion device."""
    services = companion_services(hass) if services is None else services
    if not services or not target.startswith("notify."):
        return None
    name = target.removeprefix("notify.")
    if hass.states.get(target) is not None:
        entity = er.async_get(hass).async_get(target)
        if entity is None or entity.platform != "mobile_app":
            return None
        name = next(
            (
                s
                for s, reg in services.items() if reg.entry_id == entity.config_entry_id
            ),
            "",
        )
    reg = services.get(name)
    if reg is None:
        return None
    return Endpoint(
        name,
        reg.entry_id,
        reg.data.get("user_id", ""),
        str(reg.data.get("os_name", "")).lower(),
        str(reg.data.get("os_version", "")),
        reg.data.get("device_name") or getattr(reg, "title", "") or name,
    )


def _buttons(
    device: Endpoint, language: str, data: dict, *, menu: bool = False
) -> tuple[dict, dict] | None:
    if device.os not in {"android", "ios", "ipados", "iphone os"}:
        return None
    existing = [] if menu else data.get("actions", [])
    if not isinstance(existing, list):
        return None
    if menu:
        verbs = DELAYS
    elif device.os == "android":
        verbs = ("read", "menu")
    else:
        verbs = ("read", *DELAYS)
    limit = 3 if device.os == "android" else 4
    verbs = verbs[: max(0, limit - len(existing))]
    if not verbs:
        return None
    de = language.lower().startswith("de")
    labels = {
        "read": "Gelesen" if de else "Mark read",
        "menu": "Erinnern ..." if de else "Remind me ...",
    }
    token = token_hex(16)
    actions = [
        {
            "action": f"{PREFIX}{token}:{v}",
            "title": labels.get(v, f"{v} Min." if de else f"{v} min"),
        }
        for v in verbs
    ]
    return data | {"actions": [*existing, *actions]}, {
        "token": token,
        "verbs": list(verbs),
        "registration": device.entry_id,
    }


class PushActions:
    def __init__(
        self, dispatcher: NotificationDispatcher, history: NotificationHistory
    ) -> None:
        self.dispatcher = dispatcher
        self.hass = dispatcher.hass
        self.history = history
        self._lock = asyncio.Lock()
        self._timer: Callable[[], None] | None = None
        self._unsub: list[Callable[[], None]] = []
        self._started = self._closed = False

    def start(self) -> None:
        self._unsub.append(self.hass.bus.async_listen(EVENT_ACTION, self._on_action))
        self._unsub.append(async_at_started(self.hass, self._on_start))

    @callback
    def _on_start(self, hass: HomeAssistant) -> None:
        self._started = True
        self._schedule()

    async def async_close(self) -> None:
        self._closed = True
        for unsubscribe in self._unsub:
            unsubscribe()
        self._cancel_timer()
        async with self._lock:
            pass  # Let an in-flight handoff finish before closing its private store.

    async def async_send_initial(
        self, route: Delivery, target: str, title: str, message: str, data: dict, *, detail: str,
        allow_panel_actions: bool = False,
    ) -> bool:
        """Return False to use the unchanged non-actionable notify path."""
        if (
            self._closed
            or not route.owner
            or not route.profile.get(CONF_PROFILE_ID)
            or not is_notification_message(message)
        ):
            return False
        device = endpoint(self.hass, target)
        if device is None or device.owner != route.owner:
            return False
        prepared = _buttons(device, self.hass.config.language, data)
        choices = _panel_choices(data, device) if allow_panel_actions else {}
        if prepared is None:
            if not choices:
                return False
            # A full set of caller buttons leaves no room for Dispatcher buttons.
            prepared = data, {"token": token_hex(16), "verbs": [], "registration": device.entry_id}
        payload, ticket = prepared
        await self._send(device, title, message, payload)
        if route.push is None:
            route.push = {
                "profile": route.profile[CONF_PROFILE_ID],
                "person": route.profile[CONF_PERSON_ENTITY_ID],
                "title": title,
                "detail": detail,
                "data": data,
                "devices": {},
            }
        route.push["devices"][target] = ticket
        if choices:
            grant = route.push.setdefault("panel", {
                "choices": {}, "expires": (dt_util.utcnow() + timedelta(hours=1)).timestamp(),
            })
            for key, item in choices.items():
                choice = next((v for v in grant["choices"].values() if v["item"] == item), None)
                if choice is None:
                    choice = grant["choices"][key] = {"item": item, "targets": []}
                if target not in choice["targets"]:
                    choice["targets"].append(target)
        return True

    async def async_panel_action(self, context: Context, key: str) -> bool:
        """Claim a previously delivered action; never accept an event from the browser."""
        owner = context.user_id
        if not owner:
            return False
        async with self._lock:
            for _, row, push in self.history.receipts(owner):
                grant = push.get("panel", {})
                choice = grant.get("choices", {}).get(key)
                if not choice:
                    continue
                item = choice["item"]
                if self._closed or grant.get("used") or push.get("read") or dt_util.utcnow().timestamp() >= grant["expires"]:
                    return False
                if not any(
                    (device := endpoint(self.hass, target)) and device.owner == owner
                    and device.entry_id == ticket["registration"]
                    and not self.dispatcher.personal_push_denial(push, owner, row["type"], target)
                    for target, ticket in push["devices"].items() if target in choice["targets"]
                ):
                    return False
                grant["used"] = item["title"]
                self.history.changed()
                await self.history.async_flush()
                if self._closed:
                    return False
                event_data = {"action": item["action"]}
                if "action_data" in item:
                    event_data["action_data"] = item["action_data"]
                self.hass.bus.async_fire(EVENT_ACTION, event_data, context=context)
                return True
        return False

    async def _send(
        self, device: Endpoint, title: str, message: str, data: dict
    ) -> None:
        await self.hass.services.async_call(
            "notify",
            device.service,
            {"title": title, "message": message, "data": data},
            blocking=True,
        )

    async def _on_action(self, event: Event) -> None:
        value = event.data.get("action")
        owner = event.context.user_id
        if not owner or not isinstance(value, str) or not value.startswith(PREFIX):
            return
        token, _, verb = value[len(PREFIX) :].partition(":")
        async with self._lock:
            if self._closed:
                return
            for _, row, push in self.history.receipts(owner):
                for target, ticket in push["devices"].items():
                    if (
                        ticket["token"] != token
                        or verb not in ticket["verbs"]
                        or push.get("read")
                    ):
                        continue
                    if verb == "read":
                        push["read"] = True
                        push.pop("pending", None)
                    elif ticket.get("used") or push.get("pending"):
                        return
                    elif verb == "menu":
                        ticket["used"] = True
                        await self._reissue(owner, row, push, target, menu=True)
                    elif verb in DELAYS:
                        at = dt_util.utcnow() + timedelta(minutes=int(verb))
                        # One choice per delivery, even with duplicate events or multiple phones.
                        for previous in push["devices"].values():
                            previous["used"] = True
                        push["pending"] = {"at": at.isoformat(), "target": target}
                        push.pop("repeat", None)
                        push.pop("repeat_reason", None)
                    else:
                        return
                    self.history.changed()
                    await self.history.async_flush()
                    self._schedule()
                    return

    def _cancel_timer(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None

    def _schedule(self) -> None:
        self._cancel_timer()
        if self._closed or not self._started:
            return
        due = min(
            (
                p["pending"]["at"]
                for _, _, p in self.history.receipts()
                if p.get("pending")
            ),
            default=None,
        )
        if due:
            self._timer = async_track_point_in_utc_time(
                self.hass, self.async_due, datetime.fromisoformat(due)
            )

    async def async_due(self, now: datetime) -> None:
        async with self._lock:
            if self._closed:
                return
            try:
                for owner, row, push in list(self.history.receipts()):
                    if self._closed:
                        break
                    pending = push.get("pending")
                    if not pending or datetime.fromisoformat(pending["at"]) > now:
                        continue
                    # Claim durably before the external call: a restart must not send it twice.
                    del push["pending"]
                    push["repeat"] = "interrupted"
                    await self.history.async_flush()
                    if self._closed:
                        # A clean unload can safely restore an unstarted send.
                        push["pending"] = pending
                        push.pop("repeat", None)
                        break
                    await self._reissue(owner, row, push, pending["target"], menu=False)
                    self.history.changed()
                    await self.history.async_flush()
            finally:
                self._schedule()

    async def _reissue(
        self, owner: str, row: dict, push: dict, target: str, *, menu: bool
    ) -> None:
        reason = self.dispatcher.personal_push_denial(push, owner, row["type"], target)
        device = endpoint(self.hass, target)
        if not reason and (
            device is None
            or device.owner != owner
            or device.entry_id != push["devices"][target]["registration"]
        ):
            reason = "recipient_changed"
        if reason or device is None:
            push.update(repeat="blocked", repeat_reason=reason or "recipient_changed")
            return
        prepared = _buttons(device, self.hass.config.language, push["data"], menu=menu)
        if prepared is None:
            push.update(repeat="blocked", repeat_reason="recipient_changed")
            return
        payload, ticket = prepared
        try:
            title, message = repeat_text(push, row)
            await self._send(device, title, message, payload)
        except Exception as err:  # noqa: BLE001 - isolate notify transport failures
            _LOGGER.warning(
                "Personal reminder notify call failed for %s (%s)",
                target,
                type(err).__name__,
            )
            push.update(repeat="failed", repeat_reason="notify_failed")
        else:
            push["devices"][target] = ticket
            if not menu:
                push["repeat"] = "sent"
            push.pop("repeat_reason", None)
