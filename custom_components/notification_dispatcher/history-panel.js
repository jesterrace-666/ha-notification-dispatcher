import "./availability.js";
import { controls, glyph } from "./panel-ui.js";
import { Timeline, timelineStyle } from "./timeline.js";

const words = {
  de: {
    title: "Dispatcher", refresh: "Aktualisieren", filter: "Status", personal:"Mein Verlauf", only:"Nur dein Verlauf",
    scopes:{personal:"Persönlich",multiple:"Mehrere",group:"Gruppe",all:"Alle"},
    handedTo:"Gesendet an", today:"Heute", sentHint:"Home Assistant hat den Versandauftrag ausgeführt. Das ist keine Lesebestätigung.",
    confirm:"Aktion ausführen:", cancel:"Abbrechen", execute:"Ausführen", requested:"Aktion angefordert", unavailable:"Die Aktion konnte nicht angefordert werden.",
    one: "Nachricht", many: "Nachrichten", day_disabled: "Dieser Tag ist im Wochenplan frei",
    outside_day_window: "Außerhalb des persönlichen Zeitfensters",
    history: "Verlauf", availability: "Meine Erreichbarkeit",
    all: "Alle Vorgänge", problems: "Versandprobleme", forwarded: "Fallback", yesterday:"Gestern",
    progress:"Fortschritt", complete:"abgeschlossen", expectedEnd:"Ende ca.",
    loading: "Verlauf wird geladen …", empty: "Noch keine Nachrichten für dich.",
    noMatch: "Keine passenden Nachrichten.", error: "Verlauf konnte nicht geladen werden.",
    info: "Info", warning: "Warnung", critical: "Kritisch", reminder: "Erinnerung", live: "Live",
    live_unsupported: "Dieses Ziel unterstützt keine Live-Aktivitäten",
    sent: "Gesendet", partial: "Teilweise gesendet", blocked: "Nicht gesendet",
    failed: "Versand fehlgeschlagen", not_attempted: "Nicht versucht",
    person_not_home: "Nur zuhause: keine Anwesenheit erkannt",
    weekday_disabled: "Werktags ist keine Zustellung aktiviert",
    weekend_disabled: "Am Wochenende ist keine Zustellung aktiviert",
    outside_weekday_window: "Außerhalb des Werktag-Zeitfensters",
    outside_weekend_window: "Außerhalb des Wochenend-Zeitfensters",
    dnd_active: "Nicht stören: Ruhezeit aktiv", type_not_enabled: "Nachrichtentyp deaktiviert",
    no_notify_targets: "Kein Benachrichtigungsziel hinterlegt",
    invalid_notify_target: "Ungültiges Benachrichtigungsziel", notify_failed: "Fehler beim Notify-Aufruf",
    fb_sent: "An Fallback weitergeleitet", fb_partial: "Teilweise an Fallback weitergeleitet",
    fb_already_sent: "Vertretung bereits direkt benachrichtigt", fb_empty: "Keine Vertretung verfügbar",
    fb_failed: "Fallback-Versand fehlgeschlagen", fb_not_attempted: "Fallback nicht ausgeführt",
    fb_none: "Kein Fallback", untitled: "Ohne Titel",
    fb_blocked: "Kein Fallback-Empfänger war erreichbar", read: "Gelesen",
    due: "Erneut erinnern um", repeat_sent: "Erinnerung gesendet",
    repeat_blocked: "Erinnerung nicht zugestellt", repeat_failed: "Erinnerungsversand fehlgeschlagen",
    repeat_interrupted: "Erinnerungsversand unterbrochen", recipient_changed: "Empfänger oder Gerät nicht mehr zugeordnet",
    invalid_profile: "Empfängerregeln ungültig",
  },
  en: {
    title: "Dispatcher", refresh: "Refresh", filter: "Status", personal:"My history", only:"Your history only",
    scopes:{personal:"Personal",multiple:"Multiple recipients",group:"Group",all:"Everyone"},
    handedTo:"Sent to", today:"Today", sentHint:"Home Assistant completed the send request. This is not a read receipt.",
    confirm:"Run action:", cancel:"Cancel", execute:"Run", requested:"Action requested", unavailable:"The action could not be requested.",
    one: "notification", many: "notifications", day_disabled: "Delivery is off for this day",
    outside_day_window: "Outside your delivery window",
    history: "History", availability: "My availability",
    all: "All activity", problems: "Delivery issues", forwarded: "Fallback", yesterday:"Yesterday",
    progress:"Progress", complete:"complete", expectedEnd:"Est. end",
    loading: "Loading history …", empty: "No notifications for you yet.",
    noMatch: "No matching notifications.", error: "Could not load notification history.",
    info: "Info", warning: "Warning", critical: "Critical", reminder: "Reminder", live: "Live",
    live_unsupported: "This target does not support live activities",
    sent: "Sent", partial: "Partially sent", blocked: "Not sent",
    failed: "Delivery failed", not_attempted: "Not attempted",
    person_not_home: "Home-only rule: home condition not met",
    weekday_disabled: "Weekday delivery is disabled", weekend_disabled: "Weekend delivery is disabled",
    outside_weekday_window: "Outside weekday hours", outside_weekend_window: "Outside weekend hours",
    dnd_active: "Do not disturb is active", type_not_enabled: "Notification type disabled",
    no_notify_targets: "No notification target configured", invalid_notify_target: "Invalid notification target",
    notify_failed: "Notify action failed", fb_sent: "Forwarded to fallback",
    fb_partial: "Partially forwarded to fallback", fb_already_sent: "Fallback already notified directly",
    fb_empty: "No other fallback recipient", fb_failed: "Fallback delivery failed",
    fb_not_attempted: "Fallback not attempted", fb_none: "No fallback", untitled: "Untitled",
    fb_blocked: "No fallback recipient was available", read: "Read",
    due: "Remind again at", repeat_sent: "Reminder sent", repeat_blocked: "Reminder not delivered",
    repeat_failed: "Reminder delivery failed", repeat_interrupted: "Reminder delivery interrupted",
    recipient_changed: "Recipient or device is no longer linked", invalid_profile: "Invalid recipient rules",
  },
};



