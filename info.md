# Notification Dispatcher

Central notification dispatcher for Home Assistant.

The 1.x series is **Herald**; 2.x is **Pulse**. The integration name and action remain unchanged.

**2.0.0 Pulse:** Opt in to **Live activities** under **My availability**. Choose `live` in the existing send action to start or update a native Companion activity; reuse its title and targets, and select **End** to clear it. Choose an icon, color, progress and countdown in the action editor, or pass additional app data. Presence, schedules, fallback, classic notifications and existing automations keep working. [Companion requirements](https://companion.home-assistant.io/docs/notifications/live-activities/).

Use this integration to define Home Assistant people once, select one or more existing notify targets for each person, configure compact delivery windows and DND rules, use the built-in all/alle target or your own groups, and call one action from automations:

```yaml
action: notification_dispatcher.send
data:
  title: "Door"
  message: "The front door is open."
  type: warning
  target:
    - person.johannes
```

After installing through HACS, restart Home Assistant and add **Notification Dispatcher** from **Settings > Devices & services**.

Built-in groups:

- `all/alle` (non-removable)
- `fallback` (non-removable): receives rerouted notifications when originally selected recipients are skipped because of schedule, DND, or home checks.

**Herald 1.7:** Mark a Companion push as read or be reminded in 5, 30, or 60 minutes directly from the notification. Personal reminders recheck the recipient's current rules, go only to the requesting device, and never create another system or fallback notification. No changes to automations are required.

**Herald 1.9:** Open the **Benachrichtigen** sidebar panel and select **My availability**. Edit one day or several together using the weekly picker, choose precise times or an all-day window, or switch to 24/7. Existing schedules and sidebar bookmarks continue to work. Personal preferences take effect on save without administrator access or a restart.

Release highlight:

- `v1.2.0 Herald`: adds built-in fallback-group based rerouting for skipped recipients.
