"""Personal Companion choices projected onto the existing profile notify targets."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from homeassistant.core import HomeAssistant

from .const import CONF_DEVICE_BINDINGS, CONF_NOTIFY_TARGETS, CONF_PROFILE_ID
from .push_actions import endpoint


@dataclass(frozen=True)
class Device:
    target: str
    name: str
    platform: str


class DeviceChoices:
    def __init__(self, hass: HomeAssistant, owner: str, profile: dict) -> None:
        self.owner = owner
        self.devices: dict[str, Device] = {}
        self.matches: dict[str, str] = {}
        mobile = hass.data.get("mobile_app", {})
        registrations = mobile.get("config_entries", {})
        services = getattr(mobile.get("notify"), "registered_targets", {}) or {}
        for service, webhook in services.items():
            reg = registrations.get(webhook)
            if not owner or not reg or reg.data.get("user_id") != owner:
                continue
            target = f"notify.{service}"
            device = endpoint(hass, target)
            if not device or device.entry_id != reg.entry_id or device.owner != owner:
                continue
            self.devices[device.entry_id] = Device(
                target, device.name, str(reg.data.get("os_name") or ""),
            )
        raw = profile.get(CONF_NOTIFY_TARGETS, [])
        self.targets = [raw] if isinstance(raw, str) else [
            item for item in (raw or ()) if isinstance(item, str)
        ]
        self.bindings = profile.get(CONF_DEVICE_BINDINGS) or {}
        for target in self.targets:
            name = target if "." in target else f"notify.{target}"
            device = endpoint(hass, name)
            if not device or device.entry_id not in self.devices or device.owner != owner:
                continue
            pin = self.bindings.get(target)
            if pin is None or pin == [owner, device.entry_id]:
                self.matches[target] = device.entry_id
        identity = [owner, profile[CONF_PROFILE_ID], self.targets, self.bindings, self.matches,
                    {k: v.target for k, v in self.devices.items()}]
        self.revision = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()

    def public(self) -> dict:
        return {
            "revision": self.revision,
            "options": [
                {"id": key, "name": device.name, "platform": device.platform}
                for key, device in sorted(self.devices.items(), key=lambda item: (item[1].name.casefold(), item[0]))
            ],
            "selected": sorted(set(self.matches.values())),
        }

    def update(self, selected: list[str]) -> dict:
        if not selected or len(selected) != len(set(selected)) or not set(selected) <= self.devices.keys():
            raise ValueError("Invalid personal device selection")
        # Preserve admin-managed destinations verbatim. Keep existing aliases for
        # selected devices, but never send twice to the same registration.
        keep = set(selected)
        targets, pins = [], {}
        for target in self.targets:
            key = self.matches.get(target)
            if key is not None:
                if key not in keep:
                    continue
                keep.remove(key)
                target = target if "." in target else f"notify.{target}"
                pins[target] = [self.owner, key]
            elif target in self.bindings:
                # Drop an obsolete personal alias on explicit save when the
                # same registration now offers a different service.
                pin = self.bindings[target]
                if isinstance(pin, list) and len(pin) == 2 and pin[0] == self.owner and pin[1] in self.devices:
                    continue
                pins[target] = self.bindings[target]
            targets.append(target)
        for key in selected:
            if key not in keep:
                continue
            target = self.devices[key].target
            if target not in targets:
                targets.append(target)
            pins[target] = [self.owner, key]
        return {CONF_NOTIFY_TARGETS: targets, CONF_DEVICE_BINDINGS: pins}