class NotificationDispatcherHistory extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>
        :host{display:block;height:100%;overflow:auto;box-sizing:border-box;--nd-bg:var(--primary-background-color);--nd-surface:var(--card-background-color, var(--ha-card-background, var(--nd-bg)));--nd-text:var(--primary-text-color);--nd-muted:var(--secondary-text-color, var(--nd-text));--nd-line:var(--divider-color);--nd-border:var(--ha-card-border-color, var(--nd-line));--nd-accent:var(--primary-color);--nd-action:var(--primary-color);--nd-on-action:var(--text-primary-color, var(--ha-color-on-primary-loud));--nd-ink:var(--primary-color);--nd-tint:var(--ha-color-fill-primary-quiet-resting, var(--secondary-background-color, var(--nd-surface)));--nd-mark:var(--nd-accent);--nd-hover:var(--ha-color-fill-neutral-quiet-hover, var(--secondary-background-color, var(--nd-surface)));--nd-off:var(--secondary-background-color, var(--ha-color-fill-neutral-normal-resting, var(--nd-surface)));--nd-error:var(--error-color, var(--nd-text));--nd-warning:var(--warning-color, var(--nd-text));--nd-success:var(--success-color, var(--nd-text));color:var(--nd-text);background:var(--nd-bg);font:400 15px/1.45 var(--ha-font-family-body,var(--primary-font-family,Roboto,system-ui,sans-serif));letter-spacing:0}
        ${controls}
        header{position:sticky;top:0;z-index:2;background:var(--nd-surface);border-bottom:1px solid var(--nd-line)}.toolbar{display:flex;align-items:center;min-height:58px;padding:5px 18px;gap:10px}
        .brand{display:grid;place-items:center;width:31px;height:31px;color:var(--nd-accent)}.brand ha-icon{--mdc-icon-size:26px}h1{font-size:20px;font-weight:600;line-height:1.2;margin:0;flex:1;overflow-wrap:anywhere}
        .band{background:var(--nd-surface);border-bottom:1px solid var(--nd-line)}.inner,main{width:100%;margin-inline:auto;padding-inline:26px}
        .tabs{display:flex;gap:16px}.tabs button{display:flex;align-items:center;justify-content:center;gap:7px;min-height:47px;padding:4px 5px;border-bottom:3px solid transparent;font-size:14px;font-weight:600;color:var(--nd-muted)}
        .tabs button ha-icon{--mdc-icon-size:18px}.tabs button[aria-selected=true]{color:var(--nd-ink);border-color:var(--nd-ink)}
        main{padding-top:26px;padding-bottom:40px}.feed-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:18px}
        .feed-title{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}h2{font-size:21px;font-weight:600;line-height:1.3;margin:0}
        .count,.type,time,.detail{font-size:13px;color:var(--nd-muted)}.filter{position:relative;display:inline-flex;align-items:center;min-height:38px;color:var(--nd-muted)}
        .filter select{appearance:none;max-width:100%;min-height:38px;padding:5px 30px 5px 34px;color:var(--nd-text);background:var(--nd-surface);border:1px solid var(--nd-border);border-radius:6px;font-size:14px}
        .filter ha-icon{pointer-events:none;position:absolute;left:9px;--mdc-icon-size:17px}.filter ha-icon:last-child{left:auto;right:7px}
        .identity{display:flex;align-items:center;color:var(--nd-muted);gap:7px;min-width:0;font-size:13px}.identity span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:14ch}
        .inner,main{max-width:920px}.tabs{gap:22px}
        .empty{color:var(--nd-muted);padding:20px 10px}.private{color:var(--nd-muted);display:flex;align-items:center;gap:6px;margin:12px 0;font-size:12px}.private ha-icon{--mdc-icon-size:15px}
        #action-note{color:var(--nd-ink);font-size:14px}#action-note:empty{display:none}
        @media(max-width:600px){.inner,main{padding-inline:14px}.toolbar{padding-inline:6px}.identity{display:none}main{padding-top:16px}.tabs{gap:12px}}
        :host{container-type:inline-size}
        :host([data-view="history"]){display:grid;grid-template-rows:auto auto minmax(0,1fr);overflow:hidden}
        :host([data-view="history"]) .tabs{max-width:none;padding-inline:20px}
        :host([data-view="history"]) main{max-width:none;min-height:0;padding:0}
        #history{height:100%;min-height:0;display:grid;grid-template-rows:auto minmax(0,1fr) auto auto}
        .feed-head{margin:0;padding:8px 20px;min-height:52px;border-bottom:1px solid var(--nd-line)}
        .feed-title h2{font-size:20px}.private{margin:0;padding:5px 20px;border-top:1px solid var(--nd-line);flex-wrap:wrap}.private .count{margin-inline-start:auto;white-space:nowrap}
        #action-note{margin:0;padding:4px 20px}
        @container(max-width:680px){:host([data-view="history"]) .tabs,.feed-head,.private{padding-inline:12px}.feed-title{gap:2px 8px}.feed-head{gap:6px}.feed-title h2{font-size:15px}}
        ${timelineStyle}
      </style>
      <header><div class="toolbar"><ha-menu-button></ha-menu-button><span class="brand">${glyph("email-fast-outline")}</span><h1></h1>
        <div class="identity">${glyph("account-circle-outline")}<span></span></div><button class="icon-btn" id="refresh" type="button">${glyph("refresh")}</button></div></header>
      <div class="band"><div class="inner tabs" role="tablist"><button type="button" id="tab-history" role="tab" aria-controls="history">${glyph("history")}<span></span></button>
        <button type="button" id="tab-availability" role="tab" aria-controls="availability">${glyph("calendar-clock-outline")}<span></span></button></div></div>
      <main>
        <div id="history" role="tabpanel" aria-labelledby="tab-history"><div class="feed-head"><div class="feed-title"><h2></h2></div>
          <label class="filter">${glyph("filter-variant")}<select></select>${glyph("chevron-down")}</label></div><div class="ledger" role="region"></div><p class="private">${glyph("lock-outline")}<span></span><output class="count"></output></p><p id="action-note" role="status"></p></div>
        <notification-dispatcher-availability id="availability" role="tabpanel" aria-labelledby="tab-availability" hidden></notification-dispatcher-availability>
      </main>`;
    this.$ = (selector) => this.shadowRoot.querySelector(selector);
    this.view = "history";
    this.timeline = new Timeline(this.$(".ledger"), key => this.runAction(key));
    this.$("#refresh").onclick = () => this.load();
    for (const tab of ["history", "availability"]) {
      this.$("#tab-" + tab).onclick = () => this.selectView(tab);
      this.$("#tab-" + tab).onkeydown = e => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
        e.preventDefault();
        const next = e.key === "Home" ? "history" : e.key === "End" ? "availability" : tab === "history" ? "availability" : "history";
        this.selectView(next);
        this.$("#tab-" + next).focus();
      };
    }
    this.$("select").onchange = () => {this.timeline.reset();this.render();};
    this.onVisible = () => { if (!document.hidden) this.load(); };
    this.epoch = 0;
    this.rows = [];
    this.phase = "loading";
  }

  connectedCallback() {
    document.addEventListener("visibilitychange", this.onVisible);
    this.timer = window.setInterval(this.onVisible, 30000);
    this.render();
    this.load();
  }
  disconnectedCallback() {
    document.removeEventListener("visibilitychange", this.onVisible);
    clearInterval(this.timer);
    this.reset();
  }
  reset() {
    ++this.epoch;
    this.timeline.reset();
    this.$("#action-note").textContent="";
    this.$("select").value="all";
    this.rows = [];
    this.phase = "loading";
    this.busy = false;
    this.render();
  }
  selectView(view) {
    this.view = view;
    this.render();
    if (view === "history") this.load();
  }
  set narrow(value) { this.$("ha-menu-button").narrow = value; }
  set hass(value) {
    const old = this._hass;
    const changed = old?.user?.id !== value?.user?.id || old?.connection !== value?.connection;
    this._hass = value;
    this.$("ha-menu-button").hass = value;
    if (changed) {
      this.view = "history";
      this.$("#availability").active = false;
    }
    this.$("#availability").hass = value;
    if (changed) {
      this.reset();
      this.load();
    } else if (old?.language !== value?.language || old?.config?.time_zone !== value?.config?.time_zone) {
      this.render();
    }
  }
  async load() {
    if (this.view !== "history" || !this.isConnected || !this._hass?.user?.id || this.busy) return;
    const epoch = this.epoch;
    this.busy = true;
    try {
      const rows = await this._hass.callWS({ type: "notification_dispatcher/history" });
      if (this.epoch !== epoch) return;
      this.rows = rows;
      this.phase = "ready";
    } catch {
      if (this.epoch !== epoch) return;
      this.rows = [];
      this.phase = "error";
    } finally {
      if (this.epoch === epoch) {
        this.busy = false;
        this.render();
      }
    }
  }
  async runAction(key) {
    const epoch=this.epoch, w=this._hass.language?.startsWith("de")?words.de:words.en;
    try {
      await this._hass.callWS({type:"notification_dispatcher/history/action",key});
      if(epoch===this.epoch)this.$("#action-note").textContent=w.requested;
    } catch {
      if(epoch===this.epoch)this.$("#action-note").textContent=w.unavailable;
    } finally {
      if(epoch===this.epoch){this.timeline.signature=null;await this.load();}
    }
  }
  render() {
    this.dataset.view = this.view;
    const locale = this._hass?.language || "de";
    const w = locale.startsWith("de") ? words.de : words.en;
    const zone = this._hass?.config?.time_zone;
    this.$("h1").textContent = w.title;
    this.$(".identity span").textContent=this._hass?.user?.name||"";
    this.$(".identity").hidden=!this._hass?.user?.name;
    this.$(".private span").textContent=w.only;
    this.$(".ledger").setAttribute("aria-label",w.personal);
    const refresh = this.$("#refresh");
    refresh.title = w.refresh;
    refresh.setAttribute("aria-label", w.refresh);
    refresh.hidden = this.view !== "history";
    this.$(".tabs").setAttribute("aria-label", w.title);
    for (const name of ["history", "availability"]) {
      const tab = this.$("#tab-" + name);
      tab.querySelector("span").textContent = w[name];
      tab.tabIndex = this.view === name ? 0 : -1;
      tab.setAttribute("aria-selected", String(this.view === name));
    }
    this.$("#history").hidden = this.view !== "history";
    this.$("#availability").active = this.view === "availability";
    this.$(".feed-title h2").textContent = w.personal;
    const select = this.$("select");
    select.setAttribute("aria-label", w.filter);
    const filter = select.value || "all";
    if (this.filterLanguage !== locale) {
      select.replaceChildren(...["all", "sent", "problems", "forwarded","live"].map(key => new Option(w[key], key)));
      select.value = filter;
      this.filterLanguage = locale;
    }
    this.timeline.render(this.rows,this.phase,filter,locale,zone,w,this._hass?.user?.name);
    const count=this.$(".ledger").querySelectorAll("article").length;
    this.$(".count").textContent=this.phase==="ready"?count+" "+w[count===1?"one":"many"]:"";
  }
}
if (!customElements.get("notification-dispatcher-history")) {
  customElements.define("notification-dispatcher-history", NotificationDispatcherHistory);
}
