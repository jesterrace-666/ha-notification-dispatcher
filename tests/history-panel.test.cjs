const assert = require("node:assert/strict");
const path = require("node:path");
const { test } = require("node:test");
const { chromium } = require("playwright-core");
const mdi = require("@mdi/js");

const assets = path.resolve(__dirname, "../custom_components/notification_dispatcher");
async function openPanel(t, width, height) {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH });
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width, height }, locale: "de-DE" });
  const names = ("plus close trash-can-outline pencil-outline earth calendar-week-outline infinity clock-check-outline " +
    "home-outline information-outline alert-outline clock-outline alert-octagon-outline lock-outline check refresh " +
    "history calendar-clock-outline filter-variant chevron-down email-fast-outline menu pulse account-circle-outline tablet cellphone " +
    "account-outline account-multiple-outline account-group-outline arrow-u-right-top alert-circle-outline minus-circle-outline pause-circle-outline email-open-outline alarm").split(" ");
  const paths = Object.fromEntries(names.map(name => {
    const value = mdi["mdi" + name.split("-").map(s => s[0].toUpperCase() + s.slice(1)).join("")];
    assert.ok(value, "Unknown Material Design icon " + name);
    return [name, value];
  }));
  await page.addInitScript(paths => {
    class HaIcon extends HTMLElement {
      static get observedAttributes() { return ["icon"]; }
      connectedCallback() { this.draw(); }
      attributeChangedCallback() { this.draw(); }
      draw() {
        const path = paths[(this.getAttribute("icon") || "").replace("mdi:", "")];
        if (path) (this.shadowRoot || this.attachShadow({mode:"open"})).innerHTML =
          '<svg aria-hidden="true" viewBox="0 0 24 24" width="100%" height="100%" fill="currentColor"><path d="' + path + '"/></svg>';
      }
    }
    customElements.define("ha-icon", HaIcon);
    customElements.define("ha-menu-button", class extends HTMLElement {
      connectedCallback() { this.innerHTML='<ha-icon style="width:22px;height:22px;display:block" icon="mdi:menu"></ha-icon>'; }
    });
  }, paths);
  await page.route("http://dispatcher.test/**", route => {
    const name = new URL(route.request().url()).pathname.split("/").pop();
    if (["history-panel.js", "timeline.js", "availability.js", "week-picker.js", "panel-ui.js"].includes(name)) {
      return route.fulfill({ path: path.join(assets, name), contentType: "text/javascript" });
    }
    if (name === "icon.png") return route.fulfill({path:path.join(assets,"brand",name),contentType:"image/png"});
    return route.fulfill({ contentType: "text/html", body: '<style>html,body{margin:0;height:100%;font:16px system-ui}</style><script type="module" src="/history-panel.js"></script>' });
  });
  await page.goto("http://dispatcher.test/");
  await page.evaluate(() => customElements.whenDefined("notification-dispatcher-history").then(() => true));
  return page;
}

async function darkTheme(page, enabled) {
  await page.evaluate(on => {
    document.querySelector("#night")?.remove();
    if (!on) return;
    const el=document.createElement("style"); el.id="night";
    el.textContent=":root{color-scheme:dark;--primary-background-color:#141819;--card-background-color:#1e2425;--primary-text-color:#edf2f3;--secondary-text-color:#b0bec1;--divider-color:#3b4446;--primary-color:#50c3d0;--warning-color:#ebad54;--success-color:#60b990;--error-color:#f08080}";
    document.head.append(el);
  }, enabled);
}
async function shot(page, name) {
  if (process.env.HISTORY_SCREENSHOTS) await page.screenshot({ path: path.join(process.env.HISTORY_SCREENSHOTS, name + ".png") });
}

