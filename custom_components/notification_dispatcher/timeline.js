// The time rail navigates the feed; messages and actions are always visible.
import { glyph } from "./panel-ui.js";

const icons = {info:"information-outline", warning:"alert-outline", critical:"alert-octagon-outline", reminder:"clock-outline", live:"pulse"};
const audiences = {personal:"account-outline",multiple:"account-multiple-outline",group:"account-group-outline",all:"earth"};
const outcomes = {sent:"check",partial:"alert-circle-outline",blocked:"minus-circle-outline",failed:"alert-octagon-outline",not_attempted:"pause-circle-outline"};
const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
};
const button = (cls, text) => {
  const n = el("button", cls, text);
  n.type = "button";
  return n;
};
function attribute(icon, label, caption="", cls="") {
  const n=el("span","attribute "+cls);
  n.innerHTML=glyph(icon); n.title=label;
  if(caption)n.append(el("span",null,caption));
  else {n.setAttribute("role","img");n.setAttribute("aria-label",label);}
  return n;
}

function outcome(route,kind,w){
  const state=route.status==="sent"?(route.read?"read":kind==="live"?"live":"sent"):route.status;
  const icon=state==="live"?icons.live:state==="read"?"email-open-outline":outcomes[state];
  return attribute(icon||icons.info,state==="sent"?w.sentHint:w[state],w[state]||state,"outcome "+state);
}

function progressLine(route,date,clock,w) {
  const percent=Number.isInteger(route.progress)&&route.progress>=0&&route.progress<=100;
  const end=Number.isInteger(route.remaining)&&route.remaining>=0?new Date(date.getTime()+route.remaining*1000):null;
  if(!percent && !Number.isFinite(end?.getTime()))return null;
  const wrap=el("div","activity-progress"), labels=el("div","metrics");
  if(percent){
    const bar=el("progress");bar.max=100;bar.value=route.progress;bar.setAttribute("aria-label",w.progress);
    wrap.append(bar);labels.append(el("span",null,route.progress+" % "+w.complete));
  }
  if(Number.isFinite(end?.getTime()))labels.append(el("span",null,w.expectedEnd+" "+clock.format(end)));
  wrap.append(labels);return wrap;
}

