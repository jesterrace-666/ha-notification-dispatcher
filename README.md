# Home Assistant Notification Dispatcher

Eine Custom Integration fuer Home Assistant, die Benachrichtigungen zentral an Personen verteilt.

## Release-Linie

Die 1.x-Reihe heißt **Herald**, die 2.x-Reihe ab `2.0.0` **Pulse**.
Der technische Name bleibt unveraendert:

- Integration: `Notification Dispatcher`
- Domain: `notification_dispatcher`
- Action: `notification_dispatcher.send`

## Was sie kann

- Personenprofile in der Home-Assistant-UI verwalten
- pro Person eine `person.*` Entitaet und eine oder mehrere vorhandene `notify.*` Ziele auswaehlen
- fest eingebautes Ziel `all`/`alle`, das alle konfigurierten Personen auswaehlt
- fest eingebaute, nicht loeschbare Gruppe `Fallback` fuer Umleitungen
- eigene Gruppen aus Personen anlegen, z.B. `familie`
- Zustellung nach Typ steuern: `critical`, `warning`, `info`, `reminder`, `live`
- Werktage und Wochenende mit kompakten Zeitfenstern wie `08:00-22:00` versehen
- alternativ rund um die Uhr zustellen; gespeicherte Ruhezeiten berücksichtigen
- optional nur zustellen, wenn die Person zuhause ist
- kritische Nachrichten immer zustellen, unabhaengig von Zeit, DND und Anwesenheit
- automatische Fallback-Zustellung: wenn ein Ziel wegen Zeitfenster, DND oder Zuhause-Pruefung nicht erreicht wird
- Icons vor dem Titel und persistente Home-Assistant-Benachrichtigung fuer `warning` und `critical`

Bei Live-Aktivitäten steht nur das Empfänger-Symbol vor deinem Titel, zum Beispiel **👥 Waschmaschine**. Bei anderen Nachrichten folgt auf das Empfänger-Symbol der Nachrichtentyp, zum Beispiel **👥 ⚠️ Luftfeuchtigkeit im Büro**. Das Empfänger-Symbol bedeutet: 👤 eine Person, 👥 mehrere einzeln gewählte Personen, 🏷️ Dispatcher-Gruppe, 🌐 alle, ↪️ Weiterleitung, 🖥️ HA-Glocke. Mitglieder einer ausgewählten Gruppe sehen deren Namen (z. B. `@Admins`) unter dem Push-Text.

Die Action erwartet im Kern:

1. `title`
2. `message`
3. `type`: `critical`, `info`, `warning`, `reminder` oder `live`
4. `target`: Personen, Dispatcher-Gruppen, `alle` oder `system`. Mehrere Ziele sind kombinierbar. Bei `critical` erreicht die Nachricht immer alle konfigurierten Personen.

## Dispatcher

**2.4.0 Pulse:** Wer Live-Aktivitäten ausschaltet, bekommt keine Fortschrittsmeldungen. Ist **Info** eingeschaltet, gibt es beim Ende eines adressierten Vorgangs stattdessen eine normale Nachricht. Mit **Live** und **Info** aus bleibt der Vorgang stumm.

Seit **2.2.1 Pulse** nutzt die Zeitleiste die volle Panelbreite und die verfügbare Höhe. Das Datum bleibt beim Scrollen sichtbar. Uhrzeiten mit Sekunden und Nachrichtensymbole stehen links, Nachricht, Zustellstatus und Aktionen rechts. Filter und Geräteauswahl bleiben unverändert.

Einfache Ereignis-Buttons aus neuen Companion-Pushs erscheinen auch im persönlichen Verlauf, zum Beispiel „Tor schließen“. Erst nach Bestätigung löst der Dispatcher das bestehende `mobile_app_notification_action`-Ereignis mit `action` und gegebenenfalls `action_data` aus; die Automation führt die Aktion aus. Das Panel meldet die Anforderung, nicht den Zustand des Geräts. Die Aktion bleibt höchstens eine Stunde gültig und kann im Verlauf einmal angefordert werden. Sie setzt eine tatsächliche Übergabe an ein weiterhin zugeordnetes eigenes Gerät sowie passende Empfängerregeln voraus. Nur von HA oder von Admins versandte einfache Ereignisaktionen sind freigegeben. Links, Texteingabe und gerätegeschützte Aktionen bleiben auf dem Handy. Der Verlauf gibt sich nicht als Mobilgerät aus.

