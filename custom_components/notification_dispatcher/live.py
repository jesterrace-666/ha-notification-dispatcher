"""Companion live activities and the registrations that actually received them."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any
from uuid import uuid4

from homeassistant.const import MAJOR_VERSION, MINOR_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .push_actions import Endpoint, companion_services, endpoint

CORE_SUPPORTS_IOS = (MAJOR_VERSION, MINOR_VERSION) >= (2026, 7)
_LOGGER = logging.getLogger(__name__)
RETENTION = timedelta(days=30)
APPEARANCE_FIELDS = (
    "notification_icon",
    "notification_icon_color",
    "color",
    "background_color",
    "text_color",
    "progress_bar_color",
    "progress_bar_direction",
)


def supports_live(device: Endpoint | None) -> bool:
    if device is None:
        return False
    version = re.match(r"(\d+)(?:\.(\d+))?", device.os_version)
    if not version:
        return False
    major, minor = int(version[1]), int(version[2] or 0)
    if device.os in {"ios", "iphone os"}:
        return CORE_SUPPORTS_IOS and (major, minor) >= (17, 2)
    if device.os == "android":
        # Companion registrations may report the Android release or the SDK level.
        return major >= 36 if major >= 20 else major >= 16
    return False


@dataclass(slots=True)
class LiveRequest:
    tag: str
    ending: bool
    payload: dict[str, Any]
    row_id: str = field(default_factory=lambda: uuid4().hex)
    devices: dict[str, list[str]] = field(default_factory=dict)
    people: dict[str, list[str | None]] = field(default_factory=dict)
    title: str = ""
    bell: bool = False

    @classmethod
    def from_call(cls, entry_id: str, audience: list[str], call: dict) -> LiveRequest:
        raw = call.get("data")
        payload = dict(raw) if isinstance(raw, dict) else {}
        identity = str(call.get("live_id") or payload.get("tag") or "").strip()
        title = str(call.get("title") or "").strip()
        message = str(call.get("message", "")).strip()
        ending = call.get("live_mode") == "end" or message == "clear_notification"
        if not title and not (ending and identity):
            raise ServiceValidationError(
                "Live activities need a title (or an activity ID to end)"
            )
        key = ["id", identity] if identity else ["title", title.casefold()]
        scope = json.dumps([entry_id, sorted(set(audience)), key], ensure_ascii=False)
        tag = "nd_live_" + hashlib.sha256(scope.encode()).hexdigest()[:32]
        if not ending and (
            message.startswith("command_")
            or message in {"TTS", "remove_channel", "request_location_update"}
        ):
            raise ServiceValidationError(
                "Companion commands are not live activity content"
            )
        payload.setdefault("alert_once", True)
        payload.update(tag=tag, live_update=True)
        if "live_progress" in call:
            progress = call["live_progress"]
            if not float(progress).is_integer():
                raise ServiceValidationError("Live progress must be a whole percentage")
            payload.update(progress=int(progress), progress_max=100)
        if "live_remaining" in call:
            remaining = int(call["live_remaining"].total_seconds())
            payload.update(chronometer=True, when=remaining, when_relative=True)
        return cls(tag, ending, payload, title=title)


class LiveActivities:
    """Keep live handoffs and the minimum context for one completion notice."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self.hass = hass
        self.lock = asyncio.Lock()
        self.closed = False
        self.store = Store[dict](
            hass, 1, f"{DOMAIN}.live.{entry_id}", private=True, atomic_writes=True
        )
        self.active: dict[str, dict] = {}

    async def async_load(self) -> None:
        self.active = await self.store.async_load() or {}
        if self._prune():
            await self.store.async_save(self.active)

    def _prune(self) -> bool:
        cutoff = (dt_util.utcnow() - RETENTION).date().isoformat()
        expired = [key for key, row in self.active.items() if row["seen"] < cutoff]
        for key in expired:
            del self.active[key]
        return bool(expired)

    def continue_activity(self, request: LiveRequest) -> None:
        if old := self.active.get(request.tag):
            request.row_id = old["id"]
            request.payload = old.get("appearance", {}) | request.payload

    async def async_remember(self, request: LiveRequest) -> None:
        dirty = self._prune()
        if request.people or request.devices or request.bell:
            old = self.active.get(request.tag, {})
            row = {
                "id": request.row_id,
                "seen": dt_util.utcnow().date().isoformat(),
                "devices": old.get("devices", {}) | request.devices,
                "people": request.people,
                "title": request.title,
                "bell": old.get("bell", False) or request.bell,
                "appearance": {
                    k: request.payload[k]
                    for k in APPEARANCE_FIELDS
                    if k in request.payload
                },
            }
            if old != row:
                self.active[request.tag] = row
                dirty = True
        if dirty:
            await self.store.async_save(self.active)

    def _registered_service(
        self, registration: str, name: str, owner: str
    ) -> str | None:
        device = endpoint(self.hass, f"notify.{name}")
        if device and device.entry_id == registration and device.owner == owner:
            return device.service
        # A phone can be renamed. Never clear a replacement reusing its old service.
        for service, reg in companion_services(self.hass).items():
            if (
                reg
                and reg.entry_id == registration
                and reg.data.get("user_id", "") == owner
                and self.hass.services.has_service("notify", service)
            ):
                return service
        return None

    async def async_clear_disabled(self, disabled: Callable[[str], bool]) -> None:
        """Silently retire active displays on registrations whose owner opted out."""
        dirty = False
        for tag, row in self.active.items():
            for registration, (name, owner) in list(row["devices"].items()):
                if not owner or not disabled(owner):
                    continue
                service = self._registered_service(registration, name, owner)
                if not service:
                    continue
                try:
                    await self._async_clear(service, tag)
                except Exception as err:
                    _LOGGER.warning("Could not clear a disabled live activity on %s: %s", service, err)
                    continue
                del row["devices"][registration]
                dirty = True
        if dirty:
            await self.store.async_save(self.active)

    async def _async_clear(self, service: str, tag: str) -> None:
        await self.hass.services.async_call(
            "notify", service, {"message": "clear_notification", "data": {"tag": tag}},
            blocking=True,
        )

    async def async_end(
        self, tag: str, *, dry_run: bool, continue_on_error: bool
    ) -> dict:
        result: dict[str, list] = {
            "sent": [],
            "skipped": [],
            "failed": [],
            "persistent": [],
        }
        row = self.active.get(tag)
        if row is None:
            return result
        preview = {"dry_run": True} if dry_run else {}
        try:
            for registration, (name, owner) in list(row["devices"].items()):
                service = self._registered_service(registration, name, owner)
                if not service:
                    result["skipped"].append(
                        {"target": f"notify.{name}", "reason": "recipient_changed"}
                    )
                    continue
                target = {"target": f"notify.{service}"}
                try:
                    if not dry_run:
                        await self._async_clear(service, tag)
                        del row["devices"][registration]
                    result["sent"].append(target | preview)
                except Exception as err:
                    result["failed"].append(target | {"error": str(err)})
                    if not continue_on_error:
                        raise
            if row["bell"]:
                bell = {
                    "target": "persistent_notification.dismiss",
                    "notification_id": tag,
                }
                try:
                    if not dry_run:
                        await self.hass.services.async_call(
                            "persistent_notification",
                            "dismiss",
                            {"notification_id": tag},
                            blocking=True,
                        )
                        row["bell"] = False
                    result["persistent"].append(bell | preview)
                except Exception as err:
                    result["failed"].append(bell | {"error": str(err)})
                    if not continue_on_error:
                        raise
        finally:
            if not dry_run:
                if not row["devices"] and not row["bell"]:
                    del self.active[tag]
                await self.store.async_save(self.active)
        return result
