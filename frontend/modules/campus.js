import {el,button,dateIST,formatDate,formatStamp,gradeLabel,toast} from "../ui.js";

function source(text,url){
  return url?.startsWith("https://") ? el("a",{text,href:url,target:"_blank",rel:"noopener noreferrer"}) : el("span",{text});
}

function record(app,p,info){
  if(!["scanned","partial"].includes(info.status))return;
  const key=["ks.school.v1",p.id,p.school_id,p.grade].join(".");
  let previous;
  try{previous=JSON.parse(localStorage.getItem(key));}catch{return;}
  const events=info.events.filter(e=>e.grade===p.grade&&e.day>=dateIST());
  const seen=new Set(Array.isArray(previous)?previous:[]);
  const added=events.filter(e=>!seen.has(e.id));
  for(const e of added)seen.add(e.id);
  try{localStorage.setItem(key,JSON.stringify([...seen].slice(-1500)));}catch{return;}
  if(!previous||!added.length)return;
  const notes=added.map(e=>({
    id:key+"."+e.id,at:new Date().toISOString(),read:false,alias:p.alias,
    school_id:p.school_id,school_name:info.name,grade:p.grade,date:e.day,
    activity:["exam","cancelled"].includes(e.kind)?"exam":"regular",status:"unknown",
    title:info.name+" / "+(e.conflict?"Conflicting notices":e.title),
    message:e.conflict?"The sources disagree. Check with the school.":e.quote,
    summary:"Read the original before making attendance plans.",url:e.url
  })).filter(n=>!app.state.inbox.some(x=>x.id===n.id));
  if(!notes.length)return;
  app.setInbox([...notes,...app.state.inbox]);
  toast("New school notices in Updates");
  try{
    if(localStorage.getItem("ks.school.alerts")==="on"&&Notification.permission==="granted")
      new Notification("Kal Subah",{body:"New school notices. Open Updates to read them.",tag:"ks-school"});
  }catch{}
}

function alerts(){
  if(!("Notification" in window)||Notification.permission==="denied")return null;
  const active=()=>localStorage.getItem("ks.school.alerts")==="on"&&Notification.permission==="granted";
  const caption=()=>active()?"Turn off desktop alerts":"Enable desktop alerts";
  const control=button(caption(),{variant:"quiet",size:"small",onClick:async()=>{
    if(active())localStorage.removeItem("ks.school.alerts");
    else if(await Notification.requestPermission()==="granted")localStorage.setItem("ks.school.alerts","on");
    control.textContent=caption();
  }});
  return control;
}

export function campusProblem(app,p){
  const rules=app.state.config?.features?.campus_grades?.[p.school_id];
  if(!rules||!p.grade||p.grade>=rules.min&&p.grade<=rules.max)return "";
  return "For "+p.alias+" ("+gradeLabel(p.grade)+"), choose "+rules.choices.join(" or ")+" in the School menu, or correct the class.";
}

export function scanLabel(info){
  const labels={choose:"Choose the campus for this class",waiting:"Queued",checking:"Checking public pages",partial:"Partial coverage",scanned:"Scan finished",failed:"Could not check this website",stale:"Last scan expired"};
  return [labels[info?.status]||"Checking scan status",info?.at?formatStamp(info.at):""].filter(Boolean).join(" · ");
}

