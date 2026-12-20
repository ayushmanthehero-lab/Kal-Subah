/* All API-derived text is rendered with textContent or text nodes. */
const NS = "http://www.w3.org/2000/svg";
const paths = {
  sun:["M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5","M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0"],
  history:["M3 10a9 9 0 1 1 2 8M3 4v6h6","M12 7v5l3 2"],
  layers:["m12 3 9 5-9 5-9-5 9-5ZM3 12l9 5 9-5M3 16l9 5 9-5"],
  bell:["M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9ZM10 21h4"],
  shield:["M12 3 3 6v6c0 5 9 9 9 9s9-4 9-9V6l-9-3Z","m8 12 3 3 5-6"],
  user:["M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21v-2a8 8 0 0 1 16 0v2"],
  arrow:["M4 12h16m-6-6 6 6-6 6"],
  chevron:["m9 5 7 7-7 7"],
  external:["M14 3h7v7m0-7L10 14M10 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-5"],
  plus:["M12 5v14M5 12h14"],
  check:["m5 12 4 4L19 6"],
  alert:["m12 3 10 18H2L12 3ZM12 9v4M12 17h.01"],
  x:["m6 6 12 12M6 18 18 6"],
  edit:["m16 3 5 5M4 20l5-1L21 7a2.1 2.1 0 0 0-4-4L5 15l-1 5Z"],
  trash:["M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7"],
  refresh:["M20 7a9 9 0 0 0-15-2L2 8m0-6v6h6M4 17a9 9 0 0 0 15 2l3-3m0 6v-6h-6"],
  book:["M12 5C8 2 3 3 3 3v16s5-1 9 2c4-3 9-2 9-2V3s-5-1-9 2ZM12 5v16"],
  clock:["M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2"],
  lock:["M6 10h12a1 1 0 0 1 1 1v9H5v-9a1 1 0 0 1 1-1ZM8 10V7a4 4 0 0 1 8 0v3M12 14v3"],
  search:["M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6"],
  upload:["M12 16V3m-5 5 5-5 5 5M4 15v6h16v-6"],
  wand:["m4 20 12-12 4 4L8 24M15 2l1 3 3 1-3 1-1 3-1-3-3-1 3-1 1-3ZM5 3l1 2 2 1-2 1-1 2-1-2-2-1 2-1 1-2"],
  code:["m8 5-7 7 7 7M16 5l7 7-7 7M14 3l-4 18"],
  file:["M14 2H5v20h14V7l-5-5ZM14 2v6h5M8 12h8M8 16h8"],
  logout:["M9 3H3v18h6M10 12h12m-5-5 5 5-5 5"],
  mail:["M3 5h18v14H3V5Zm0 1 9 7 9-7"],
  copy:["M8 8h13v13H8V8ZM16 8V3H3v13h5"],
  eye:["M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0"],
  home:["m3 10 9-7 9 7M5 9v12h14V9M9 21v-8h6v8"],
  info:["M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 11v6M12 7h.01"],
  wifi:["M2 8a16 16 0 0 1 20 0M5 12a11 11 0 0 1 14 0M8 16a6 6 0 0 1 8 0M12 20h.01"],
  settings:["M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"],
  calendar:["M4 5h16v16H4V5ZM8 2v6M16 2v6M4 10h16M8 14h2M14 14h2M8 17h2"],
  play:["m8 4 13 8-13 8V4Z"],
  pause:["M8 4v16M16 4v16"],
  globe:["M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M3 12h18M12 3c5 5 5 13 0 18-5-5-5-13 0-18"],
  school:["m2 9 10-7 10 7M5 8v13h14V8M9 21v-7h6v7M12 6v3M10.5 7.5h3"],
  sparkles:["M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3ZM19 3l.8 2.2L22 6l-2.2.8L19 9l-.8-2.2L16 6l2.2-.8L19 3ZM5 15l.8 2.2L8 18l-2.2.8L5 21l-.8-2.2L2 18l2.2-.8L5 15Z"],
  send:["M22 2 11 13M22 2l-7 20-4-9-9-4 20-7Z"]
};

