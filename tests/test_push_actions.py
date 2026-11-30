"""Exercise actual HA service calls, event contexts, timers and private storage."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.components import persistent_notification
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Context, Event, EventOrigin, callback
from test_notification_history import DispatcherFixture

from custom_components.notification_dispatcher import async_setup_entry
from custom_components.notification_dispatcher.const import DOMAIN
from custom_components.notification_dispatcher.panel import websocket_history_action
from custom_components.notification_dispatcher.push_actions import EVENT_ACTION

MONDAY = datetime(2026, 11, 23, 12, tzinfo=UTC)


class MobileFixture(DispatcherFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.hass.config.language = "de"
        self.mobile = {
            "notify": SimpleNamespace(registered_targets={}),
            "config_entries": {},
        }
        self.hass.data["mobile_app"] = self.mobile
        self.phones = {}
        self.bell = []

        @callback
        def bell(update_type, notifications):
            self.bell.append(update_type)

        self.addCleanup(
            persistent_notification.async_register_callback(self.hass, bell)
        )
        for profile in self.profiles:
            profile["notify_targets"] = [self.phone(profile["id"], profile["id"])]

    @property
    def dispatcher(self):
        return self.hass.data[DOMAIN]["test"]

    def phone(self, name, owner, os="iOS"):
        service = "mobile_app_" + name
        self.mobile["notify"].registered_targets[service] = "webhook_" + name
        self.mobile["config_entries"]["webhook_" + name] = SimpleNamespace(
            entry_id="registration_" + name, data={"user_id": owner, "os_name": os}
        )
        self.phones[name] = []

        @callback
        def notify(call):
            self.phones[name].append(dict(call.data))

        self.hass.services.async_register("notify", service, notify)
        return "notify." + service


class ActionTests(MobileFixture, IsolatedAsyncioTestCase):
    async def test_untrusted_sender_cannot_mint_panel_events(self):
        self.hass.auth = SimpleNamespace(async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=False)))
        actions = [{"action": "GARAGE_CLOSE", "title": "Tor schließen"}]
        await self.hass.services.async_call(
            DOMAIN, "send", {"target": "linda", "message": "Test", "data": {"actions": actions}, "_allow_panel_actions": True},
            context=Context(user_id="not-admin"), blocking=True,
        )
        self.assertNotIn("actions", self.rows("linda")[0]["routes"][0])
        self.assertEqual(self.phones["linda"][0]["data"]["actions"][0], actions[0])

    async def test_history_action_is_owner_bound_confirmable_event_and_one_shot(self):
        actions = [
            {"action": "GARAGE_CLOSE", "title": "Tor schließen", "action_data": {"gate": 1}},
            {"action": "PRIVATE", "title": "Gesperrt", "authenticationRequired": True},
            {"action": "URI", "title": "Link", "uri": "/lovelace"},
            {"action": "REPLY", "title": "Antwort"},
        ]
        await self.send(data={"actions": actions})
        public = self.rows("linda")[0]["routes"][0]["actions"]
        self.assertEqual([a["title"] for a in public], ["Tor schließen"])
        self.assertNotIn("GARAGE_CLOSE", str(public))
        key = public[0]["id"]
        run = self.dispatcher.actions.async_panel_action
        self.assertFalse(await run(Context(user_id="johannes"), key))
        self.assertFalse(await run(Context(user_id="linda"), "GARAGE_CLOSE"))
        other = Mock()
        other.context.return_value = Context(user_id="mara")
        websocket_history_action(self.hass, other, {"id": 5, "key": key})
        await self.hass.async_block_till_done()
        other.send_error.assert_called_once()
        events = []
        @callback
        def capture(event):
            events.append(event)
        self.addCleanup(self.hass.bus.async_listen("mobile_app_notification_action", capture))
        ctx = Context(user_id="linda")
        self.assertTrue(await run(ctx, key))
        self.assertFalse(await run(ctx, key))
        await self.hass.async_block_till_done()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].context.user_id, "linda")
        self.assertEqual(dict(events[0].data), {"action": "GARAGE_CLOSE", "action_data": {"gate": 1}})
        row = self.rows("linda")[0]["routes"][0]
        self.assertNotIn("actions", row)
        self.assertEqual(row["action_requested"], "Tor schließen")

    async def test_history_action_requires_actual_current_delivery_and_expires(self):
        actions = [{"action": "GARAGE_CLOSE", "title": "Tor schließen"}]
        self.profiles[0]["only_when_home"] = True
        await self.send(data={"actions": actions})
        self.assertNotIn("actions", self.rows("linda")[0]["routes"][0])
        entry = self.rows("johannes")[0]["routes"][0]["actions"][0]
        run = self.dispatcher.actions.async_panel_action
        device = self.mobile["config_entries"]["webhook_johannes"]
        device.entry_id = "replacement"
        self.assertFalse(await run(Context(user_id="johannes"), entry["id"]))
        device.entry_id = "registration_johannes"
        _, _, push = next(self.dispatcher.history.receipts("johannes"))
        push["panel"]["expires"] = 0
        self.assertNotIn("actions", self.rows("johannes")[0]["routes"][0])
        self.assertFalse(await run(Context(user_id="johannes"), entry["id"]))

    def buttons(self, device, index=-1):
        return {
            a["title"]: a["action"]
            for a in self.phones[device][index]["data"]["actions"]
        }

    async def press(self, value, owner="linda", **data):
        self.hass.bus.async_fire(
            EVENT_ACTION,
            {"action": value, **data},
            origin=EventOrigin.remote,
            context=Context(user_id=owner),
        )
        await self.hass.async_block_till_done()

    def route(self, owner="linda"):
        return self.rows(owner)[0]["routes"][0]

    async def test_group_commands_stay_literal_and_android_menu_retains_group_detail(
        self,
    ):
        self.entry.options["groups"].append(
            {"name": "Admins", "group_members": ["linda"]}
        )
        self.mobile["config_entries"]["webhook_linda"].data["os_name"] = "Android"
        for command in (
            "clear_notification",
            "clear_badge",
            "update_widgets",
            "command_activity",
            "TTS",
        ):
            await self.send("admins", message=command, data={"tag": "door"})
            sent = self.phones["linda"][-1]
            self.assertEqual(sent["message"], command)
            self.assertEqual(sent["data"], {"tag": "door"})
        await self.send("admins", message="Bitte prüfen")
        await self.press(self.buttons("linda")["Erinnern ..."])
        await self.press(self.buttons("linda")["5 Min."])
        await self.dispatcher.actions.async_due(
            datetime.fromisoformat(self.route()["due"])
        )
        for sent in self.phones["linda"][-3:]:
            self.assertEqual(sent["title"], "🏷️ ℹ️ Büro")
            self.assertEqual(sent["message"], "Bitte prüfen\n\n@Admins")

    async def test_reminders_queued_before_upgrade_compact_only_generated_prefix(self):
        for old, icon, detail in (
            ("🌐 Alle", "🌐", ""),
            ("👥 Mehrere", "👥", ""),
            ("👥 Gruppen", "🏷️", ""),
            ("👤 Persoenlich", "👤", ""),
            ("👤", "👤", ""),
            ("👥 @Admins", "🏷️", "@Admins"),
            ("FB: @Linda +1", "↪️", "FB: @Linda +1"),
        ):
            with self.subTest(old=old):
                await self.send(title="Alle: FB: @Linda", message="Text")
                await self.press(self.buttons("linda")["5 Min."])
                _, _, saved = next(self.dispatcher.history.receipts("linda"))
                saved.pop("detail")
                saved["title"] = f"{old} ℹ️ Alle: FB: @Linda"
                await self.dispatcher.actions.async_due(
                    datetime.fromisoformat(self.route()["due"])
                )
                sent = self.phones["linda"][-1]
                self.assertEqual(sent["title"], f"{icon} ℹ️ Alle: FB: @Linda")
                self.assertEqual(
                    sent["message"], f"Text\n\n{detail}" if detail else "Text"
                )

    async def test_ios_actions_are_optional_private_and_unique_per_delivery_and_device(
        self,
    ):
        self.profiles[0]["notify_targets"].append(
            self.phone("tablet", "linda", "iPadOS")
        )
        await self.send(["linda", "johannes"], data={"url": "/lovelace/office"})
        buttons = self.buttons("linda")
        self.assertEqual(list(buttons), ["Gelesen", "5 Min.", "30 Min.", "60 Min."])
        self.assertEqual(self.phones["linda"][0]["data"]["url"], "/lovelace/office")
        self.assertNotEqual(buttons, self.buttons("tablet"))
        self.assertNotEqual(buttons, self.buttons("johannes"))
        self.assertNotIn("read", self.route())
        for invalid_owner in (None, "johannes"):
            await self.press(buttons["Gelesen"], invalid_owner, user_id="linda")
        self.assertNotIn("read", self.route())
        await self.press("UNRELATED", "linda")
        await self.press(buttons["Gelesen"])
        self.assertTrue(self.route()["read"])
        self.assertNotIn("read", self.route("johannes"))
        await self.press(buttons["5 Min."])
        self.assertNotIn("due", self.route())
        self.assertNotIn("ND1:", str(self.rows("linda")))
        self.assertNotIn("registration_", str(self.rows("linda")))
        await self.send()
        self.assertNotEqual(buttons["5 Min."], self.buttons("linda")["5 Min."])
        self.assertNotIn("read", self.route())

    async def test_all_durations_start_on_tap_and_expire_only_once_on_requesting_device(
        self,
    ):
        self.profiles[0]["notify_targets"].append(self.phone("tablet", "linda"))
        for i, minutes in enumerate((5, 30, 60)):
            with self.subTest(minutes=minutes):
                await self.send("alle", type="warning")
                buttons = self.buttons("linda")
                with patch(
                    "custom_components.notification_dispatcher.push_actions.dt_util.utcnow",
                    return_value=MONDAY,
                ):
                    await self.press(buttons[f"{minutes} Min."])
                due = MONDAY + timedelta(minutes=minutes)
                await self.press(buttons["60 Min."])
                await self.press(self.buttons("tablet")["5 Min."])
                self.assertEqual(self.route()["due"], due.isoformat())
                await self.dispatcher.actions.async_due(due - timedelta(seconds=1))
                self.assertEqual(len(self.phones["linda"]), 2 * i + 1)
                await self.dispatcher.actions.async_due(due)
                await self.dispatcher.actions.async_due(due)
                await self.press(buttons["30 Min."])
                self.assertEqual(len(self.phones["linda"]), 2 * i + 2)
                self.assertEqual(len(self.bell), i + 1)
                for other in ("johannes", "mara", "tablet"):
                    self.assertEqual(len(self.phones[other]), i + 1)
                self.assertEqual(self.route()["repeat"], "sent")
                self.assertNotIn("due", self.route())
                self.assertNotEqual(buttons, self.buttons("linda"))

    async def test_filters_before_original_fallback_and_repeat(self):
        scenarios = (
            ({"only_when_home": True}, "person_not_home"),
            (
                {
                    "always_notify": False,
                    "weekday_window": "00:00-23:59",
                    "dnd_window": "11:00-13:00",
                },
                "dnd_active",
            ),
            (
                {"always_notify": False, "weekday_window": "14:00-20:00"},
                "outside_weekday_window",
            ),
            ({"enabled_types": []}, "type_not_enabled"),
        )
        for settings, reason in scenarios:
            with (
                self.subTest(reason=reason),
                patch(
                    "custom_components.notification_dispatcher.dispatcher.dt_util.now",
                    return_value=MONDAY,
                ),
            ):
                profile = self.profiles[0]
                before = dict(profile)
                await self.send()
                await self.press(self.buttons("linda")["5 Min."])
                due = datetime.fromisoformat(self.route()["due"])
                profile.update(settings)
                counts = {k: len(v) for k, v in self.phones.items()}
                await self.dispatcher.actions.async_due(due)
                self.assertEqual(self.route()["repeat_reason"], reason)
                self.assertEqual({k: len(v) for k, v in self.phones.items()}, counts)
                self.profiles[1]["only_when_home"] = True
                await self.send()
                self.assertEqual(self.route()["reason"], reason)
                self.assertEqual(
                    self.route()["fallback"],
                    None if reason == "type_not_enabled" else "blocked",
                )
                self.assertEqual({k: len(v) for k, v in self.phones.items()}, counts)
                profile.clear()
                profile.update(before)
        self.assertFalse(self.bell)

    async def test_critical_broadcast_and_bell_but_personal_repeat_honors_rules(self):
        self.profiles[0]["only_when_home"] = True
        await self.send("johannes", type="critical")
        self.assertEqual([len(v) for v in self.phones.values()], [1, 1, 1])
        self.assertEqual(
            self.phones["linda"][0]["data"]["push"]["interruption-level"], "critical"
        )
        await self.press(self.buttons("linda")["5 Min."])
        await self.dispatcher.actions.async_due(
            datetime.fromisoformat(self.route()["due"])
        )
        self.assertEqual(self.route()["repeat_reason"], "person_not_home")
        self.assertEqual([len(v) for v in self.phones.values()], [1, 1, 1])
        await self.press(self.buttons("johannes")["30 Min."], "johannes")
        await self.dispatcher.actions.async_due(
            datetime.fromisoformat(self.route("johannes")["due"])
        )
        self.assertEqual([len(v) for v in self.phones.values()], [1, 2, 1])
        self.assertEqual(len(self.bell), 1)

    async def test_home_to_away_dnd_start_and_weekend_transition_while_snoozed(self):
        profile = self.profiles[0]
        profile.update(
            only_when_home=True,
            always_notify=False,
            weekday_window="00:00-23:59",
            weekend_window="",
            dnd_window="",
        )
        friday = MONDAY + timedelta(days=4)
        for start, reason in (
            (MONDAY, "person_not_home"),
            (MONDAY.replace(hour=21, minute=58), "dnd_active"),
            (friday.replace(hour=23, minute=58), "weekend_disabled"),
        ):
            with self.subTest(reason=reason):
                self.hass.states.async_set("person.linda", "home")
                profile["dnd_window"] = "22:00-07:00" if reason == "dnd_active" else ""
                profile["always_notify"] = (
                    reason == "dnd_active"
                )  # An explicit legacy DND still applies.
                with (
                    patch(
                        "custom_components.notification_dispatcher.dispatcher.dt_util.now",
                        return_value=start,
                    ),
                    patch(
                        "custom_components.notification_dispatcher.push_actions.dt_util.utcnow",
                        return_value=start,
                    ),
                ):
                    await self.send()
                    self.assertEqual(self.route()["status"], "sent")
                    await self.press(self.buttons("linda")["5 Min."])
                count = len(self.phones["linda"])
                if reason == "person_not_home":
                    self.hass.states.async_set("person.linda", "not_home")
                due = start + timedelta(minutes=5)
                with patch(
                    "custom_components.notification_dispatcher.dispatcher.dt_util.now",
                    return_value=due,
                ):
                    await self.dispatcher.actions.async_due(due)
                self.assertEqual(self.route()["repeat_reason"], reason)
                self.assertEqual(len(self.phones["linda"]), count)
                self.assertEqual(self.phones["johannes"], [])

    async def test_android_menu_is_filtered_and_has_three_native_durations(self):
        self.mobile["config_entries"]["webhook_linda"].data["os_name"] = "Android"
        await self.send()
        buttons = self.buttons("linda")
        self.assertEqual(list(buttons), ["Gelesen", "Erinnern ..."])
        await self.press(buttons["Erinnern ..."])
        await self.press(buttons["Erinnern ..."])
        self.assertEqual(len(self.phones["linda"]), 2)
        self.assertEqual(list(self.buttons("linda")), ["5 Min.", "30 Min.", "60 Min."])
        await self.press(self.buttons("linda")["30 Min."])
        await self.dispatcher.actions.async_due(
            datetime.fromisoformat(self.route()["due"])
        )
        self.profiles[0]["only_when_home"] = True
        await self.press(self.buttons("linda")["Erinnern ..."])
        self.assertEqual(len(self.phones["linda"]), 3)
        self.assertEqual(self.route()["repeat_reason"], "person_not_home")

    async def test_restart_restores_timer_read_cancels_and_busy_history_does_not_evict_pending(
        self,
    ):
        await self.send()
        buttons = self.buttons("linda")
        await self.press(buttons["5 Min."])
        await self.press(buttons["Gelesen"])
        self.assertTrue(self.route()["read"])
        self.assertNotIn("due", self.route())
        await self.send(title="Please remind me")
        await self.press(self.buttons("linda")["30 Min."])
        due = datetime.fromisoformat(self.route()["due"])
        for n in range(51):
            await self.send(title=str(n))
        self.assertEqual(len(self.rows("linda")), 50)
        await self.close()
        with patch(
            "custom_components.notification_dispatcher.push_actions.async_track_point_in_utc_time"
        ) as track:
            await async_setup_entry(self.hass, self.entry)
            self.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
            await self.hass.async_block_till_done()
            self.assertEqual(track.call_args.args[2], due)
            await track.call_args.args[1](due)
        self.assertEqual(len(self.phones["linda"]), 54)
        self.assertIn("Please remind me", self.phones["linda"][-1]["title"])
        self.assertEqual(self.phones["johannes"], [])

    async def test_current_profile_target_registration_and_account_are_rechecked(self):
        profile = self.profiles[0]
        reg = self.mobile["config_entries"]["webhook_linda"]
        for change in (
            "person_account",
            "device_account",
            "registration",
            "target",
            "profile",
        ):
            with self.subTest(change=change):
                await self.send()
                await self.press(self.buttons("linda")["60 Min."])
                due = datetime.fromisoformat(self.route()["due"])
                count = len(self.phones["linda"])
                if change == "person_account":
                    self.entities["person.linda"].extra_state_attributes["user_id"] = (
                        "mara"
                    )
                elif change == "device_account":
                    reg.data["user_id"] = "mara"
                elif change == "registration":
                    reg.entry_id = "replacement"
                elif change == "target":
                    profile["notify_targets"] = ["notify.mobile_app_johannes"]
                else:
                    self.profiles.remove(profile)
                await self.dispatcher.actions.async_due(due)
                self.assertEqual(len(self.phones["linda"]), count)
                self.assertEqual(self.route()["repeat_reason"], "recipient_changed")
                self.entities["person.linda"].extra_state_attributes[
                    "user_id"
                ] = reg.data["user_id"] = "linda"
                reg.entry_id = "registration_linda"
                profile["notify_targets"] = ["notify.mobile_app_linda"]
                if change == "profile":
                    self.profiles.insert(0, profile)
        self.assertFalse(self.phones["johannes"])

    async def test_fallback_buttons_belong_to_backup_and_never_forward_twice(self):
        self.profiles[0]["only_when_home"] = True
        await self.send()
        buttons = self.buttons("johannes")
        await self.press(buttons["5 Min."], "linda")
        self.assertNotIn("due", self.route("johannes"))
        await self.press(buttons["5 Min."], "johannes")
        self.profiles[1]["only_when_home"] = True
        self.fallback["group_members"] = ["mara"]
        await self.dispatcher.actions.async_due(
            datetime.fromisoformat(self.route("johannes")["due"])
        )
        self.assertEqual(self.route("johannes")["repeat_reason"], "person_not_home")
        self.assertEqual(self.route()["fallback"], "sent")
        self.assertFalse(self.phones["mara"])

    async def test_non_companion_dry_run_system_commands_custom_buttons_and_failed_push(
        self,
    ):
        await self.send("system")
        await self.send(dry_run=True)
        self.assertFalse(self.rows("linda"))
        self.assertFalse(self.phones["linda"])
        await self.send(message="clear_notification", data={"tag": "door"})
        self.assertEqual(self.phones["linda"][-1]["data"], {"tag": "door"})
        own = [{"action": "MY_ACTION", "title": "Garage"}]
        await self.send(data={"actions": own})
        self.assertEqual(self.phones["linda"][-1]["data"]["actions"][0], own[0])
        self.profiles[0]["notify_targets"] = ["notify.linda", "notify.mobile_app_mara"]
        await self.send()
        self.assertNotIn("data", self.pushes["linda"][-1])
        self.assertNotIn("data", self.phones["mara"][-1])
        self.profiles[0]["notify_targets"] = ["notify.mobile_app_linda"]

        @callback
        def fail(call):
            raise ConnectionError("offline")

        self.hass.services.async_register("notify", "mobile_app_linda", fail)
        receipts = len(list(self.dispatcher.history.receipts()))
        await self.send()
        self.assertEqual(self.route()["status"], "failed")
        self.assertEqual(len(list(self.dispatcher.history.receipts())), receipts)

    async def test_notify_entity_maps_to_its_actual_mobile_app_registration(self):
        self.profiles[0]["notify_targets"] = ["notify.renamed_2"]
        self.hass.states.async_set("notify.renamed_2", "unknown")
        registry = Mock()
        registry.async_get.return_value = SimpleNamespace(
            platform="mobile_app", config_entry_id="registration_linda"
        )
        with patch(
            "custom_components.notification_dispatcher.push_actions.er.async_get",
            return_value=registry,
        ):
            await self.send()
            await self.press(self.buttons("linda")["5 Min."])
            await self.dispatcher.actions.async_due(
                datetime.fromisoformat(self.route()["due"])
            )
        self.assertEqual(len(self.phones["linda"]), 2)
        self.assertFalse(self.phones["johannes"])

    async def test_second_phone_finishing_late_cannot_reset_first_phones_timer(self):
        self.profiles[0]["notify_targets"].append(self.phone("tablet", "linda"))
        entered, release = asyncio.Event(), asyncio.Event()

        async def slow(call):
            self.phones["tablet"].append(dict(call.data))
            entered.set()
            await release.wait()

        self.hass.services.async_register("notify", "mobile_app_tablet", slow)
        send = asyncio.create_task(self.send())
        try:
            async with asyncio.timeout(5):
                await entered.wait()
            await self.dispatcher.actions._on_action(
                Event(
                    EVENT_ACTION,
                    {"action": self.buttons("linda")["5 Min."]},
                    context=Context(user_id="linda"),
                )
            )
            due = self.route()["due"]
        finally:
            release.set()
            await send
        await self.press(self.buttons("tablet")["60 Min."])
        self.assertEqual(self.route()["due"], due)
        await self.dispatcher.actions.async_due(datetime.fromisoformat(due))
        self.assertEqual(len(self.phones["linda"]), 2)
        self.assertEqual(len(self.phones["tablet"]), 1)

    async def test_failed_personal_handoff_is_not_retried_or_forwarded(self):
        await self.send()
        await self.press(self.buttons("linda")["5 Min."])
        due = datetime.fromisoformat(self.route()["due"])
        attempts = []

        @callback
        def fail(call):
            attempts.append(call)
            raise ConnectionError("offline")

        self.hass.services.async_register("notify", "mobile_app_linda", fail)
        await self.dispatcher.actions.async_due(due)
        await self.dispatcher.actions.async_due(due)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(self.route()["repeat"], "failed")
        self.assertEqual(self.route()["repeat_reason"], "notify_failed")
        self.assertFalse(self.phones["johannes"])
        self.assertFalse(self.bell)
