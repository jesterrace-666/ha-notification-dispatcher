"""Compact titles and recipient-only context for outgoing notifications."""

from enum import StrEnum

from .const import TYPE_CRITICAL, TYPE_INFO, TYPE_LIVE, TYPE_REMINDER, TYPE_WARNING

TYPE_ICONS = {
    TYPE_INFO: "ℹ️",
    TYPE_WARNING: "⚠️",
    TYPE_CRITICAL: "🔥",
    TYPE_REMINDER: "⏰",
    TYPE_LIVE: "",
}


class Audience(StrEnum):
    PERSONAL = "👤"
    MULTIPLE = "👥"
    GROUP = "🏷️"
    ALL = "🌐"
    FALLBACK = "↪️"
    SYSTEM = "🖥️"


def _type_and_title(kind: str, title: str) -> str:
    return f"{TYPE_ICONS.get(kind, '🔔')} {title.strip()}".strip()


def compact_title(audience: Audience, kind: str, title: str) -> str:
    return f"{audience} {_type_and_title(kind, title)}".rstrip()


def is_notification_message(message: str) -> bool:
    return not message.startswith(("command_", "kiosk_")) and message not in {
        "clear_badge",
        "clear_notification",
        "remove_channel",
        "request_location_update",
        "update_complications",
        "update_widgets",
        "TTS",
    }


def mobile_body(message: str, detail: str) -> str:
    if detail and is_notification_message(message):
        return f"{message}\n\n{detail}"
    return message


def repeat_text(push: dict, row: dict) -> tuple[str, str]:
    """Old snooze receipts stored the entire formatted title, not the audience."""
    title, message = push["title"], row["message"]
    if "detail" in push:
        return title, mobile_body(message, push["detail"])

    # Match only our old prefix; the user's complete title is a literal suffix.
    suffix = " " + _type_and_title(row["type"], row["title"])
    if not title.endswith(suffix):
        return title, message
    prefix = title.removesuffix(suffix)
    detail = ""
    if prefix.startswith("FB: @"):
        audience, detail = Audience.FALLBACK, prefix
    elif prefix.startswith("👥 @"):
        audience, detail = Audience.GROUP, prefix.removeprefix("👥 ")
    else:
        audience = {
            "👤 Persoenlich": Audience.PERSONAL,
            "👥 Mehrere": Audience.MULTIPLE,
            "👥 Gruppen": Audience.GROUP,
            "🌐 Alle": Audience.ALL,
            "System": Audience.SYSTEM,
        }.get(prefix)
    if audience is None:
        return title, message
    return f"{audience}{suffix}", mobile_body(message, detail)