export function icon(name, extra="") {
  const svg=document.createElementNS(NS,"svg");
  svg.setAttribute("viewBox","0 0 24 24"); svg.setAttribute("fill","none");
  svg.setAttribute("stroke","currentColor"); svg.setAttribute("stroke-width","1.65");
  svg.setAttribute("stroke-linecap","round"); svg.setAttribute("stroke-linejoin","round");
  svg.setAttribute("class","icon"+(extra?" "+extra:"")); svg.setAttribute("aria-hidden","true");
  for(const d of (paths[name]||paths.info)) { const path=document.createElementNS(NS,"path"); path.setAttribute("d",d); svg.append(path); }
  return svg;
}
export function hydrateIcons(root=document) {
  root.querySelectorAll("[data-icon]").forEach(n=>n.replaceChildren(icon(n.dataset.icon)));
}
export function el(tag,props={},...children) {
  const n=document.createElement(tag);
  let value;
  for(const [key,v] of Object.entries(props||{})) {
    if(v===undefined||v===null) continue;
    if(key==="class"||key==="className") n.className=v;
    else if(key==="text") n.textContent=String(v);
    else if(key==="value") value=v;
    else if(key==="dataset") Object.assign(n.dataset,v);
    else if(key.startsWith("on")&&typeof v==="function") n.addEventListener(key.slice(2).toLowerCase(),v);
    else if(["checked","disabled","hidden","selected","required","readOnly","multiple","open"].includes(key)) n[key]=Boolean(v);
    else n.setAttribute(key,String(v));
  }
  for(const child of children.flat(Infinity)) if(child!==null&&child!==undefined&&child!==false) n.append(child instanceof Node?child:document.createTextNode(String(child)));
  if(value!==undefined) n.value=value;
  return n;
}
export function button(label,options={}) {
  const {variant="",size="",icon:iconName,onClick,...props}=options;
  const b=el("button",{type:"button",class:"button"+(variant?" button-"+variant:"")+(size?" button-"+size:""),...props});
  if(iconName) b.append(icon(iconName));
  if(label) b.append(el("span",{text:label}));
  if(onClick) b.addEventListener("click",onClick);
  return b;
}
export function safeUrl(value) {
  try { const u=new URL(value); return ["https:","http:"].includes(u.protocol)&&!u.username&&!u.password?u.href:null; } catch { return null; }
}
export function externalLink(label,url,className="") {
  const safe=safeUrl(url);
  return safe?el("a",{href:safe,target:"_blank",rel:"noopener noreferrer",referrerpolicy:"no-referrer",class:className},label,icon("external")):el("span",{class:className,text:label});
}
export function chip(text,tone="neutral",iconName="") {
  return el("span",{class:"chip "+tone},iconName?icon(iconName):null,text);
}
export function message(text,tone="",iconName="info") {
  return el("div",{class:"inline-message"+(tone?" "+tone:""),role:tone==="error"?"alert":"status"},icon(iconName),el("span",{text}));
}
export function field(label,input,help="") {
  const id=input.id||("field-"+randomId()); input.id=id;
  const labelable=["INPUT","SELECT","TEXTAREA","BUTTON"].includes(input.tagName);
  const labelId=id+"-label";
  const title=labelable?el("label",{for:id,class:"field-label",text:label}):el("div",{id:labelId,class:"field-label",text:label});
  if(!labelable){input.setAttribute("role","group");input.setAttribute("aria-labelledby",labelId);}
  return el("div",{class:"field"},title,input,help?el("p",{class:"field-help",text:help}):null);
}
export function randomId() { return globalThis.crypto?.randomUUID?.()||("id-"+Date.now().toString(36)+"-"+Math.random().toString(36).slice(2,8)); }
export function gradeLabel(grade) { return Number(grade)===-2?"Nursery":Number(grade)===-1?"Kindergarten":"Class "+grade; }
export function gradeSelect(value=1) {
  return el("select",{"aria-label":"Class",value:String(value)},[-2,-1,...Array.from({length:12},(_,i)=>i+1)].map(g=>el("option",{value:g,text:gradeLabel(g)})));
}
export function schoolSelect(schools,value="") {
  const opts=schools.map(s=>el("option",{value:s.id,text:s.name}));
  return el("select",{"aria-label":"School",required:true,value:value||schools[0]?.id||""},opts.length?opts:[el("option",{value:"",text:"No schools configured"})]);
}
export function activityControl(value,change) {
  const group=el("div",{class:"segmented",role:"group","aria-label":"School-day activity"});
  for(const [v,t] of [["regular","Regular classes"],["exam","An exam"]]) {
    const b=el("button",{type:"button","aria-pressed":String(value===v),text:t,onClick:()=>{
      group.querySelectorAll("button").forEach(x=>x.setAttribute("aria-pressed",String(x===b))); change(v);
    }}); group.append(b);
  }
  return group;
}
export function dateIST(date=new Date()) {
  const parts=new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(date);
  const get=t=>parts.find(p=>p.type===t)?.value;
  return get("year")+"-"+get("month")+"-"+get("day");
}
export function nextDate(date,days=1) { const d=new Date(date+"T12:00:00Z"); d.setUTCDate(d.getUTCDate()+days); return d.toISOString().slice(0,10); }
export function formatDate(value,options={}) {
  if(!value) return "Not recorded";
  const d=new Date(String(value).length===10?value+"T12:00:00Z":value);
  if(Number.isNaN(d.getTime())) return "Date unavailable";
  return new Intl.DateTimeFormat("en-IN",{timeZone:"Asia/Kolkata",day:"numeric",month:"short",year:"numeric",...options}).format(d);
}
export function formatTime(value) {
  if(!value) return "Not recorded";
  const d=new Date(value); if(Number.isNaN(d.getTime())) return "Time unavailable";
  return new Intl.DateTimeFormat("en-IN",{timeZone:"Asia/Kolkata",hour:"numeric",minute:"2-digit",hour12:true}).format(d)+" IST";
}
export function formatStamp(value) { return value?formatDate(value)+" · "+formatTime(value):"Not yet verified"; }
export function clockLabel(value) {
  if(!value||!/^\d{2}:\d{2}$/.test(value)) return value||"Not announced";
  const [h,m]=value.split(":").map(Number); return (h%12||12)+":"+String(m).padStart(2,"0")+" "+(h>=12?"PM":"AM");
}
export function toLocalIST(value) {
  const d=new Date(value); if(Number.isNaN(d.getTime())) return "";
  const p=new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).formatToParts(d);
  const g=t=>p.find(x=>x.type===t)?.value; return g("year")+"-"+g("month")+"-"+g("day")+"T"+g("hour")+":"+g("minute");
}
export function fromLocalIST(value) { return value?new Date(value+":00+05:30").toISOString():undefined; }
export function ago(value) {
  if(!value) return "Never checked";
  const n=Math.floor((Date.now()-new Date(value).getTime())/60000);
  if(!Number.isFinite(n)) return "Time unavailable";
  if(n<0) return "Recorded ahead of this clock";
  if(n<1) return "Just now"; if(n<60) return n+" min ago";
  if(n<1440) return Math.floor(n/60)+" hr ago"; return Math.floor(n/1440)+" days ago";
}
export function busy(b,isBusy,label="Working…") {
  if(isBusy) { if(!b._idle) b._idle=[...b.childNodes]; b.replaceChildren(el("span",{class:"spinner"}),document.createTextNode(label)); b.disabled=true; b.setAttribute("aria-busy","true"); }
  else { if(b._idle) { b.replaceChildren(...b._idle); delete b._idle; } b.disabled=false; b.removeAttribute("aria-busy"); }
}
export function toast(text,tone="") {
  const box=el("div",{class:"toast"+(tone?" "+tone:""),role:tone==="error"?"alert":"status"},icon(tone==="error"?"alert":"check"),el("span",{text}));
  box.append(button("",{variant:"quiet",size:"icon",icon:"x","aria-label":"Dismiss message",onClick:()=>box.remove()}));
  const stack=document.getElementById("toast-stack"); if(!stack) return;
  stack.append(box); while(stack.children.length>4) stack.firstElementChild.remove();
  setTimeout(()=>box.remove(),tone==="error"?9000:4000);
}
export function openDialog(title,content) {
  const d=document.getElementById("app-dialog"), body=document.getElementById("dialog-body");
  body.replaceChildren(el("div",{class:"dialog-header"},el("h2",{id:"dialog-title",text:title}),button("",{variant:"quiet",size:"icon",icon:"x","aria-label":"Close dialog",onClick:()=>d.close()})),content);
  if(!d.open) d.showModal(); return d;
}
export function confirmDialog(title,text,label="Continue",danger=false) {
  return new Promise(resolve=>{
    let accepted=false;
    const content=el("div",{},el("p",{class:"dialog-copy",text}));
    const d=openDialog(title,content);
    content.append(el("div",{class:"dialog-actions"},button("Cancel",{variant:"secondary",onClick:()=>d.close()}),button(label,{variant:danger?"danger":"",onClick:()=>{accepted=true;d.close();}})));
    d.addEventListener("close",()=>resolve(accepted),{once:true});
  });
}
export function emptyState(title,text,actions=[],iconName="book") {
  return el("div",{class:"empty-state"},el("div",{class:"round-icon"},icon(iconName)),el("h3",{text:title}),el("p",{text}),actions.length?el("div",{class:"button-row"},actions):null);
}
export function pageHeading(id,eyebrow,title,description,action) {
  return el("div",{class:"page-heading"},el("div",{},el("div",{class:"eyebrow",text:eyebrow}),el("h1",{id,text:title}),el("p",{text:description})),action||null);
}
export function statCard(value,title,detail="") { return el("div",{class:"stat-card"},el("div",{class:"stat-value",text:value}),el("div",{class:"stat-label"},el("strong",{text:title}),detail)); }
export function loading(text="Loading…") { return el("div",{class:"loading-line",role:"status"},el("span",{class:"spinner"}),text); }
export function errorText(error) { return error?.message||"Something went wrong. Please try again."; }
export function sourceHealth(source) {
  if(source.status==="unconfigured") return {label:"Not configured",tone:"neutral",key:"attention"};
  if(source.status==="error") return {label:"Check failed",tone:"red",key:"attention"};
  if(source.status==="changed"||source.pending_review||source.coverage_review_required) return {label:"Needs review",tone:"amber",key:"attention"};
  if(!source.last_success_at) return {label:"Not verified",tone:"neutral",key:"attention"};
  const minutes=(Date.now()-new Date(source.last_success_at).getTime())/60000;
  if(minutes<0||minutes>Number(source.max_age_minutes||120)||!Number.isFinite(minutes)) return {label:"Check overdue",tone:"amber",key:"stale"};
  return {label:"Checked recently",tone:"green",key:"fresh"};
}
export function renderEvidence(evidence=[]) {
  const list=el("div",{class:"evidence-list"});
  const seen=new Set();
  for(const e of evidence) {
    const key=[e.url,e.quote,e.page].join("|"); if(seen.has(key)) continue; seen.add(key);
    const isUpload=String(e.url||"").startsWith("urn:kal-subah:upload:");
    const cite=el("cite",{},isUpload?el("span",{text:"Submitted school document"+(e.page?" · page "+e.page:"")+" · original retained for authorized review"}):externalLink("Open original"+(e.page?" · page "+e.page:""),e.url),e.document_id?el("span",{class:"sr-only",text:" Document "+e.document_id}):null);
    list.append(el("blockquote",{class:"evidence-quote"},el("p",{text:e.quote||"No quoted passage attached."}),cite));
  }
  return list;
}
const statuses={
  confirmed:{label:"Supported by reviewed notices",tone:"",symbol:"check"},
  needs_confirmation:{label:"School confirmation needed",tone:"amber",symbol:"info"},
  unknown:{label:"No current answer yet",tone:"amber",symbol:"search"},
  stale:{label:"A source check is overdue",tone:"amber",symbol:"clock"},
  conflict:{label:"Instructions conflict",tone:"red",symbol:"alert"}
};
export function decisionCard(decision,{profile=null,onEdit=null,onDelete=null,replay=false}={}) {
  const card=el("article",{class:"decision-card"});
  if(profile) {
    const actions=el("div",{class:"profile-actions"});
    if(onEdit) actions.append(button("",{variant:"quiet",size:"icon",icon:"edit","aria-label":"Edit "+profile.alias,onClick:onEdit}));
    if(onDelete) actions.append(button("",{variant:"quiet",size:"icon",icon:"trash","aria-label":"Remove "+profile.alias,onClick:onDelete}));
    card.append(el("div",{class:"profile-head"},el("div",{class:"avatar","aria-hidden":"true",text:(profile.alias||"?").slice(0,1).toUpperCase()}),el("div",{class:"profile-info"},el("h3",{text:profile.alias}),el("p",{text:(profile.school_name||decision?.school_name||"School")+" · "+gradeLabel(profile.grade)})),actions));
  }
  if(!decision) { card.append(el("div",{class:"decision-loading",role:"status"},el("span",{class:"spinner"}),"Checking reviewed notices…")); return card; }
  const hi=localStorage.getItem("ks-hi")==="1";
  const verdict=decision.status==="confirmed" && ({
    physical:hi?"स्कूल जाएँ":"Attend in person", remote:hi?"ऑनलाइन कक्षा":"Join online",
    closed:hi?"इस गतिविधि की छुट्टी है":"No class for this activity"
  })[decision.attendance];
  card.append(el("div",{class:"ks-verdict"+(verdict?" ks-ok":""),text:
    (replay?(hi?"पुराना उदाहरण · ":"Historical example · "):"")+
    (verdict || (hi?"पुष्टि नहीं हुई। स्कूल से पूछें।":"Unconfirmed. Check with the school before leaving."))}));
  const status=statuses[decision.status]||statuses.unknown;
  const body=el("div",{class:"decision-body"});
  body.append(el("div",{class:"decision-heading"},el("div",{class:"decision-status-line "+status.tone},icon(status.symbol),status.label),replay?chip("HISTORICAL","amber"):chip("LIVE","neutral")));
  body.append(el("h3",{class:"result-title",text:decision.headline||"No verified answer"}),el("p",{class:"result-summary",text:decision.summary||"Check the original school notice for further information."}));
  const facts=[];
  const addFact=(label,value,help)=>facts.push(el("div",{class:"decision-fact"},el("span",{class:"label",text:label}),el("strong",{text:value}),help?el("span",{text:help}):null));
  const attendance={physical:"At school",remote:"Remote classes",closed:"No classes for this activity",unknown:"Not confirmed"};
  addFact("Attendance",attendance[decision.attendance]||"Not confirmed",decision.status==="confirmed"?"Reviewed scope applies":"Read the decision status above");
  if(decision.start_time) addFact("Exact start",clockLabel(decision.start_time),"Announced start time");
  else if(decision.earliest_start) addFact("Not before",clockLabel(decision.earliest_start),"Earliest permitted start");
  else addFact("Start time","Not announced","No exact time established");
  if(decision.latest_end) addFact("Must end by",clockLabel(decision.latest_end),"Latest permitted finish");
  if(decision.exam) addFact("Exams",({scheduled:"As scheduled",cancelled:"Cancelled",confirm:"Confirm with school"})[decision.exam]||decision.exam);
  if(decision.online) addFact("Online learning",({scheduled:"Scheduled",optional:"Optional",none:"Not scheduled",confirm:"Confirm with school"})[decision.online]||decision.online);
  body.append(el("div",{class:"decision-facts"},facts));
  if(!decision.start_time&&decision.earliest_start) body.append(el("div",{class:"no-time"},icon("clock"),"“Not before” sets a limit. It does not announce when this school starts."));
  if(decision.mode==="replay"&&!profile) body.append(el("p",{class:"tiny muted spacer-top",text:decision.school_name+" · "+gradeLabel(decision.grade)+" · "+formatDate(decision.date)+" · "+(decision.activity==="exam"?"Exam":"Regular classes")}));
  const details=el("details",{class:"evidence-details"},el("summary",{},icon("book"),"Why this answer?"));
  const contents=el("div",{class:"evidence-content"});
  if(decision.reasons?.length) {
    contents.append(el("div",{class:"label",text:"How the notices apply"}),el("ul",{class:"reason-list"},decision.reasons.map(r=>el("li",{text:r.message}))));
  }
  if(decision.evidence?.length) contents.append(el("div",{class:"label",text:"The original wording"}),renderEvidence(decision.evidence));
  else contents.append(el("p",{class:"small muted",text:"There is no applicable reviewed evidence to quote for this check."}));
  if(decision.excluded_notices?.length) contents.append(el("div",{class:"spacer-top"},el("div",{class:"label",text:"Considered, but not applied"}),el("div",{class:"excluded-list"},decision.excluded_notices.map(n=>el("div",{class:"excluded-item"},el("strong",{text:n.id}),el("span",{text:n.reason}))))));
  if(decision.coverage?.note) contents.append(el("p",{class:"tiny muted spacer-top",text:decision.coverage.note}));
  if(decision.last_verified_at) contents.append(el("p",{class:"tiny muted spacer-top",text:"Last verified: "+formatStamp(decision.last_verified_at)}));
  details.append(contents); body.append(details); card.append(body);
  card.append(el("div",{class:"card-foot"},el("span",{text:replay?"Historical records only":"Checked "+formatTime(decision.checked_at)}),el("span",{text:"Coverage: "+(decision.coverage?.status||"incomplete")})));
  return card;
}
export function copyText(text) {
  if(navigator.clipboard&&window.isSecureContext) return navigator.clipboard.writeText(text);
  const input=el("textarea",{value:text,class:"sr-only"}); document.body.append(input); input.select();
  const ok=document.execCommand("copy"); input.remove(); return ok?Promise.resolve():Promise.reject(new Error("Copy is unavailable in this browser."));
}

export function tabKeydown(event) {
  if(!["ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;
  const group=event.currentTarget,items=[...group.querySelectorAll('[role="tab"]')];
  const current=items.indexOf(document.activeElement);if(current<0||!items.length)return;
  event.preventDefault();
  const next=event.key==="Home"?0:event.key==="End"?items.length-1:(current+(event.key==="ArrowRight"?1:-1)+items.length)%items.length;
  const target=items[next],id=target.id;target.click();
  requestAnimationFrame(()=>{const fresh=id?document.getElementById(id):target;fresh?.focus();});
}