test("active HA theme reaches the history, device list and schedule dialog without a reload", async t => {
  const page=await openPanel(t,880,800);
  await darkTheme(page,true);
  await page.evaluate(()=>{
    const p=document.createElement("notification-dispatcher-history");document.body.append(p);
    p.hass={user:{id:"u"},connection:{},language:"de",config:{time_zone:"Europe/Berlin"},callWS:async m=>m.type.endsWith("/history")?[
      {id:"r",timestamp:"2026-12-01T10:00:00Z",type:"warning",title:"Test",message:"Nachricht",routes:[{for:[],scope:"personal",status:"sent"}]}
    ]:{state:"ready",revision:"r",settings:{always_notify:false,only_when_home:false,weekday_window:"08:00-20:00",weekend_window:"",enabled_types:["info"]},
      devices:{revision:"d",options:[{id:"p",name:"Telefon",platform:"ios"}],selected:["p"]}}};
  });
  const color=(selector,property)=>page.locator(selector).first().evaluate((el,p)=>getComputedStyle(el)[p],property);
  const setTokens=async palette=>page.evaluate(p=>{
    for(const [key,value] of Object.entries(p))document.documentElement.style.setProperty("--"+key,value);
  },palette);
  const sky="rgb(41, 96, 142)",rose="rgb(167, 58, 103)",soft="rgb(53, 65, 77)";
  await page.locator(".badge.warning").waitFor();
  await setTokens({"warning-color":rose,"primary-color":sky,"text-primary-color":soft,"success-color":sky});
  assert.equal(await color(".badge.warning","color"),rose);
  assert.equal(await color(".brand","color"),sky);
  assert.equal(await color(".outcome.sent ha-icon","color"),sky);
  await setTokens({"warning-color":sky,"primary-color":rose,"success-color":rose});
  assert.equal(await color(".badge.warning","color"),sky);
  assert.equal(await color(".outcome.sent ha-icon","color"),rose);
  await page.getByRole("tab",{name:"Meine Erreichbarkeit"}).click();
  await page.getByRole("checkbox",{name:"Telefon"}).waitFor();
  assert.equal(await color(".device input","accentColor"),rose);
  assert.equal(await color("button[type=submit]","backgroundColor"),rose);
  assert.equal(await color("button[type=submit]","color"),soft);
  await page.getByRole("button",{name:"Montag: 08:00 – 20:00"}).click();
  await setTokens({"card-background-color":soft,"ha-dialog-scrim-backdrop-filter":"blur(3px)"});
  assert.equal(await color("dialog[open]","backgroundColor"),soft);
  assert.equal(await page.locator("dialog[open]").evaluate(d=>getComputedStyle(d,"::backdrop").backdropFilter),"blur(3px)");
});