Unter **Seitenleiste → Dispatcher → Verlauf** siehst du die letzten 50 Dispatcher-Nachrichten, die für dich bestimmt waren, einschließlich weitergeleiteter und nicht zugestellter Nachrichten. Bestehende Lesezeichen auf `/notification-verlauf` funktionieren weiterhin. Es ist keine Änderung an bestehenden Automationen nötig. Der Verlauf beginnt nach dem Update auf 1.6.0; Testläufe und reine Systemmeldungen erzeugen keinen persönlichen Eintrag.

- Dein HA-Benutzerkonto muss mit deiner konfigurierten HA-Person verknüpft sein. Ohne diese Zuordnung bleibt der Verlauf leer. Jeder sieht nur seine eigenen Nachrichten, auch Administratoren. Ein später verknüpftes Konto übernimmt keinen fremden Verlauf.
- Eine blockierte Nachricht nennt den Grund (etwa Ruhezeit, Zeitfenster oder Zuhause-Regel) und den tatsächlichen Ausgang der Weiterleitung. „Übergeben“ bedeutet, dass der Notify-Aufruf erfolgreich war; es ist keine Empfangsbestätigung vom Handy.
- Eine Weiterleitung zeigt ↪️ im Titel und **FB: @Linda** bzw. **FB: @Linda +1** unter dem Nachrichtentext. Im eigenen Verlauf der Vertretung stehen die Namen, aber keine fremden Standort- oder Ruhezeitgründe.
- Der Verlauf bleibt bei HA-Neustarts erhalten und wird beim Entfernen der Integration gelöscht. Die HA-Glocke für dauerhafte Systemmeldungen bleibt davon unabhängig.

### Meine Erreichbarkeit

Unter **Dispatcher → Meine Erreichbarkeit** bearbeitest du dein eigenes Dispatcher-Profil, auch ohne Adminrechte. Ab **1.9.0 Herald** zeigt der **Wochenplan** alle sieben Tage. Tippe auf einen Tag, um nur diesen zu ändern, oder auf ein Zeitfenster, um alle zugehörigen Tage gemeinsam zu bearbeiten. **Zeitfenster hinzufügen** bietet freie Mehrfachauswahl sowie die Vorauswahl **Mo–Fr**, **Sa–So** und **Alle Tage**. Jeder Tag kann ein eigenes Fenster haben. Beim Übernehmen siehst du, welche Tage aus einem anderen Fenster übernommen werden.

Wähle Anfang und Ende minutengenau oder **Ganztägig**. Ein Fenster Montag 22:00 bis 06:00 gilt bis Dienstagmorgen, nicht schon Montagfrüh. Ohne eigenes Fenster gibt es nur dann eine reguläre Zustellung, wenn das Fenster des Vortags noch läuft. Bestehende Werktag-/Wochenendpläne behalten bis zur ersten Zeitänderung ihr bisheriges Verhalten. Mit **24/7** pausierst du den Wochenplan, ohne ihn zu verlieren. **Nur wenn zuhause** gilt weiterhin; Info, Warnung und Erinnerung sind einzeln wählbar, neue kritische Meldungen gehen immer durch.

**Speichern** wirkt sofort, auch für Fallback und bereits vorgemerkte persönliche Erinnerungen. 24/7 blendet die Zeitfelder aus und behält die zuletzt gespeicherten Fenster. Eine noch wirksame Ruhezeit aus einem älteren Profil wird angezeigt und kann ausdrücklich aufgehoben werden. Gruppen und Personenzuordnung bleiben in der Integrationsverwaltung. Ohne eindeutige Verknüpfung deines HA-Kontos mit einer Dispatcher-Person lässt sich hier kein Profil bearbeiten.