export const timelineStyle = `
  .ledger{--edge:20px;--stamp:60px;--gap:12px;--badge:34px;--day-h:38px;position:relative;min-height:0;overflow:auto;overscroll-behavior-y:contain;overflow-anchor:none;scrollbar-width:thin;scroll-padding-top:var(--day-h);background:var(--nd-bg)}
  .ledger h3{position:sticky;z-index:1;top:0;display:flex;align-items:center;margin:0;padding-inline:var(--edge);min-height:var(--day-h);background:var(--nd-surface);border-block:1px solid var(--nd-line);font-size:14px;font-weight:600}
  .entry{display:grid;grid-template-columns:var(--stamp) var(--badge) minmax(0,1fr) auto;grid-template-areas:"time pin title state" "time pin body body";align-content:start;column-gap:var(--gap);position:relative;padding:16px var(--edge)}
  .entry::before{content:"";position:absolute;inset-block:0;inset-inline-start:calc(var(--edge) + var(--stamp) + var(--gap) + var(--badge)/2 - 1px);width:2px;background:var(--nd-line);pointer-events:none}
  .entry:first-of-type::before{inset-block-start:32px}.entry:last-of-type::before{inset-block-end:calc(100% - 32px)}
  .entry+.entry::after{content:"";position:absolute;top:0;inset-inline:calc(var(--edge) + var(--stamp) + 2 * var(--gap) + var(--badge)) var(--edge);border-top:1px solid var(--nd-line)}
  .entry time{grid-area:time;align-self:start;padding-top:3px;font-size:12px;text-align:end;white-space:nowrap;font-variant-numeric:tabular-nums}
  .moment{position:relative;grid-area:pin;align-self:start;display:grid;place-items:center;min-height:40px;margin-top:-7px;padding:0}
  .badge{width:var(--badge);height:var(--badge);display:grid;place-items:center;border-radius:50%;background:var(--nd-off);color:var(--nd-muted);box-shadow:0 0 0 3px var(--nd-bg)}
  .badge.warning{color:var(--nd-warning)}.badge.critical{color:var(--nd-error)}.badge.live,.outcome.live{color:var(--nd-accent)}
  .moment[aria-current=true] .badge{background:var(--nd-tint);outline:1px solid var(--nd-mark)}.moment:hover .badge{outline:2px solid currentColor}
  .entry h4{grid-area:title;min-width:0;margin:0;font-size:16px;font-weight:600;line-height:1.35;overflow-wrap:anywhere}
  .entry:has(.route+.route) h4{grid-column:title / -1}.entry>.outcome{grid-area:state;align-self:start;justify-self:end}
  .entry-body{grid-area:body;min-width:0}.message{margin:4px 0 0;white-space:pre-wrap;overflow-wrap:anywhere}
  .route{display:grid;justify-items:start;gap:6px;margin-top:8px;min-width:0}.route:empty{display:none}.route+.route{margin-top:10px;padding-top:8px;border-top:1px solid var(--nd-line)}
  .metadata,.choices,.confirmation,.metrics{display:flex;flex-wrap:wrap;align-items:center;gap:5px 12px}.metadata:empty{display:none}
  .attribute,.requested,.metrics{color:var(--nd-muted);font-size:13px;overflow-wrap:anywhere}
  .attribute{display:inline-flex;align-items:center;gap:5px;max-width:100%;min-width:0}.attribute ha-icon{--mdc-icon-size:16px}
  .outcome.sent ha-icon,.outcome.read ha-icon{color:var(--nd-success)}.outcome.failed ha-icon{color:var(--nd-error)}.outcome.blocked ha-icon,.outcome.partial ha-icon{color:var(--nd-warning)}
  .activity-progress{display:grid;gap:4px;width:min(100%,290px)}.activity-progress progress{width:100%;height:5px;accent-color:var(--nd-accent)}.metrics{justify-content:space-between;font-variant-numeric:tabular-nums}
  .choices,.confirmation{max-width:100%}.choices button{border:1px solid var(--nd-border);border-radius:5px;color:var(--nd-ink);min-height:36px;padding:4px 12px;overflow-wrap:anywhere;max-width:100%}.choices .solid-btn{color:var(--nd-on-action)}
  .confirmation span{overflow-wrap:anywhere}.choices button:hover{border-color:var(--nd-ink)}
  @container(max-width:540px){.ledger{--edge:12px;--gap:9px;--badge:28px}.entry{grid-template-columns:var(--badge) minmax(0,1fr) auto;grid-template-areas:"pin time state" "pin title title" "pin body body"}.entry::before{inset-inline-start:calc(var(--edge) + var(--badge)/2 - 1px)}.entry+.entry::after{inset-inline-start:calc(var(--edge) + var(--badge) + var(--gap))}.entry time{padding:0;text-align:start}.entry h4{margin-top:4px}.badge ha-icon{--mdc-icon-size:17px}}
  @media(pointer:coarse){.choices button,.moment{min-height:44px}}
`;