for (const [layout, width, height] of [["desktop", 1152, 800], ["mobile", 320, 700]]) {
  test(layout + ": scoped history, filters, refresh and account switch", async (t) => {
    const page = await openPanel(t, width, height);
    await page.clock.setFixedTime(new Date("2026-11-22T23:15:00Z"));
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.evaluate(async () => {
      await customElements.whenDefined("notification-dispatcher-history");
      const panel = document.createElement("notification-dispatcher-history");
      document.body.append(panel);
      const make = (title, status, rest) => ({
        timestamp: "2026-11-22T23:03:41+00:00", type: "info", title,
        message: "Hohe Luftfeuchtigkeit im Büro.",
        routes: [{ status, reason: null, fallback: null, for: [], ...rest }],
      });
      window.items = [
        make("Büro", "blocked", { reason: "person_not_home", fallback: "sent" }),
        make("Wartung", "sent", { for: ["Mara"], read: true, devices: ["JMI iPhone Duo"] }),
        make("Update", "sent", { due: "2026-11-22T19:12:00+00:00" }),
        make("Erinnerung", "sent", { repeat: "blocked", repeat_reason: "dnd_active" }),
      ];
      window.session = (id, fetch) => ({
        user: { id }, connection: {}, language: "de", config: { time_zone: "Europe/Berlin" },
        callWS: (msg) => {
          if (Object.keys(msg).length !== 1 || msg.type !== "notification_dispatcher/history") {
            throw Error("Unexpected WebSocket request");
          }
          return fetch();
        },
      });
      window.panel = panel;
      panel.hass = session("linda", async () => items);
    });
    await page.getByText("An Fallback weitergeleitet", { exact: true }).waitFor();
    await page.getByRole("heading", {name:"Dispatcher",exact:true}).waitFor();
    assert.ok(await page.locator(".brand ha-icon").evaluate(icon => !!icon.shadowRoot.querySelector("path")));
    assert.equal(await page.locator("article").count(), 4);
    assert.equal(await page.locator("article [aria-expanded],article .summary").count(),0);
    await page.getByText("Gelesen", { exact: true }).waitFor();
    await page.getByText("JMI iPhone Duo", {exact:true}).waitFor();
    await page.getByRole("heading",{name:"Heute · 23. November 2026"}).waitFor();
    assert.equal(await page.locator("article time").first().innerText(),"00:03:41");
    await page.getByText("Erneut erinnern um 20:12", { exact: true }).waitFor();
    assert.ok(await page.getByText("FB: @Mara",{exact:true}).isVisible());
    assert.equal(await page.locator("article").nth(1).locator(".outcome").innerText(),"Gelesen");
    const filter = page.getByRole("combobox", { name: "Status" });
    await filter.selectOption("problems");
    assert.equal(await page.locator("article").count(), 2);
    await page.getByText("Erinnerung nicht zugestellt · Nicht stören: Ruhezeit aktiv", { exact: true }).waitFor();
    await page.getByText("keine Anwesenheit erkannt", { exact: false }).waitFor();
    await filter.selectOption("forwarded");
    assert.equal(await page.locator("article").count(), 2);
    await filter.selectOption("all");
    await page.evaluate(()=>{
      items[0].timestamp="2026-11-22T13:00:00Z";
      items[0].routes.push({status:"partial",reason:"notify_failed",for:[],scope:"personal",read:true,devices:["Tablet"]});
    });
    await page.getByRole("button",{name:"Aktualisieren"}).click();
    await page.getByRole("heading",{name:"Gestern · 22. November 2026"}).waitFor();
    const mixed=page.locator("article").filter({has:page.getByRole("heading",{name:"Büro",exact:true})});
    assert.equal(await mixed.locator(".message").count(),1);
    assert.equal(await mixed.locator(".route").count(),2);
    await mixed.locator(".route").first().getByText("Nicht gesendet",{exact:true}).waitFor();
    await mixed.locator(".route").last().getByText("Teilweise gesendet",{exact:true}).waitFor();
    await mixed.locator(".route").last().getByText("Tablet",{exact:true}).waitFor();
    if (process.env.HISTORY_SCREENSHOTS) {
      await page.screenshot({ path: path.join(process.env.HISTORY_SCREENSHOTS, layout + ".png") });
    }
    await page.evaluate(() => {
      items[0].title = "Z".repeat(100);
      items[0].message = "<b>Nur Text</b>";
    });
    await page.getByRole("button", { name: "Aktualisieren" }).click();
    await page.getByText("<b>Nur Text</b>", { exact: true }).waitFor();
    assert.equal(await page.locator("article b").count(), 0);
    assert.deepEqual(await page.evaluate(() => {
      const limit = innerWidth;
      return [...panel.shadowRoot.querySelectorAll("article, h4, p, time, select, .attribute, .attribute span")]
        .filter(n => n.getBoundingClientRect().right > limit + 1 || n.scrollWidth > n.clientWidth + 1)
        .map(n=>[n.tagName,n.className,n.scrollWidth,n.clientWidth,n.getBoundingClientRect().right,limit]);
    }),[]);
    assert.ok(await page.evaluate(() => {
      panel.hass = session("johannes", () => new Promise(resolve => { window.late = resolve; }));
      return !panel.shadowRoot.textContent.includes("<b>Nur Text</b>");
    }));
    await page.evaluate(() => {
      panel.hass = session("mara", async () => []);
      late(items);
    });
    await page.getByText("Noch keine Nachrichten für dich.", { exact: true }).waitFor();
    assert.equal(await page.locator("article").count(), 0);
    await page.evaluate(() => { panel.hass = session("mara", () => Promise.reject(Error("offline"))); });
    await page.getByText("Verlauf konnte nicht geladen werden.", { exact: true }).waitFor();
    assert.deepEqual(errors, []);
  });

  test(layout + ": scrollable timeline, keyboard and confirmed message actions", async t => {
    const page = await openPanel(t, width, height);
    await darkTheme(page,true);
    await page.evaluate(sidebar => {
      const shell=document.createElement("div"); document.body.append(shell);
      shell.style.cssText="height:100%;margin-left:"+sidebar+"px";
      const p=document.createElement("notification-dispatcher-history");shell.append(p);
      const action={id:"opaque-key",title:"Garagentor schließen"};
      window.issued=[];
      const rows=Array.from({length:36},(_,i)=>({id:"row-"+i,timestamp:new Date(Date.UTC(2026,10,30,10-i)).toISOString(),
        type:"warning",title:"Garage "+i,message:"Tor noch offen",routes:[{for:[],status:"sent",actions:i===0?[action]:[]}]}));
      Object.assign(rows[0],{title:"Garagentor noch offen",message:"Das Tor ist seit 15 Minuten geöffnet."});
      const examples=[
        ["reminder","Daily Briefing","Bewölkt, 3 °C. Dein erster Termin beginnt um 09:00 Uhr.","personal"],
        ["info","Schlafzimmer lüften","CO₂ seit 10 Minuten erhöht. Aktuell 1022 ppm.","all"],
        ["info","Home Assistant wieder online","Der Neustart ist abgeschlossen.","multiple"],
        ["live","Geschirrspüler","Das Programm läuft. Noch 35 Minuten.","group"],
        ["info","Updates abgeschlossen","Zwei Updates installiert. Keine Probleme.","all"]
      ];
      rows.forEach((row,i)=>{
        if(i){const [type,title,message,scope]=examples[(i-1)%examples.length];
          Object.assign(row,{type,title,message});row.routes[0].scope=scope;
        }else row.routes[0].scope="personal";
      });
      rows[0].routes[0].devices=["JMI iPhone Duo"];
      rows[1].routes[0].devices=["JMI iPhone Duo","JMI iPad mini"];
      rows[2].routes[0].status="blocked";rows[2].routes[0].reason="person_not_home";rows[2].routes[0].fallback="empty";
      rows[4].routes[0].progress=74;rows[4].routes[0].remaining=2100;
      p.hass={user:{id:"u",name:"Johannes"},connection:{},language:"de",config:{time_zone:"Europe/Berlin"},callWS:async m=>{
        if(m.type==="notification_dispatcher/history")return structuredClone(rows);
        window.issued.push(m);rows[0].routes[0].actions=[];rows[0].routes[0].action_requested=action.title;
      }};
    },layout==="desktop"?200:0);
    const pins=page.locator(".moment");
    await pins.first().waitFor();
    for (const [label,icon] of [["Persönlich","account-outline"],["Mehrere","account-multiple-outline"],["Gruppe","account-group-outline"],["Alle","earth"]])
      assert.equal(await page.locator('.audience[title="'+label+'"] ha-icon').first().getAttribute("icon"),"mdi:"+icon);
    assert.equal(await page.locator('.moment[title="Live"] .badge ha-icon').first().getAttribute("icon"),"mdi:pulse");
    const geometry=await page.locator(".ledger").evaluate(l=>{
      const host=l.getRootNode().host, bounds=n=>n.getBoundingClientRect(), rect=bounds(l);
      const article=l.querySelector("article"),badge=bounds(article.querySelector(".badge")), time=bounds(article.querySelector("time"));
      const axis=bounds(article).x+parseFloat(getComputedStyle(article,"::before").left)+1;
      const head=bounds(l.querySelector("h3")),text=bounds(article.querySelector("h4")),outer=bounds(host.parentNode);
      const icon=article.querySelector(".badge ha-icon");
      return {edge:Math.abs(rect.left-outer.left)+Math.abs(rect.right-outer.right),dayEdge:Math.abs(head.left-rect.left),
        align:Math.abs((badge.left+badge.right)/2-axis),timeGap:Math.max(badge.left-time.right,time.left-badge.right),
        gap:text.left-badge.right,hasIcon:!!icon?.shadowRoot?.querySelector("path"),overflow:l.scrollWidth-l.clientWidth,
        bodyMatches:getComputedStyle(l).backgroundColor===getComputedStyle(host).backgroundColor,
        outerScroll:host.scrollHeight-host.clientHeight, fills:Math.abs(bounds(host.shadowRoot.querySelector(".private")).top-rect.bottom)};
    });
    assert.ok(geometry.edge<2 && geometry.dayEdge<2 && geometry.align<2 && geometry.gap>=6 && geometry.timeGap>=6, JSON.stringify(geometry));
    assert.ok(geometry.hasIcon && geometry.bodyMatches && geometry.overflow<=1 && geometry.outerScroll<=1 && geometry.fills<2, JSON.stringify(geometry));
    if(process.env.ACTIVITY_SCREENSHOTS) await page.screenshot({path:path.join(process.env.ACTIVITY_SCREENSHOTS,"aktivitaet-"+layout+".png"),clip:await page.locator("notification-dispatcher-history").boundingBox()});
    const filter=page.getByRole("combobox",{name:"Status"});
    await filter.selectOption("live");
    assert.ok((await page.locator("article").count())>1);
    assert.equal(await page.locator("progress").count(),1);
    assert.equal(await page.getByRole("progressbar",{name:"Fortschritt"}).getAttribute("value"),"74");
    await page.getByText("Ende ca. 07:35",{exact:true}).waitFor();
    await filter.selectOption("all");
    await pins.first().focus();
    await pins.first().press("End");
    assert.equal(await pins.last().getAttribute("aria-current"),"true");
    const pos=await page.locator(".ledger").evaluate(l=>l.scrollTop);
    assert.ok(pos>0);
    await pins.last().press("ArrowUp");
    assert.equal(await pins.nth(34).getAttribute("aria-current"),"true");
    await pins.nth(34).press("Home");
    const action=page.getByRole("button",{name:"Garagentor schließen",exact:true});
    await action.click();
    await page.getByRole("button",{name:"Abbrechen",exact:true}).click();
    assert.deepEqual(await page.evaluate(()=>issued),[]);
    await action.click();
    await page.getByRole("button",{name:"Ausführen",exact:true}).click();
    await page.getByText("Aktion angefordert: Garagentor schließen",{exact:true}).waitFor();
    assert.deepEqual(await page.evaluate(()=>issued),[{type:"notification_dispatcher/history/action",key:"opaque-key"}]);
    assert.equal(await action.count(),0);
  });

  test(layout + ": choose own push devices, discard, save and switch accounts", async t => {
    const page = await openPanel(t, width, height);
    await page.evaluate(() => {
      window.panel = document.createElement("notification-dispatcher-history"); document.body.append(panel);
      const current = {state:"ready", revision:"r1", quiet_window:"", quiet_in_24h:false,
        settings:{always_notify:true, only_when_home:false, weekday_window:"", weekend_window:"", enabled_types:["info"]},
        devices:{revision:"d1", options:[{id:"phone",name:"JMI iPhone Duo",platform:"iOS"},{id:"pad",name:"iPad",platform:"iPadOS"}],selected:["phone"]}};
      window.updates = [];
      window.session = id => ({user:{id,name:id==="u"?"Johannes":"Linda"},connection:{},language:"de",config:{time_zone:"Europe/Berlin"},callWS:async m=>{
        if(m.type.endsWith("/history"))return [];
        if(id!=="u")return {state:"unlinked"};
        if(m.type.endsWith("/update")){
          updates.push(structuredClone(m));
          if(m.devices){current.devices.selected=m.devices.selected;current.devices.revision="d2";}
          current.settings=m.settings;current.revision="r2";
        }
        return structuredClone(current);
      }});
      panel.hass=session("u");
    });
    const tab=page.getByRole("tab",{name:"Meine Erreichbarkeit"});
    await tab.click();
    const phone=page.getByRole("checkbox",{name:"JMI iPhone Duo"}), pad=page.getByRole("checkbox",{name:"iPad"});
    const save=page.getByRole("button",{name:"Speichern",exact:true});
    assert.ok(await phone.isChecked()); assert.ok(!(await pad.isChecked()));
    await phone.click();
    await page.getByText("Wähle zuerst ein anderes Gerät aus.",{exact:false}).waitFor();
    assert.ok(await phone.isChecked()); assert.ok(await save.isDisabled());
    await pad.check(); await phone.uncheck();
    await page.getByRole("button",{name:"Verwerfen",exact:true}).click();
    assert.ok(await phone.isChecked()); assert.ok(!(await pad.isChecked()));
    await pad.check(); await phone.uncheck();
    await page.getByRole("tab",{name:"Verlauf",exact:true}).click(); await tab.click();
    assert.ok(await pad.isChecked()); assert.ok(!(await phone.isChecked()));
    await save.click(); await page.getByText("Erreichbarkeit gespeichert.").waitFor();
    assert.deepEqual(await page.evaluate(()=>updates[0].devices),{revision:"d1", selected:["pad"]});
    await page.getByLabel("Nur wenn zuhause").check(); await save.click();
    await page.waitForFunction(()=>updates.length===2);
    assert.ok(await page.evaluate(()=>!("devices" in updates[1]) && !("notify_targets" in updates[1].settings)));
    await page.evaluate(()=>{panel.hass=session("linda");});
    await tab.click();
    assert.equal(await phone.count(),0); assert.equal(await pad.count(),0);
  });

  test(layout + ": personal availability, saving, conflicts and account isolation", async t => {
    const page = await openPanel(t, width, height);
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.evaluate(() => {
      window.panel = document.createElement("notification-dispatcher-history");
      document.body.append(panel);
      window.current = { state: "ready", revision: "r1", quiet_window: "22:00-07:00", quiet_in_24h: true,
        settings: { always_notify: false, only_when_home: false, weekday_window: "08:00-22:00", weekend_window: "", enabled_types: ["info", "warning"] } };
      window.updates = [];
      window.session = (id, language = "de") => ({ user: { id }, connection: {}, language, config: { time_zone: "Europe/Berlin" },
        callWS: async msg => {
          if (msg.type.endsWith("/history")) return [];
          if (msg.type.endsWith("/preferences")) return id === "linda" ? structuredClone(current) : { state: "unlinked" };
          updates.push(msg);
          if (window.fail === "delay") return new Promise(resolve => { window.finish = resolve; });
          if (window.fail) throw { code: window.fail };
          current = { ...current, revision: "r" + (updates.length + 1), settings: msg.settings,
            quiet_window: msg.clear_quiet_hours ? "" : current.quiet_window };
          return structuredClone(current);
        } });
      panel.hass = session("linda");
    });
    const tab = page.getByRole("tab", { name: "Meine Erreichbarkeit" });
    await tab.click();
    const save = page.getByRole("button", { name: "Speichern", exact: true });
    await page.getByRole("radiogroup", { name: "Zustellzeiten" }).waitFor();
    assert.equal(await save.isDisabled(), true);
    const monday = page.getByRole("button", {name:"Montag: 08:00 – 22:00",exact:true});
    await monday.waitFor();
    await page.getByRole("button",{name:"Samstag: Kein Zeitfenster"}).waitFor();
    await darkTheme(page, true);
    await shot(page, "benachrichtigen-" + layout);
    await page.getByRole("radio",{name:"Rund um die Uhr"}).check();
    assert.equal(await monday.isVisible(), false);
    await page.getByLabel("Nur wenn zuhause").check();
    await page.getByRole("tab", { name: "Verlauf", exact: true }).click();
    await tab.click();
    assert.ok(await page.getByLabel("Nur wenn zuhause").isChecked());
    await save.click();
    await page.getByText("Erreichbarkeit gespeichert.").waitFor();
    let request = await page.evaluate(() => updates.at(-1));
    assert.deepEqual(Object.keys(request).sort(), ["revision", "settings", "type"]);
    assert.equal(request.settings.always_notify, true);
    assert.equal(request.settings.weekday_window, "08:00-22:00");
    await page.getByRole("radio",{name:"Wochenplan",exact:true}).check();
    await monday.click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button",{name:"Donnerstag",exact:true}).click();
    await dialog.getByRole("combobox",{name:"Von · Stunde"}).selectOption("21");
    await dialog.getByLabel("Uhrzeit wählen: Bis").fill("06:25");
    assert.equal(await dialog.getByRole("combobox",{name:"Bis · Stunde"}).inputValue(), "06");
    await dialog.getByLabel("Bis · Minute").selectOption("37");
    await dialog.getByText("Endet am Folgetag.").waitFor();
    await dialog.getByText("Ersetzt die bisherigen Zeiten für Donnerstag.").waitFor();
    await shot(page, "tagespicker-" + layout);
    assert.ok(await dialog.evaluate(n=>n.getBoundingClientRect().left>=0 && n.getBoundingClientRect().right<=innerWidth+1 && n.scrollWidth<=n.clientWidth+1));
    await dialog.getByRole("button",{name:"Übernehmen"}).click();
    await page.getByRole("button",{name:"Zeitfenster hinzufügen",exact:true}).click();
    assert.ok(await dialog.getByRole("button",{name:"Übernehmen"}).isDisabled());
    await dialog.getByLabel("Tagesauswahl").selectOption("every");
    await dialog.getByRole("button",{name:"Abbrechen"}).click();
    await page.getByRole("button",{name:"Samstag: Kein Zeitfenster"}).waitFor();
    await page.getByRole("button",{name:"Zeitfenster hinzufügen",exact:true}).click();
    await dialog.getByLabel("Tagesauswahl").selectOption("weekend");
    await dialog.getByLabel("Ganztägig").check();
    await dialog.getByRole("button",{name:"Übernehmen"}).click();
    await page.getByRole("button",{name:"Samstag: Ganztägig"}).waitFor();
    await darkTheme(page, false);
    await shot(page, "wochenplan-licht-" + layout);
    await page.getByRole("button",{name:"Zeitfenster bearbeiten: Sa – So"}).click();
    await dialog.getByRole("button",{name:"Zeitfenster entfernen"}).click();
    await page.getByRole("button",{name:"Samstag: Kein Zeitfenster"}).waitFor();
    assert.equal(await page.evaluate(() => updates.length), 1);
    await page.getByLabel("Warnung", { exact: true }).uncheck();
    await page.getByLabel("Erinnerung", { exact: true }).check();
    const live = page.getByRole("switch", { name: "Live-Aktivitäten", exact: true });
    assert.equal(await live.isChecked(), false);
    await live.check();
    await page.getByLabel("Diese Ruhezeit aufheben").check();
    if (process.env.HISTORY_SCREENSHOTS) {
      await page.screenshot({ path: path.join(process.env.HISTORY_SCREENSHOTS, "availability-" + layout + ".png") });
    }
    assert.ok(await page.evaluate(() => {
      const form = panel.shadowRoot.querySelector("#availability").shadowRoot;
      return [...form.querySelectorAll("label,input,button,fieldset")].filter(n => n.offsetWidth)
        .every(n => n.getBoundingClientRect().right <= innerWidth + 1);
    }));
    await page.evaluate(() => { window.fail = "offline"; });
    await save.click();
    await page.getByText("Speichern fehlgeschlagen.", { exact: false }).waitFor();
    await page.evaluate(() => { window.fail = null; });
    await save.click();
    await page.getByText("Erreichbarkeit gespeichert.").waitFor();
    request = await page.evaluate(() => updates.at(-1));
    assert.equal(request.clear_quiet_hours, true);
    assert.deepEqual(request.settings.day_windows,{mon:"21:00-06:37",tue:"08:00-22:00",wed:"08:00-22:00",thu:"21:00-06:37",fri:"08:00-22:00"});
    assert.equal(request.settings.weekend_window, "");
    assert.deepEqual(request.settings.enabled_types, ["info", "live", "reminder"]);
    await page.getByLabel("Nur wenn zuhause").uncheck();
    await page.evaluate(() => { window.fail = "preferences_changed"; });
    await save.click();
    await page.getByText("Deine Einstellungen wurden inzwischen geändert.", { exact: false }).waitFor();
    assert.equal(await save.isDisabled(), true);
    await page.getByRole("button", { name: "Neu laden" }).click();
    assert.ok(await page.getByLabel("Nur wenn zuhause").isChecked());
    await page.evaluate(() => { window.fail = "delay"; });
    await page.getByLabel("Info", { exact: true }).uncheck();
    await save.click();
    await page.waitForFunction(() => typeof window.finish === "function");
    await page.evaluate(() => { panel.hass = session("mara", "en"); finish(current); });
    await page.getByRole("tab", { name: "My availability" }).click();
    await page.getByText("Your HA account is not linked", { exact: false }).waitFor();
    assert.equal(await page.getByRole("button", { name: "Save", exact: true }).count(), 0);
    await page.getByRole("tab", { name: "My availability" }).press("Home");
    assert.equal(await page.getByRole("tab", { name: "History", exact: true }).getAttribute("aria-selected"), "true");
    assert.deepEqual(errors, []);
  });
}