**2.2.0 Pulse: Meine Geräte.** Unter **Dispatcher → Meine Erreichbarkeit → Meine Geräte** stehen die pushfähigen Companion-Apps, die mit deinem HA-Konto registriert sind. Hake zum Beispiel zuerst dein iPad an und dann dein iPhone ab. Erst **Speichern** ändert die Push-Ziele deines Dispatcher-Profils, auch in der Admin-Ansicht. Neue Geräte sind nicht automatisch ausgewählt. Mindestens ein eigenes Push-Ziel muss bei einer Geräteänderung ausgewählt bleiben. Andere vom Admin konfigurierte Ziele bleiben erhalten; die Anwesenheitstracker deiner HA-Person werden nicht verändert.

Der Verlauf übernimmt die Farben des aktiven HA-Themes. Das Symbol auf der Zeitachse kennzeichnet den Typ (Puls für Live). **Gesendet** bedeutet, dass HA den Versandauftrag ausgeführt hat, nicht, dass die Nachricht auf dem Display erschien. **Gelesen** erscheint nur nach einer Lesemarkierung. Der Filter **Live** zeigt die letzten persönlichen Live-Updates. Bei neuen Updates mit `live_progress` bzw. `live_remaining` erscheinen der übermittelte Fortschritt bzw. die zum Versandzeitpunkt erwartete Endzeit. Ältere Nachrichten bleiben lesbar.

Vorschau mit Beispieldaten: [Wochenplan auf dem Desktop](docs/wochenplan.png) · [Tages- und Uhrzeitpicker auf dem Smartphone](docs/tagespicker.png).

### Direkt auf dem Handy antworten

Ab **1.7.0 Herald** kannst du eine Dispatcher-Mitteilung auf dem iPhone gedrückt halten und **Gelesen**, **5 Min.**, **30 Min.** oder **60 Min.** wählen. Android bietet **Gelesen** und **Erinnern ...** an; die zweite Aktion zeigt die drei Zeiten als Schaltflächen in einer weiteren Mitteilung an. Es ist weder eine Bestätigung erforderlich noch eine zusätzliche Automation. Ohne Auswahl passiert nichts.

- **Gelesen** markiert nur deinen Eintrag im Notification Verlauf und storniert eine dafür vorgemerkte Erinnerung. Die gemeinsame HA-Systemmeldung und die Nachrichten anderer Personen bleiben unverändert.
- Die Erinnerung geht nur an das Gerät, auf dem du die Zeit gewählt hast. Bei Fälligkeit prüft der Dispatcher deine **aktuellen** Einstellungen: Nachrichtentyp, Anwesenheit, Wochentag und Zeitfenster sowie eine gegebenenfalls aktive Ruhezeit. Wird die Erinnerung blockiert, steht der Grund in deinem Verlauf. Es gibt dabei weder eine Weiterleitung an Fallback noch einen weiteren Systemeintrag.
- Eine **neue kritische Meldung** geht wie bisher sofort an alle. Eine selbst bestellte Wiederholung derselben Meldung berücksichtigt dagegen die persönlichen Zeit- und Ortsregeln.
- Voraussetzung für die Tasten: Die HA-Person und die Companion-App auf dem Zielgerät sind mit demselben HA-Benutzerkonto verknüpft. Andere Notify-Ziele funktionieren unverändert. Eigene Push-Aktionen belegen zuerst die verfügbaren Plätze. Die Tasten gelten für die letzten 50 Nachrichten im persönlichen Verlauf. Bereits vorgemerkte Erinnerungen bleiben auch darüber hinaus und über einen HA-Neustart hinweg erhalten.

## Installation

### HACS

1. Oeffne HACS.
2. Oeffne das Drei-Punkte-Menue oben rechts.
3. Waehle **Custom repositories**.
4. Fuege `https://github.com/jesterrace-666/ha-notification-dispatcher` hinzu.
5. Waehle als Kategorie **Integration**.
6. Installiere **Notification Dispatcher**.
7. Starte Home Assistant neu.
8. Oeffne **Einstellungen > Geraete & Dienste > Integration hinzufuegen** und suche nach **Notification Dispatcher**.

### Manuell

1. Kopiere `custom_components/notification_dispatcher` in den `custom_components` Ordner deiner Home-Assistant-Konfiguration.
2. Starte Home Assistant neu.
3. Oeffne **Einstellungen > Geraete & Dienste > Integration hinzufuegen**.
4. Suche nach **Notification Dispatcher**.
5. Oeffne danach die Optionen der Integration und fuege Personen hinzu.