export class Timeline {
  constructor(list, run) {
    this.list=list;
    this.run=run;
    this.reset();
    list.addEventListener("scroll", () => this.track(), {passive:true});
    list.addEventListener("keydown", event => {
      const current=event.target.closest(".moment");
      if (!current) return;
      const pins=this.pins(), i=pins.indexOf(current);
      const next={ArrowUp:i-1, ArrowDown:i+1, Home:0, End:pins.length-1}[event.key];
      if (next === undefined) return;
      event.preventDefault();
      this.visit(pins[Math.max(0,Math.min(pins.length-1,next))].dataset.key);
    });
  }
  reset() {
    this.active=this.confirm=null;
    this.lock=null;
    this.signature=null;
    this.list.scrollTop=0;
  }
  pins(){return Array.from(this.list.querySelectorAll(".moment"));}
  mark(key) {
    this.active=key;
    for (const p of this.pins()) {
      if (p.dataset.key===key) p.setAttribute("aria-current","true");
      else p.removeAttribute("aria-current");
    }
  }
  track() {
    const l=this.list,pins=this.pins();
    if (!pins.length||!l.clientHeight||(this.lock!==null&&Math.abs(l.scrollTop-this.lock)<2)) return;
    this.lock=null;
    const y=l.getBoundingClientRect().top+l.querySelector("h3").offsetHeight+1;
    const p=l.scrollTop>0&&l.scrollTop+l.clientHeight>=l.scrollHeight-2 ? pins.at(-1) :
      pins.reduce((a,b)=>Math.abs(a.getBoundingClientRect().top-y)<=Math.abs(b.getBoundingClientRect().top-y)?a:b);
    this.mark(p.dataset.key);
  }
  visit(key) {
    this.mark(key);
    const pin=this.pins().find(p=>p.dataset.key===key);
    this.list.scrollTop+=pin.closest("article").getBoundingClientRect().top-this.list.getBoundingClientRect().top-pin.closest("section").querySelector("h3").offsetHeight-1;
    this.lock=this.list.scrollTop;
    pin.focus({preventScroll:true});
  }
  render(rows,phase,filter,locale,zone,w,userName) {
    const now=new Date(),day=new Intl.DateTimeFormat(locale,{dateStyle:"full",timeZone:zone}), today=day.format(now);
    const sig=JSON.stringify([rows,phase,filter,locale,zone,this.confirm,today,userName]);
    if(sig===this.signature)return;
    this.signature=sig;
    const l=this.list, top=l.scrollTop, old=this.pins().find(p=>p.dataset.key===this.active);
    const offset=old?.getBoundingClientRect().top-l.getBoundingClientRect().top;
    const focus=l.getRootNode().activeElement;
    const focused=focus?.closest("article")?.dataset.key, role=focus?.className;
    const frag=document.createDocumentFragment(),clock=new Intl.DateTimeFormat(locale,{timeStyle:"short",timeZone:zone});
    const stamp=new Intl.DateTimeFormat(locale,{hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23",timeZone:zone});
    const dateOnly=new Intl.DateTimeFormat(locale,{year:"numeric",month:"long",day:"numeric",timeZone:zone});
    const civil=Object.fromEntries(new Intl.DateTimeFormat("en-US",{timeZone:zone,year:"numeric",month:"numeric",day:"numeric"}).formatToParts(now).map(p=>[p.type,p.value]));
    const yesterday=new Intl.DateTimeFormat(locale,{dateStyle:"full",timeZone:"UTC"}).format(Date.UTC(+civil.year,+civil.month-1,+civil.day-1));
    let group, last;
    for(const [index,row] of rows.entries()){
      const routes=row.routes.filter(r=>filter==="all"||(filter==="live"?row.type==="live":filter==="sent"?r.status==="sent":filter==="problems"?r.status!=="sent"||["blocked","failed","interrupted"].includes(r.repeat):r.fallback||r.for.length));
      if(!routes.length)continue;
      const date=new Date(row.timestamp), label=day.format(date), key=row.id||row.timestamp+":"+index;
      if(last!==label){group=el("section");const relative=label===today?w.today:label===yesterday?w.yesterday:"";group.append(el("h3",null,relative?relative+" · "+dateOnly.format(date):label));frag.append(group);last=label;}
      const entry=el("article","entry");entry.dataset.key=key;
      const title=row.title||w.untitled,pin=button("moment");
      const time=el("time",null,stamp.format(date));time.dateTime=row.timestamp;
      const badge=el("span","badge "+(Object.hasOwn(icons,row.type)?row.type:"info"));
      badge.innerHTML=glyph(icons[row.type]||icons.info);pin.append(badge);
      pin.title=w[row.type]||row.type;
      pin.dataset.key=key;pin.setAttribute("aria-label",label+", "+time.textContent+": "+pin.title+" · "+title);pin.onclick=()=>this.visit(key);
      const body=el("div","entry-body"),heading=el("h4",null,title);
      entry.append(time,pin,heading);
      body.append(el("p","message",row.message));
      for(const r of routes){
        const detail=el("div","route"),meta=el("div","metadata");
        (routes.length===1?entry:detail).append(outcome(r,row.type,w));
        if(row.type==="live"&&["sent","partial"].includes(r.status)){
          const progress=progressLine(r,date,clock,w);if(progress)detail.append(progress);
        }
        const scope=r.groups||w.scopes[r.scope];
        if(scope)meta.append(attribute(audiences[r.scope]||audiences.group,w.scopes[r.scope]||scope,r.groups||(r.scope==="personal"&&userName)||scope,"audience"));
        if(r.for.length){const names="FB: "+r.for.map(n=>"@"+n.replace(/\s+/g,"_")).join(" ");meta.append(attribute("arrow-u-right-top",names,names));}
        if(r.devices?.length)meta.append(attribute("cellphone",w.handedTo+": "+r.devices.join(", "),r.devices.join(" · ")));
        const reason=r.reason&&r.reason!=="not_attempted"&&w[r.reason];
        const reasons=el("div","metadata reasons");
        if(reason)reasons.append(attribute(r.reason==="person_not_home"?"home-outline":"information-outline",reason,reason));
        if(r.fallback&&w["fb_"+r.fallback])reasons.append(attribute("arrow-u-right-top",w.forwarded,w["fb_"+r.fallback]));
        else if(!r.for.length&&r.status!=="sent"&&!r.fallback)reasons.append(attribute("arrow-u-right-top",w.forwarded,w.fb_none));
        if(reasons.childElementCount)detail.append(reasons);
        if(r.read&&r.status!=="sent")meta.append(attribute("email-open-outline",w.read,w.read));
        if(r.due)meta.append(attribute("alarm",w.due,w.due+" "+clock.format(new Date(r.due))));
        if(r.repeat){const label=[w["repeat_"+r.repeat],w[r.repeat_reason]].filter(Boolean).join(" · ");if(label)detail.append(attribute("clock-outline",label,label));}
        detail.append(meta);
        if(r.action_requested)detail.append(el("div","requested",w.requested+": "+r.action_requested));
        if(r.actions?.length)this.buttons(detail,r.actions,w);
        body.append(detail);
      }
      entry.append(body);group.append(entry);
    }
    if(!frag.childElementCount)frag.append(el("div","empty",w[phase==="ready"?(rows.length?"noMatch":"empty"):phase]));
    l.replaceChildren(frag);
    const pins=this.pins(), anchor=pins.find(p=>p.dataset.key===this.active);
    this.mark((anchor||pins[0])?.dataset.key);
    if(anchor&&old&&top>0)l.scrollTop+=anchor.getBoundingClientRect().top-l.getBoundingClientRect().top-offset;
    this.lock=l.scrollTop;
    if(focused&&role==="moment")pins.find(p=>p.dataset.key===focused)?.focus({preventScroll:true});
  }
  buttons(body,actions,w) {
    const wrap=el("div","choices");
    const draw=()=>{
      wrap.replaceChildren();
      for(const a of actions){
        const b=button("choice",a.title);wrap.append(b);
        b.onclick=()=>{
          this.list.querySelector(".confirmation .cancel")?.click();
          this.confirm=a.id;
          const box=el("div","confirmation"),cancel=button("quiet-btn cancel",w.cancel),yes=button("solid-btn",w.execute);
          box.append(el("span",null,w.confirm+" "+a.title+"?"),cancel,yes);wrap.replaceChildren(box);
          cancel.onclick=()=>{this.confirm=null;draw();wrap.querySelector("button")?.focus({preventScroll:true});};
          yes.onclick=()=>{yes.disabled=cancel.disabled=true;this.confirm=null;this.run(a.id);};
          cancel.focus({preventScroll:true});
        };
        if(this.confirm===a.id)queueMicrotask(()=>{if(b.isConnected&&this.confirm===a.id)b.click();});
      }
    };
    body.append(wrap);draw();
  }
}
