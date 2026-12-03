// One scrolling surface keeps timestamps and messages aligned as details open.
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
  if(caption)n.append(document.createTextNode(caption));
  else {n.setAttribute("role","img");n.setAttribute("aria-label",label);}
  return n;
}

export const timelineStyle = `
  .ledger{--edge:20px;--stamp:60px;--gap:12px;--badge:36px;--day-h:38px;position:relative;min-height:0;overflow:auto;overscroll-behavior-y:contain;overflow-anchor:none;scrollbar-width:thin;scroll-padding-top:var(--day-h);background:var(--nd-bg)}
  .ledger h3{position:sticky;z-index:1;top:0;display:flex;align-items:center;margin:0;padding-inline:16px;height:var(--day-h);background:var(--nd-surface);border-bottom:1px solid var(--nd-line);font-size:14px;font-weight:600}
  .entry{position:relative;display:grid;grid-template-columns:auto minmax(0,1fr);column-gap:var(--gap);padding-inline-start:var(--edge)}
  .entry::before{content:"";position:absolute;inset-block:0;inset-inline-start:calc(var(--edge) + var(--stamp) + var(--gap) + var(--badge)/2 - 1px);width:2px;background:var(--nd-line);pointer-events:none}
  .entry:first-of-type::before{inset-block-start:32px}.entry:last-of-type::before{inset-block-end:calc(100% - 32px)}
  .moment{position:relative;align-self:start;display:grid;grid-template-columns:var(--stamp) var(--badge);gap:var(--gap);align-items:center;padding:0;height:64px;color:var(--nd-muted)}
  .moment time{font-size:12px;text-align:end;white-space:nowrap;font-variant-numeric:tabular-nums}
  .badge{width:var(--badge);height:var(--badge);display:grid;place-items:center;border-radius:50%;background:var(--nd-off);color:var(--nd-muted);box-shadow:0 0 0 4px var(--nd-bg)}
  .badge.warning{color:var(--nd-warning)}.badge.critical{color:var(--nd-error)}.badge.live{color:var(--nd-accent)}
  .moment[aria-current=true] .badge{background:var(--nd-tint);outline:1px solid var(--nd-mark)}.moment:hover .badge{outline:2px solid currentColor}
  .entry-body{min-width:0;border-bottom:1px solid var(--nd-line);padding:10px var(--edge) 10px 0}
  .summary{width:100%;min-height:44px;display:grid;grid-template-columns:minmax(0,1fr) 20px;gap:12px;align-items:start;text-align:start;padding:0}
  .summary:hover{background:var(--nd-hover)}.summary>ha-icon{color:var(--nd-muted);margin-top:4px}.summary[aria-expanded=true]>ha-icon{transform:rotate(180deg)}
  .entry strong,.entry .message{display:block;overflow-wrap:anywhere}.entry strong{font-size:14px;font-weight:600}.entry .message{white-space:pre-wrap;margin:2px 0;color:var(--nd-text);font-size:14px}
  .metadata,.choices,.confirmation{display:flex;flex-wrap:wrap;align-items:center;gap:4px 12px}.metadata,.entry-details,.requested{color:var(--nd-muted);font-size:13px;overflow-wrap:anywhere}
  .attribute{display:inline-flex;align-items:center;gap:4px;max-width:100%;overflow-wrap:anywhere}
  .attribute ha-icon{--mdc-icon-size:16px}.outcome.sent ha-icon{color:var(--nd-success)}.outcome.failed ha-icon{color:var(--nd-error)}.outcome.blocked ha-icon,.outcome.partial ha-icon{color:var(--nd-warning)}
  .entry-details{border-inline-start:2px solid var(--nd-line);padding:2px 9px;margin:6px 0 4px}.entry-details div+div{margin-top:3px}
  .choices,.confirmation,.requested{margin:8px 0 2px}.choices:empty{display:none}.choices button{border:1px solid var(--nd-ink);border-radius:18px;color:var(--nd-ink);min-height:36px;padding:4px 12px;overflow-wrap:anywhere;max-width:100%}
  .confirmation{padding:9px;background:var(--nd-bg);border-left:2px solid var(--nd-ink)}.confirmation span{width:100%;overflow-wrap:anywhere}
  .moment:focus-visible,.summary:focus-visible{outline-offset:-2px}
  @container(max-width:680px){.ledger{--edge:12px;--badge:30px;--gap:9px}.summary,.metadata{gap:4px 8px}}
  @container(max-width:400px){.ledger{--edge:8px;--badge:26px;--gap:6px;--stamp:56px}.badge ha-icon{--mdc-icon-size:17px}}
  @media(pointer:coarse){.choices button{min-height:44px}}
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
    this.active=this.open=this.confirm=null;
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
  expand(key) {
    this.open=key;
    for(const entry of this.list.querySelectorAll("article")){
      const open=entry.dataset.key===key;
      entry.querySelector(".moment").setAttribute("aria-expanded",String(open));
      entry.querySelector(".summary").setAttribute("aria-expanded",String(open));
      entry.querySelector(".entry-details").hidden=!open;
    }
  }
  visit(key) {
    this.expand(key);
    this.mark(key);
    const pin=this.pins().find(p=>p.dataset.key===key);
    this.list.scrollTop+=pin.getBoundingClientRect().top-this.list.getBoundingClientRect().top-pin.closest("section").querySelector("h3").offsetHeight-1;
    this.lock=this.list.scrollTop;
    pin.focus({preventScroll:true});
  }
  render(rows,phase,filter,locale,zone,w) {
    const day=new Intl.DateTimeFormat(locale,{dateStyle:"full",timeZone:zone}), today=day.format(new Date());
    const sig=JSON.stringify([rows,phase,filter,locale,zone,this.confirm,today]);
    if(sig===this.signature)return;
    this.signature=sig;
    const l=this.list, top=l.scrollTop, old=this.pins().find(p=>p.dataset.key===this.active);
    const offset=old?.getBoundingClientRect().top-l.getBoundingClientRect().top;
    const focus=l.getRootNode().activeElement;
    const focused=focus?.closest("article")?.dataset.key, role=focus?.className;
    const frag=document.createDocumentFragment(),clock=new Intl.DateTimeFormat(locale,{timeStyle:"short",timeZone:zone});
    const stamp=new Intl.DateTimeFormat(locale,{hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23",timeZone:zone});
    const dateOnly=new Intl.DateTimeFormat(locale,{year:"numeric",month:"long",day:"numeric",timeZone:zone});
    let group, last;
    for(const [index,row] of rows.entries()){
      const routes=row.routes.filter(r=>filter==="all"||(filter==="sent"?r.status==="sent":filter==="problems"?r.status!=="sent"||["blocked","failed","interrupted"].includes(r.repeat):r.fallback||r.for.length));
      if(!routes.length)continue;
      const date=new Date(row.timestamp), label=day.format(date), key=row.id||row.timestamp+":"+index;
      if(last!==label){group=el("section");group.append(el("h3",null,label===today?w.today+" · "+dateOnly.format(date):label));frag.append(group);last=label;}
      const entry=el("article","entry");entry.dataset.key=key;
      const title=row.title||w.untitled,pin=button("moment");
      const time=el("time",null,stamp.format(date));time.dateTime=row.timestamp;
      const badge=el("span","badge "+(Object.hasOwn(icons,row.type)?row.type:"info"));
      badge.innerHTML=glyph(icons[row.type]||icons.info);pin.append(time,badge);
      pin.title=w[row.type]||row.type;
      pin.dataset.key=key;pin.setAttribute("aria-label",label+", "+time.textContent+": "+pin.title+" · "+title);pin.onclick=()=>this.visit(key);
      const body=el("div","entry-body"),summary=button("summary"),copy=el("span"),meta=el("span","metadata");
      const details=el("div","entry-details");details.id="nd-route-"+index;
      pin.setAttribute("aria-controls",details.id);summary.setAttribute("aria-controls",details.id);
      summary.onclick=()=>{this.expand(this.open===key?null:key);this.mark(key);};
      copy.append(el("strong",null,title),el("span","message",row.message),meta);
      summary.append(copy);summary.insertAdjacentHTML("beforeend",glyph("chevron-down"));
      body.append(summary,details);
      for(const r of routes){
        const scope=r.groups?[w.scopes.group,r.groups].join(": "):w.scopes[r.scope];
        if(scope)meta.append(attribute(audiences[r.scope]||audiences.group,scope,r.groups||"","audience"));
        if(r.for.length){const names="FB: "+r.for.map(n=>"@"+n.replace(/\s+/g,"_")).join(" ");meta.append(attribute("arrow-u-right-top",names,names));}
        const status=w[r.status]||r.status;
        meta.append(attribute(outcomes[r.status]||"information-outline",r.status==="sent"?w.sentHint:status,status,"outcome "+r.status));
        if(["sent","partial","already_sent"].includes(r.fallback))meta.append(attribute("arrow-u-right-top",w["fb_"+r.fallback],w.forwarded));
        if(r.read)meta.append(attribute("email-open-outline",w.read));
        if(r.due)meta.append(attribute("alarm",w.due+" "+clock.format(new Date(r.due))));
        const lines=[[w[row.type]||row.type,scope].filter(Boolean).join(" · "),r.status==="sent"&&w.sentHint,r.reason && r.reason!=="not_attempted" && w[r.reason],r.fallback?w["fb_"+r.fallback]:!r.for.length&&r.status!=="sent"&&w.fb_none,
          r.read&&w.read,r.due&&w.due+" "+clock.format(new Date(r.due)),r.repeat&&[w["repeat_"+r.repeat],w[r.repeat_reason]].filter(Boolean).join(" · ")];
        for(const str of lines.filter(Boolean))details.append(el("div",null,str));
        if(r.devices?.length)details.append(el("div",null,w.handedTo+": "+r.devices.join(", ")));
        if(r.action_requested)body.append(el("div","requested",w.requested+": "+r.action_requested));
        if(r.actions?.length)this.buttons(body,r.actions,w);
      }
      entry.append(pin,body);group.append(entry);
    }
    if(!frag.childElementCount)frag.append(el("div","empty",w[phase==="ready"?(rows.length?"noMatch":"empty"):phase]));
    l.replaceChildren(frag);
    const pins=this.pins(), anchor=pins.find(p=>p.dataset.key===this.active);
    this.expand(this.open);
    this.mark((anchor||pins[0])?.dataset.key);
    if(anchor&&old&&top>0)l.scrollTop+=anchor.getBoundingClientRect().top-l.getBoundingClientRect().top-offset;
    this.lock=l.scrollTop;
    if(focused&&["summary","moment"].includes(role))pins.find(p=>p.dataset.key===focused)?.closest("article").querySelector("."+role)?.focus({preventScroll:true});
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