Beim Hinzufuegen einer Person waehlst du direkt die vorhandene `person.*` Entitaet aus Home Assistant aus. Danach waehlst du ein oder mehrere vorhandene Notify-Ziele aus, zum Beispiel `notify.mobile_app_jmi_iphone`. Falls Home Assistant kein Ziel melden kann oder ein Ziel fehlt, bleibt eine manuelle Eingabe moeglich.

Zeitfenster werden kompakt eingetragen:

- Werktage: `08:00-22:00`
- Wochenende: `09:00-22:00`

Ein leeres Werktag- oder Wochenende-Feld bedeutet: an diesen Tagen nicht zustellen. Für **24/7** musst du keine Uhrzeiten eintragen. Eine in älteren Profilen ausdrücklich hinterlegte Ruhezeit wird beim Versand ebenfalls geprüft.

Das Ziel `all` bzw. `alle` ist immer vorhanden und kann nicht geloescht werden. Zusaetzlich gibt es die feste Gruppe `fallback`, die nicht geloescht werden kann und fuer automatische Umleitungen genutzt wird. Weitere Gruppen kannst du in den Optionen anlegen, zum Beispiel `familie`.

## Action nutzen

### Live-Aktivitäten ab 2.0 Pulse

Unter **Dispatcher → Meine Erreichbarkeit → Nachrichtentypen** einmal **Live-Aktivitäten** einschalten. Bestehende Profile bleiben beim Update unverändert. Beim Senden wie bisher einen Empfänger oder eine Gruppe und den Typ **Live** wählen. Derselbe Titel und dieselbe Zielauswahl aktualisieren eine laufende Anzeige, statt weitere Banner zu erzeugen. Der Dispatcher beobachtet keine Sensoren: Die Automation liefert die neuen Werte, der Countdown läuft auf dem Gerät.

```yaml
action: notification_dispatcher.send
data:
  target: person.johannes
  type: live
  title: Waschmaschine
  message: Spült
  live_progress: 65
  live_remaining: "00:12:00"
  notification_icon: mdi:washing-machine
  icon_color: [0, 145, 175]
```

Zum Aktualisieren dieselbe Aktion z. B. mit `message: Schleudert` und `live_progress: 90` aufrufen. Beim tatsächlichen Ende im Aktionseditor **Live-Aktivität → Live-Aktion → Beenden** wählen. Optional mit `message` einen passenden Abschlusstext mitgeben:

```yaml
action: notification_dispatcher.send
data:
  target: person.johannes
  type: live
  title: Waschmaschine
  live_mode: end
  message: Die Wäsche ist fertig.
```