function card(app,p,info,date,activity,open){
  if(info.status==="choose"){
    const pick=el("section",{class:"grounded-status"},el("strong",{text:p.alias+" / "+gradeLabel(p.grade)+" / Choose the campus"}),
      el("p",{text:"Which campus does "+p.alias+" attend? Select it to update this profile and check its notices."}));
    for(const choice of info.choices){
      pick.append(button(choice.name,{variant:"secondary",size:"small",onClick:()=>{
        if(!pick.isConnected)return;
        app.setProfiles(app.state.profiles.map(row=>row.id===p.id?{...row,school_id:choice.id}:row));
      }}));
    }
    return pick;
  }
  const state={waiting:"Queued",checking:"Checking public pages",partial:"Partial coverage",scanned:"Scan finished",failed:"Could not check this website",stale:"Last scan expired"};
  const body=el("section",{class:"grounded-status"},
    el("strong",{text:p.alias+" / "+gradeLabel(p.grade)+" / "}),source(info.name,info.home),
    el("p",{class:"small muted",text:[scanLabel(info),info.documents?info.documents+" documents":"",info.ocr?info.ocr+" read by OCR":"",info.ergo?info.ergo+" checked with Ergo":""].filter(Boolean).join(" · ")}));
  if(info.authority&&info.authority!=="finished")body.append(el("p",{class:"small muted",text:"Delhi education authority · "+(state[info.authority]||info.authority)}));
  if(info.progress)body.append(el("p",{class:"small",text:info.progress}));
  if(info.issues.length&&["partial","failed"].includes(info.status))
    body.append(el("p",{class:"small",text:info.issues[0]+(info.issues.length>1?" · See scan details for more.":"")}));
  const events=info.events.filter(e=>e.grade===p.grade&&(activity!=="exam"||["exam","cancelled"].includes(e.kind)));
  const current=events.filter(e=>e.day===date);
  if(!current.length&&!["waiting","checking","stale","failed"].includes(info.status))body.append(el("p",{text:"No checked "+(activity==="exam"?"exam ":"")+"notice for "+formatDate(date)+" yet."}));
  function event(e){
    return el("div",{},el("strong",{text:formatDate(e.day)+" / "+(e.conflict?"Conflicting notices. Contact the school.":e.title)}),
      el("p",{text:e.quote}),source(e.method+" · Read original",e.url),e.correction?el("p",{},source("Read correction",e.correction)):null);
  }
  current.forEach(e=>body.append(event(e)));
  if(info.hours?.length)body.append(el("details",{open:open["Usual"]},el("summary",{text:"Usual hours by season"}),
    ...info.hours.map(h=>el("p",{},source(h.quote,h.url))),el("p",{class:"small muted",text:"These hours do not confirm attendance on a specific day."})));
  const next=events.filter(e=>e.day>date);
  if(next.length)body.append(el("details",{open:open["Upcoming"]},el("summary",{text:"Upcoming notices ("+next.length+")"}),next.slice(0,24).map(event)));
  const links=el("details",{open:open["Public"]},el("summary",{text:"Public sources ("+info.sources.length+") and scan details"}),
     el("p",{class:"small",text:"Scanned images, unclear exceptions and missing dates require review. Links may cover other classes."}));
  for(const text of info.issues)links.append(el("p",{class:"small muted",text}));
  for(const s of info.manual||[])if(!info.sources.some(l=>l.url===s.url))links.append(el("div",{},source(s.name+" · Check directly (unverified)",s.url)));
  for(const s of info.sources)links.append(el("div",{},source(s.kind+" · "+s.name+(s.ocr?" (OCR)":""),s.url)));
  body.append(links);
  return body;
}

export function campusPanel(app,date,activity,onUpdate){
  const profiles=app.state.profiles.slice();
  const root=el("section",{class:"campus-panel","aria-label":"School updates"});
  root.style.overflowWrap="anywhere";
  const boxes=profiles.map(()=>el("div"));
  const features=app.state.config.features;
  const mode=el("p",{class:"small muted",text:features.aws_pipeline==="unavailable"?"AWS could not be reached. Showing on-demand checks.":features.auto_ergo?"Automatic Ergo document checks are on. Charges may apply.":features.bedrock?"Automatic Ergo document checks are off. Questions may incur charges.":"Local checks only · Bedrock is off"});
  root.append(el("h2",{text:"School notices"}),mode,...boxes,
    el("p",{class:"small muted",text:features.aws_pipeline==="connected"?(features.scheduled_checks?"AWS checks registered school sources hourly.":"Scheduled checks are paused.")+(features.ocr?" Textract reads scanned files. Verify scan details against the original.":"") :features.judge_demo?"Limited on-demand checks. No background monitoring or attendance confirmation.":"Hourly checks while the launcher runs. Keep this page open for new updates. Public excerpts alone cannot confirm attendance."}));
  try{const a=alerts();if(a)root.append(a);}catch{}
  let last="";
  const requests=profiles.map(p=>({school_id:p.school_id,grade:p.grade,date,activity,mode:"live"}));
  const valid=()=>root.isConnected&&JSON.stringify(profiles)===JSON.stringify(app.state.profiles);
  async function check(){
    if(!valid())return;
    let wait=60000;
    try{
      const {updates,document_calls_used,document_call_limit}=await app.api.post("/api/public-updates",{requests});
      if(!valid())return;
      if(updates.some(u=>u&&[u.status,u.authority].some(x=>["waiting","checking"].includes(x))))wait=5000;
      if(features.auto_ergo && features.aws_pipeline==="connected")mode.textContent="Amazon Bedrock · "+document_calls_used+" of "+document_call_limit+" school document requests used today (IST).";
      else if(features.auto_ergo)mode.textContent="Automatic Ergo checks are on · "+document_calls_used+" of "+document_call_limit+" document requests used across schools this session. Charges may apply. Questions are separate.";
      const version=JSON.stringify(updates);
      if(version!==last){
        updates.forEach((u,i)=>{
          if(!u)return;
          const open=Object.fromEntries([...boxes[i].querySelectorAll("details")].map(d=>[d.firstChild.textContent.split(" ")[0],d.open]));
          boxes[i].replaceChildren(card(app,profiles[i],u,date,activity,open));
          record(app,profiles[i],u);
        });
        last=version;
        onUpdate(updates);
      }
    }catch{
      last="";
      wait=15000;
      onUpdate([]);
      boxes[0].textContent="Could not refresh school notices. Retrying shortly.";
      boxes.slice(1).forEach(b=>b.replaceChildren());
    }
    if(valid())setTimeout(check,wait);
  }
  setTimeout(check,0);
  return root;
}
