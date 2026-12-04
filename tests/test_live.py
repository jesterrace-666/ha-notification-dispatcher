"""Native Companion live delivery without changing the existing dispatcher contract."""

from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from test_push_actions import MONDAY, MobileFixture
from yaml import safe_load

from custom_components.notification_dispatcher import async_setup_entry
from custom_components.notification_dispatcher.const import DOMAIN
from custom_components.notification_dispatcher.live import supports_live
from custom_components.notification_dispatcher.push_actions import Endpoint


class LiveTests(MobileFixture, IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        for profile in self.profiles:
            profile["enabled_types"].append("live")
            self.mobile["config_entries"]["webhook_" + profile["id"]].data[
                "os_version"
            ] = "26.1"
        # Simulate capable iPhones on both CI cores; the actual gate is tested separately.
        self.enterContext(
            patch(
                "custom_components.notification_dispatcher.live.CORE_SUPPORTS_IOS", True
            )
        )

    async def live(self, target="linda", **fields):
        return await self.send(target, type="live", **fields)

    async def test_native_start_update_countdown_icons_and_one_private_history_row(
        self,
    ):
        await self.live(dry_run=True)
        self.assertFalse(self.dispatcher.live.active)
        self.assertFalse(self.phones["linda"])
        self.assertFalse(self.rows("linda"))
        await self.live(
            message="Spülen",
            live_progress=35,
            live_remaining={"minutes": 12},
            notification_icon="mdi:washing-machine",
            icon_color=[0, 128, 255],
            data={
                "url": "/lovelace/laundry",
                "progress_bar_color": "#FAFAFA",
                "live_update": False,
            },
        )
        first = self.phones["linda"][0]
        tag = first["data"]["tag"]
        self.assertRegex(tag, r"^nd_live_[a-f0-9]{32}$")
        self.assertEqual(first["title"], "👤 Büro")
        self.assertEqual(
            first["data"],
            {
                "live_update": True,
                "tag": tag,
                "alert_once": True,
                "progress": 35,
                "progress_max": 100,
                "when": 720,
                "when_relative": True,
                "chronometer": True,
                "notification_icon": "mdi:washing-machine",
                "color": "#0080FF",
                "notification_icon_color": "#0080FF",
                "url": "/lovelace/laundry",
                "progress_bar_color": "#FAFAFA",
            },
        )
        route = self.rows("linda")[0]["routes"][0]
        self.assertEqual((route["progress"], route["remaining"]), (35, 720))
        self.assertNotIn("url", route)
        await self.live(message="Schleudern", live_progress=100)
        self.assertEqual(self.phones["linda"][1]["title"], "👤 Büro")
        updated = self.phones["linda"][1]["data"]
        self.assertEqual(updated["tag"], tag)
        self.assertEqual(updated["notification_icon"], "mdi:washing-machine")
        self.assertEqual(updated["notification_icon_color"], "#0080FF")
        self.assertNotIn("actions", updated)
        self.assertNotIn("when", updated)
        self.assertEqual(len(self.rows("linda")), 1)
        self.assertEqual(self.rows("linda")[0]["message"], "Schleudern")
        self.assertEqual(self.rows("linda")[0]["type"], "live")
        route = self.rows("linda")[0]["routes"][0]
        self.assertEqual(route["progress"], 100)
        self.assertNotIn("remaining", route)
        self.assertFalse(list(self.dispatcher.history.receipts()))
        self.assertFalse(self.rows("mara"))
        self.assertFalse(self.bell)

    async def test_filters_fallback_group_edits_restart_and_silent_end(self):
        linda, johannes, _ = self.profiles
        linda["only_when_home"] = True
        await self.live(message="Nur für Vertretung", live_progress=0, live_remaining={"minutes": 10})
        tag = self.phones["johannes"][-1]["data"]["tag"]
        self.assertEqual(self.phones["johannes"][-1]["title"], "↪️ Büro")
        self.assertEqual(
            self.phones["johannes"][-1]["message"], "Nur für Vertretung\n\nFB: @Linda"
        )
        self.assertFalse(self.phones["linda"])
        self.assertEqual(self.rows("linda")[0]["routes"][0]["fallback"], "sent")
        self.assertNotIn("remaining", self.rows("linda")[0]["routes"][0])
        self.assertEqual(self.rows("johannes")[0]["routes"][0]["progress"], 0)
        self.hass.states.async_set("person.linda", "home")
        await self.live(message="Wieder zuhause")
        self.assertEqual(self.phones["linda"][0]["data"]["tag"], tag)
        self.assertEqual(self.rows("johannes")[0]["message"], "Nur für Vertretung")
        linda["enabled_types"].remove("live")
        johannes["dnd_window"] = "00:00-23:59"
        self.fallback["group_members"] = ["mara"]
        await self.close()
        await async_setup_entry(self.hass, self.entry)
        preview = await self.live(message="clear_notification", dry_run=True)
        self.assertEqual(len(preview["sent"]), 2)
        self.assertEqual(len(self.phones["linda"]), 1)
        await self.live(message="clear_notification")
        for name in ("linda", "johannes"):
            self.assertEqual(
                self.phones[name][-1],
                {"message": "clear_notification", "data": {"tag": tag}},
            )
        self.assertFalse(self.phones["mara"])
        self.assertFalse(self.dispatcher.live.active)
        self.assertFalse((await self.live(live_mode="end"))["sent"])

    async def test_multiple_people_and_group_live_activity_use_only_symbols_in_title(
        self,
    ):
        self.entry.options["groups"].append(
            {"name": "Admins", "group_members": ["linda", "johannes"]}
        )
        for target, title, body in (
            (["linda", "johannes"], "👥 Waschmaschine", "Spült"),
            ("admins", "🏷️ Waschmaschine", "Spült\n\n@Admins"),
        ):
            await self.live(
                target,
                title="Waschmaschine",
                message="Spült",
                notification_icon="mdi:washing-machine",
            )
            for user in ("linda", "johannes"):
                push = self.phones[user][-1]
                self.assertEqual((push["title"], push["message"]), (title, body))
                self.assertTrue(push["data"]["live_update"])
                self.assertEqual(
                    push["data"]["notification_icon"], "mdi:washing-machine"
                )

    async def test_disabled_type_dnd_and_day_window_do_not_push(self):
        linda, johannes, _ = self.profiles
        linda["enabled_types"].remove("live")
        await self.live()
        self.assertEqual(
            self.rows("linda")[0]["routes"][0]["reason"], "type_not_enabled"
        )
        self.assertFalse(self.phones["johannes"])
        linda["enabled_types"].append("live")
        linda.update(always_notify=False, day_windows={})
        johannes["dnd_window"] = "00:00-23:59"
        with patch(
            "custom_components.notification_dispatcher.dispatcher.dt_util.now",
            return_value=MONDAY,
        ):
            await self.live()
        self.assertEqual(self.rows("linda")[0]["routes"][0]["reason"], "day_disabled")
        self.assertEqual(self.rows("johannes")[0]["routes"][0]["reason"], "dnd_active")
        self.assertFalse(any(self.phones.values()))

    async def test_unsupported_targets_are_not_sent_a_plain_banner_and_opt_in_bell(
        self,
    ):
        self.profiles[0]["notify_targets"] = ["notify.linda"]
        outcome = await self.live()
        self.assertEqual(outcome["skipped"][0]["reason"], "live_unsupported")
        self.assertFalse(self.pushes["linda"])
        self.assertFalse(self.bell)
        self.profiles[0]["notify_targets"] = ["notify.mobile_app_linda"]
        outcome = await self.live(["system", "linda"])
        tag = self.phones["linda"][0]["data"]["tag"]
        self.assertEqual(outcome["persistent"][0]["notification_id"], tag)
        self.assertEqual(len(self.bell), 1)
        await self.live(["linda", "system"], message="clear_notification")
        self.assertEqual(len(self.bell), 2)
        self.assertFalse(self.dispatcher.live.active)

    async def test_identity_per_audience_and_id_and_end_does_not_cross_devices(self):
        await self.live("all", live_id="washer")
        self.assertEqual(self.phones["linda"][-1]["title"], "🌐 Büro")
        shared = self.phones["linda"][-1]["data"]["tag"]
        await self.live("linda", live_id="washer")
        private = self.phones["linda"][-1]["data"]["tag"]
        self.assertNotEqual(private, shared)
        await self.live("person.linda", title="Changed title", data={"tag": "washer"})
        self.assertEqual(self.phones["linda"][-1]["data"]["tag"], private)
        await self.live("linda", live_id="another")
        self.assertNotEqual(self.phones["linda"][-1]["data"]["tag"], private)
        # No unrelated phone or new registration may receive a removal command.
        self.mobile["config_entries"]["webhook_linda"].entry_id = "replacement"
        cleared = await self.live("linda", title="", live_id="washer", live_mode="end")
        self.assertEqual(cleared["skipped"][0]["reason"], "recipient_changed")
        self.assertFalse(cleared["sent"])
        self.assertEqual(len(self.phones["mara"]), 1)
        self.assertIn(shared, self.dispatcher.live.active)

    async def test_retry_failed_end_does_not_resend_successes(self):
        await self.live("alle", live_id="run")

        @callback
        def offline(call):
            raise ConnectionError("offline")

        self.hass.services.async_register("notify", "mobile_app_johannes", offline)
        result = await self.live("all", live_id="run", live_mode="end")
        self.assertEqual(len(result["sent"]), 2)
        self.assertEqual(len(result["failed"]), 1)
        self.phone("johannes", "johannes")
        result = await self.live("all", live_id="run", live_mode="end")
        self.assertEqual(len(result["sent"]), 1)
        self.assertFalse(self.dispatcher.live.active)
        self.assertEqual(len(self.phones["linda"]), 2)

    async def test_editor_round_trip_and_legacy_empty_data(self):
        path = (
            Path(__file__).resolve().parents[1]
            / "custom_components"
            / DOMAIN
            / "services.yaml"
        )
        fields = safe_load(path.read_text(encoding="utf-8"))["send"]["fields"]
        self.assertEqual(fields["type"]["default"], "info")
        self.assertTrue(fields["message"]["required"])
        self.assertEqual(
            fields["type"]["selector"]["select"]["options"],
            ["critical", "warning", "info", "reminder", "live"],
        )
        self.assertIn(
            "icon", fields["appearance"]["fields"]["notification_icon"]["selector"]
        )
        for empty in (None, "none", {}):
            await self.send(data=empty)
            self.assertEqual(self.rows("linda")[0]["type"], "info")
            self.assertNotIn("live_update", self.phones["linda"][-1]["data"])
        self.hass.states.async_set(
            "sensor.dispatcher_linda", "configured", {"dispatcher_target_key": "linda"}
        )
        await self.hass.services.async_call(
            DOMAIN,
            "send",
            {"type": "live", "title": "Waschmaschine", "message": "Start"},
            target={"entity_id": "sensor.dispatcher_linda"},
            blocking=True,
        )
        tag = self.phones["linda"][-1]["data"]["tag"]
        await self.live("person.linda", title="Waschmaschine", message="Spülen")
        self.assertEqual(self.phones["linda"][-1]["data"]["tag"], tag)
        await self.hass.services.async_call(
            DOMAIN,
            "send",
            {"type": "live", "title": "Waschmaschine", "live_mode": "end"},
            target={"entity_id": "sensor.dispatcher_linda"},
            blocking=True,
        )
        self.assertEqual(
            self.phones["linda"][-1],
            {"message": "clear_notification", "data": {"tag": tag}},
        )

    async def test_validation_and_existing_push_payloads(self):
        for fields in (
            {"title": ""},
            {"live_progress": 12.5},
            {"message": "command_activity"},
        ):
            with self.subTest(fields=fields), self.assertRaises(HomeAssistantError):
                await self.live(**fields)
        with self.assertRaises(HomeAssistantError):
            await self.send(live_mode="end")
        with self.assertRaises(HomeAssistantError):
            await self.send(data={"live_update": True})
        self.assertFalse(self.phones["linda"])
        await self.send(
            type="critical",
            notification_icon="mdi:fire",
            icon_color=[255, 0, 0],
            data={"url": "/lovelace/alarm", "push": {"badge": 3}},
        )
        data = self.phones["linda"][-1]["data"]
        self.assertEqual(data["push"]["interruption-level"], "critical")
        self.assertEqual(data["push"]["badge"], 3)
        self.assertEqual(data["notification_icon"], "mdi:fire")
        self.assertEqual(data["color"], "#FF0000")
        self.assertIn("actions", data)
        self.assertNotIn("live_update", data)
        self.assertEqual(len(self.bell), 1)

    async def test_mixed_profiles_one_plain_completion_even_after_reload(self):
        linda, johannes, _ = self.profiles
        linda["enabled_types"].remove("live")
        # A legacy shared configuration must not bypass the registration owner's opt-out.
        johannes["notify_targets"].append("notify.mobile_app_linda")
        target = ["linda", "johannes"]
        for progress in (0, 60, 100):
            await self.live(target, live_id="dishwasher", title="Spülmaschine",
                            live_progress=progress, notification_icon="mdi:dishwasher")
        self.assertFalse(self.phones["linda"])
        self.assertEqual(len(self.phones["johannes"]), 3)
        await self.close()
        await async_setup_entry(self.hass, self.entry)
        end = {"live_id": "dishwasher", "title": "", "message": "", "live_mode": "end"}
        await self.live(target, dry_run=True, **end)
        self.assertFalse(self.phones["linda"])
        await self.live(target, **end)
        self.assertEqual(len(self.phones["linda"]), 1)
        push = self.phones["linda"][0]
        self.assertIn("Spülmaschine", push["title"])
        self.assertEqual(push["message"], "Vorgang beendet.")
        self.assertEqual(push["data"]["notification_icon"], "mdi:dishwasher")
        self.assertTrue({"tag", "progress", "live_update", "chronometer"}.isdisjoint(push["data"]))
        self.assertEqual(self.phones["johannes"][-1]["message"], "clear_notification")
        self.assertEqual(self.rows("linda")[0]["type"], "info")
        self.assertFalse((await self.live(target, **end))["sent"])
        self.assertFalse(self.bell)

    async def test_opt_out_clears_display_without_waiting_for_next_update(self):
        await self.live("all")
        tag = self.phones["linda"][0]["data"]["tag"]
        self.profiles[0]["enabled_types"].remove("live")
        listener = self.entry.add_update_listener.call_args.args[0]
        await listener(self.hass, self.entry)
        await listener(self.hass, self.entry)
        self.assertEqual(self.phones["linda"][1:], [{"message": "clear_notification", "data": {"tag": tag}}])
        self.assertEqual(len(self.phones["johannes"]), 1)
        await self.live("all", live_progress=100)
        self.assertEqual(len(self.phones["linda"]), 2)
        await self.live("all", live_mode="end", message="Geschirr ist fertig.")
        self.assertEqual(self.phones["linda"][-1]["message"], "Geschirr ist fertig.")

    async def test_completion_without_any_live_receiver_obeys_current_info_filters(self):
        linda = self.profiles[0]
        linda["enabled_types"].remove("live")
        for reason, changes in (
            ("type_not_enabled", {"enabled_types": []}),
            ("person_not_home", {"only_when_home": True}),
            ("dnd_active", {"dnd_window": "00:00-23:59"}),
            ("day_disabled", {"always_notify": False, "day_windows": {}}),
        ):
            with self.subTest(reason=reason), patch(
                "custom_components.notification_dispatcher.dispatcher.dt_util.now", return_value=MONDAY
            ):
                saved = dict(linda)
                await self.live(live_id="wash")
                linda.update(changes)
                outcome = await self.live(live_id="wash", live_mode="end")
                self.assertEqual(outcome["skipped"][0]["reason"], reason)
                self.assertFalse(any(self.phones.values()))
                linda.clear()
                linda.update(saved)
        waiting = await self.live(live_id="wash")
        self.assertEqual(waiting["waiting"], [{"profile": "Linda"}])
        self.assertFalse(waiting["sent"])
        await self.live(live_id="wash", live_mode="end", message="Fertig.")
        self.assertEqual([p["message"] for p in self.phones["linda"]], ["Fertig."])

    async def test_completion_cannot_transfer_to_a_new_group_member_or_account(self):
        for p in self.profiles:
            p["enabled_types"].remove("live")
        group = {"name": "Familie", "group_members": ["linda", "mara"]}
        self.entry.options["groups"].append(group)
        await self.live("familie")
        group["group_members"] = ["mara", "johannes"]
        self.entities["person.mara"].extra_state_attributes["user_id"] = "new_owner"
        await self.live("familie", live_mode="end")
        self.assertFalse(any(self.phones.values()))

    async def test_known_unsupported_os_and_core(self):
        for os, version, supported in (
            ("iOS", "17.1", False),
            ("iOS", "17.2", True),
            ("iOS", "", False),
            ("Android", "15", False),
            ("Android", "35", False),
            ("Android", "16", True),
            ("Android", "36", True),
            ("macOS", "26", False),
        ):
            with self.subTest(os=os, version=version):
                self.assertEqual(
                    supports_live(Endpoint("svc", "abc", "u", os.lower(), version)),
                    supported,
                )
        with patch(
            "custom_components.notification_dispatcher.live.CORE_SUPPORTS_IOS", False
        ):
            result = await self.live()
            self.assertEqual(result["skipped"][0]["reason"], "live_unsupported")
            self.assertFalse(self.phones["linda"])