- **Darstellung:** Symbol und Farbe haben eigene Picker und bleiben für den laufenden Vorgang erhalten, bis du sie änderst. Fortschritt und Restzeit sind optional. Weitere Companion-Felder wie `url`, `progress_bar_color` oder `critical_text` lassen sich unter **Darstellung und App-Daten** als `data` mitgeben. Dynamische Inhalte (auch Link und Restzeit) bei jeder Aktualisierung mitgeben, auf der sie erscheinen sollen. Das Betriebssystem bestimmt die Darstellung. Die vier bisherigen Typen behalten ihre Prioritäten, persönlichen Aktionen und Systemmeldungen.
- **Identität:** Bei wechselndem Titel oder gleichnamigen parallelen Vorgängen eine feste `live_id` pro Vorgang setzen. Ohne Kennung dient der Titel als Schlüssel. Auf iOS bleibt die anfangs angezeigte Überschrift unverändert; laufende Werte gehören in `message`. Die Reihenfolge der gewählten Ziele ist egal. Ein Fortschritt von 100 % beendet die Anzeige nicht von selbst.
- **Live an:** Start und Updates prüfen Typ, Zeit, Ruhezeit und Ort, auch für die Fallback-Gruppe. Beenden entfernt die Live-Anzeige ohne zusätzlichen Banner. Wer Live während eines Laufs ausschaltet, dessen bekannte aktive Anzeigen werden auf den zugeordneten Companion-Geräten abgeräumt.
- **Live aus, Info an:** Keine Fortschritts-Pushes. Beim Endsignal erhalten die ursprünglich adressierten und weiterhin ausgewählten Personen einmal eine normale Info, sofern ihre aktuellen Zeit-, Ruhezeit- und Ortsregeln sie erlauben. Keine Weiterleitung an die Fallback-Gruppe und kein zusätzlicher Glockeneintrag. Ohne Abschlusstext wird der gespeicherte Titel mit „Vorgang beendet.“ verwendet. Ist auch Info aus, entfällt die Nachricht.
- **Automationen:** Mit derselben Zielauswahl und Kennung einmal starten/aktualisieren und schließlich `live_mode: end` senden, auch wenn niemand Live aktiviert hat. Im Ergebnis stehen wartende Profile unter `waiting`, nicht unter `sent`. Ein mehrfaches Endsignal löst keine weitere Abschluss-Info aus. Zum lautlosen Abbrechen stattdessen `message: clear_notification` senden. Der Dispatcher verfolgt laufende Vorgänge über HA-Neustarts hinweg; ohne Aktualisierung verfallen sie nach 30 Tagen.
- **Voraussetzungen:** Aktuelle Companion-App, iPhone mit iOS 17.2+ und HA Core 2026.7+ bzw. Android 16+ für native Live Updates. Auf dem iPhone Live-Aktivitäten für Home Assistant erlauben; die App muss HA erreichen können. Auf Geräten mit Dynamic Island erscheint die Aktivität dort zusätzlich. Sende Änderungen bei einem neuen Zustand, nicht sekündlich. Eine Übergabe an die Companion-App ist keine Bestätigung, dass das Betriebssystem die Aktivität angezeigt hat. [Offizielle Anleitung mit Beispielen und Plattformgrenzen](https://companion.home-assistant.io/docs/notifications/live-activities/).

### Systemmeldungen

Im Aktionseditor findest du unter **Ziele** den Eintrag **Systemmeldung (dauerhaft)**.
Für einen Update-Hinweis in der HA-Glocke genügt folgende Aktion.

```yaml
action: notification_dispatcher.send
data:
  target: system
  title: "Update verfügbar"
  message: "Für Home Assistant Core gibt es eine neue Version."
```

Für einen zusätzlichen Push an Johannes wählst du beide Ziele oder setzt in YAML
`target: [system, person.johannes]`. Die Glocke zeigt 🖥️ und das Typ-Symbol vor dem Titel,
der Push zeigt den Empfängerkreis. Bei `warning` und `critical` entsteht der
Systemeintrag automatisch genau einmal. Bei gleichem Titel und Typ aktualisiert
der nächste Aufruf denselben Eintrag. Die zurückgegebene
`persistent[0].notification_id` kannst du mit `persistent_notification.dismiss` aufheben.

### Weitere Beispiele

```yaml
action: notification_dispatcher.send
data:
  title: "Waschmaschine"
  message: "Die Waesche ist fertig."
  type: reminder
  target: alle
```

Nur bestimmte Personen:

```yaml
action: notification_dispatcher.send
data:
  title: "Tuere"
  message: "Die Haustuer steht offen."
  type: warning
  target:
    - person.johannes
```

Eine Gruppe:

```yaml
action: notification_dispatcher.send
data:
  title: "Essen"
  message: "Essen ist fertig."
  type: info
  target: familie
```

Kritisch:

```yaml
action: notification_dispatcher.send
data:
  title: "Alarm"
  message: "Rauchmelder im Flur ausgeloest."
  type: critical
  target: all
```

Zusatzdaten fuer die Mobile-App kannst du weiterreichen:

```yaml
action: notification_dispatcher.send
data:
  title: "Garage"
  message: "Das Garagentor ist noch offen."
  type: warning
  target: person.johannes
  data:
    tag: garage-door
    group: security
```

Fuer einen Testlauf ohne Versand:

```yaml
action: notification_dispatcher.send
response_variable: dispatcher_result
data:
  title: "Test"
  message: "Wuerde so zugestellt werden."
  type: info
  target: all
  dry_run: true
```

## Entwicklung auf GitHub

Empfohlener Start:

```powershell
git init
git add .
git commit -m "Initial notification dispatcher integration"
git branch -M main
git remote add origin https://github.com/jesterrace-666/ha-notification-dispatcher.git
git push -u origin main
```

Die GitHub Action kompiliert die Integration bei Pushes und Pull Requests.
