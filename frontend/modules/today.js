import {timetableButton} from "./timetable.js?v=12";
import {campusPanel,campusProblem,scanLabel} from "./campus.js?v=13";
import {familySetup} from "./family.js?v=13";
import {el,icon,button,field,gradeSelect,schoolSelect,activityControl,dateIST,nextDate,formatDate,formatStamp,gradeLabel,decisionCard,openDialog,confirmDialog,toast,busy,errorText,randomId,sourceHealth,message,chip,copyText} from "../ui.js";

function istGreeting(){
  const hour=Number(new Intl.DateTimeFormat("en-IN",{timeZone:"Asia/Kolkata",hour:"numeric",hourCycle:"h23"}).format(new Date()));
  if(hour<12)return "Good morning.";
  if(hour<17)return "Good afternoon.";
  return "Good evening.";
}

function renderFormattedAnswer(text){
  const box=el("div",{class:"ai-answer-text"});
  const blocks=String(text||"").split(/\n\s*\n/).map(s=>s.trim()).filter(Boolean);
  for(const block of blocks){
    const lines=block.split("\n").map(l=>l.trim()).filter(Boolean);
    if(lines.every(l=>/^[-•*]\s+/.test(l))){
      box.append(el("ul",{class:"ai-answer-list"},lines.map(l=>el("li",{text:l.replace(/^[-•*]\s+/,"")}))));
    }else{
      const p=el("p");
      lines.forEach((line,i)=>{if(i>0)p.append(document.createElement("br"));p.append(document.createTextNode(line));});
      box.append(p);
    }
  }
  return box;
}

export function createToday(app,root){
  const state={
    date:nextDate(dateIST()),baseDate:dateIST(),dateOffset:1,manualDate:false,activity:"regular",
    results:new Map(),errors:new Map(),checking:false,lastChecked:0,sequence:0,controller:null,
    setup:!app.state.profiles.length,editing:null,turns:[],asking:false,askController:null
  };
  let scans=[];
  let grid,checkButton,aiThread,aiInput,aiSubmit;

  function key(p,date=state.date,activity=state.activity){return [p.id,date,activity].join("|");}
  function schoolName(p){return app.state.schools.find(s=>s.id===p.school_id)?.name||"School unavailable. Update this child.";}
  function changeDate(value,manual=true,offset=1){
    if(!value)return;state.date=value;state.manualDate=manual;state.dateOffset=offset;state.baseDate=dateIST();render();if(app.state.profiles.length)checkAll();
  }

  const familyRoot=document.getElementById("view-children");
  const languageButton=()=>button(localStorage.getItem("ks-hi")==="1"?"English":"\u0939\u093f\u0902\u0926\u0940",{variant:"quiet",size:"small",onClick:()=>{
    localStorage.setItem("ks-hi",localStorage.getItem("ks-hi")==="1"?"0":"1");render();
  }});
  function parentCard(d,p){
    const card=decisionCard(d,{profile:p});
    if(!d)return card;
    const body=card.querySelector(".decision-body");
    const title=body.querySelector(".result-title"),details=body.querySelector("details");
    const verdict=card.querySelector(".ks-verdict");
    const confirmed=d.status==="confirmed";
    card.classList.add("morning-card");
    if(!confirmed&&d.plan){
      const plan=d.plan;
      verdict.remove();
      title.textContent=plan.title;
      const normal=el("p",{class:"plan-summary",text:plan.text});
      body.replaceChildren(title,normal);
      if(plan.note)body.append(el("p",{class:"plan-note",text:plan.note}));
      if(plan.sources?.length){
        const why=el("details",{class:"answer-proof"},el("summary",{text:"How this was worked out"}));
        for(const ref of plan.sources){
          const label=ref.url?.startsWith("https://")?el("a",{href:ref.url,target:"_blank",rel:"noopener noreferrer",text:ref.name}):el("strong",{text:ref.name});
          why.append(el("div",{},label,el("p",{class:"small",text:ref.text})));
        }
        body.append(why);
      }
    }else if(!confirmed){
      const titleText={conflict:"The notices disagree",conflicting:"The notices disagree",stale:"Waiting for a fresh update",pending:"Waiting for confirmation"};
      title.textContent=titleText[d.status]||"Waiting for confirmation";
      verdict.textContent=localStorage.getItem("ks-hi")==="1"?"\u0938\u094d\u0915\u0942\u0932 \u0938\u0947 \u092a\u0941\u0937\u094d\u091f\u093f \u0915\u0930\u0947\u0902":"Check with the school before leaving.";
      body.replaceChildren(title,verdict);
    }else{
      const facts=body.querySelector(".decision-facts");
      const reminder=body.querySelector(".no-time");
      const summary=body.querySelector(".result-summary");
      body.replaceChildren(verdict,title);
      if(summary.textContent!==title.textContent)body.append(summary);
      if(facts){
        facts.firstElementChild?.remove();
        for(const hint of facts.querySelectorAll(".decision-fact span:not(.label)"))hint.remove();
        if(facts.children.length)body.append(facts);
      }
      if(reminder)body.append(reminder);
    }
    if(d.bulletins?.length){
      const notes=el("div",{class:"answer-proof"},el("strong",{text:"What the school published"}));
      for(const fact of d.bulletins){
        notes.append(el("p",{text:fact.text}),el("a",{href:fact.url,target:"_blank",rel:"noopener noreferrer",text:(fact.number==="Delhi DoE"?"Delhi DoE":"Circular "+fact.number)+" · "+formatDate(fact.issued)}));
      }
      if(!confirmed)notes.append(el("p",{class:"tiny muted",text:"The notice alone cannot confirm attendance."}));
      body.append(notes);
    }
    if(d.evidence?.length){
      const evidence=details.querySelector(".evidence-list");
      details.querySelector("summary").replaceChildren(icon("book"),"View school notice");
      details.querySelector(".evidence-content").replaceChildren(evidence);
      body.append(details);
    }
    card.querySelector(".card-foot")?.lastElementChild?.remove();
    return card;
  }

  function publicStatus(item){
    if(!item||item.state==="waiting")return "Queued";
    const count=item.total==null?"":item.checked+" of "+item.total+" files";
    const time=item.at?new Date(item.at).toLocaleTimeString("en-IN",{timeZone:"Asia/Kolkata",hour:"numeric",minute:"2-digit"})+" IST":"";
    const label={checking:"Checking",failed:"Check failed",partial:"Incomplete",finished:"Scan complete"}[item.state];
    return [label,count,item.reading?"Reading scanned PDF…":"",item.ocr?item.ocr+" read by OCR":"",
      item.failed?item.failed+" failed":"",item.unreadable?item.unreadable+" unreadable":"",time].filter(Boolean).join(" · ");
  }

  function scanNotes(item){
    const notes=el("div",{class:"small muted"});
    if(item.reviewing)notes.append(el("p",{text:"Checking dates, classes and conflicts…"}));
    if(item.review_error)notes.append(el("p",{text:"Automatic review could not finish. The next scan will retry."}));
    if(item.review){
      const r=item.review;
      notes.append(el("strong",{text:"Automatic review"}),el("p",{text:r.checked+" files checked · "+r.published+" published · "+r.held+" held for review"}));
      if(r.manual)notes.append(el("p",{text:r.manual+" previously reviewed."}));
      if(r.ergo_calls)notes.append(el("p",{text:r.ergo_calls+" Bedrock document calls this session."}));
      for(const issue of item.alerts||[]){
        notes.append(el("div",{},el("a",{href:issue.url,target:"_blank",rel:"noopener noreferrer",text:"Circular "+issue.number+" · "+formatDate(issue.day)}),el("p",{text:issue.text})));
      }
    }
    if(item.ocr)notes.append(el("p",{text:"Windows read "+item.ocr+" scanned PDFs. Dates and class numbers can be misread. These files still need review."}));
    if(item.issues?.length){
      notes.append(el("strong",{text:"Files needing attention"}));
      for(const issue of item.issues){
        const link=issue.url?.startsWith("https://")?el("a",{href:issue.url,target:"_blank",rel:"noopener noreferrer",text:issue.label}):issue.label;
        notes.append(el("div",{},link," · "+issue.reason));
      }
      if(item.issues.some(x=>x.reason==="HTTP 404"))notes.append(el("p",{text:"HTTP 404 means the listed file was unavailable. The next scan will retry it."}));
    }
    return notes;
  }

  function publicOriginals(item){
    const box=el("div",{class:"answer-proof"});
    box.append(el("strong",{text:"MAMS · Recent school circulars"}),
      el("p",{class:"tiny muted",text:publicStatus(item)}));
    if(item.items?.length){
      box.append(el("p",{text:"The school listing and PDF agree on the number and date. These PDFs may concern other classes. Class and exam instructions still need review."}));
      for(const file of item.items){
        box.append(el("div",{},el("a",{href:file.url,rel:"noopener noreferrer",target:"_blank",
          text:formatDate(file.published)+" · Circular "+file.number+" (PDF)"+(file.subject?" · "+file.subject:"")})));
      }
    }else{
      box.append(el("p",{text:"No matching PDF headers yet. This does not mean the school issued no circulars."}));
    }
    box.append(el("p",{class:"tiny muted",text:"Up to 8 matches from the last 30 days. Files with duplicate references or uncertain dates are excluded."}));
    box.append(scanNotes(item));
    return box;
  }

  let feedTimer;
  function watchFeed(){
    const panel=el("details",{class:"answer-proof"});
    const heading=el("summary",{text:"Checking public notices…"});
    const body=el("div");
    panel.append(heading,body);
    let previous="";
    async function update(){
      if(!panel.isConnected)return;
      let delay=15000;
      try{
        const data=await app.api.get("/api/preview-feed");
        if(!panel.isConnected)return;
        const school=data["mams-circulars"],doe=data["delhi-doe"];
        const signature=JSON.stringify(data);
        if(signature!==previous){
          if(school.review&&previous&&!state.checking)checkAll();
          previous=signature;
          heading.textContent="MAMS · "+publicStatus(school);
          body.replaceChildren(publicOriginals(school),
            el("p",{class:"small muted",text:"Delhi Directorate of Education · "+publicStatus(doe)}),scanNotes(doe),
            el("p",{class:"tiny muted",text:"Automatic checks run hourly while this preview is open. A complete scan does not authorize attendance."}));
        }
        if([school,doe].some(x=>x.state==="checking"))delay=4000;
        else delay=60000;
      }catch{
        if(!panel.isConnected)return;
        previous="";
        heading.textContent="Public scan unavailable · Retrying";
        body.replaceChildren();
      }
      feedTimer=setTimeout(update,delay);
    }
    feedTimer=setTimeout(update,0);
    return panel;
  }

  function suggestedPrompts(){
    return ["Check my saved family for tomorrow","What about exams tomorrow?"];
  }

  function renderAiThread(){
    if(!aiThread)return;
    aiThread.replaceChildren();
    if(!state.turns.length&&!state.asking)return;
    
    for(const turn of state.turns){
      const card=el("article",{class:"ai-turn"});
      card.append(el("div",{class:"ai-question-bubble"},el("span",{class:"ai-q-label",text:"You asked"}),el("p",{text:turn.question})));
      const reply=el("div",{class:"ai-reply-body"});
      if(turn.pending){
        const activeAi=Boolean(app.state.config?.features?.bedrock);
        reply.append(el("div",{class:"ai-thinking",role:"status"},el("span",{class:"ai-pulse-dot"}),el("span",{text:activeAi?"Checking verified notices & preparing your AI answer…":"Checking schedules and notices…"})));
      }else if(turn.error){
        reply.append(message(turn.error,"error","alert"));
      }else if(turn.response){
        const r=turn.response;
        reply.append(el("div",{class:"ai-reply-meta"},chip(r.caption||(formatDate(r.date,{weekday:"short"})+" / "+(r.activity==="exam"?"Exams":"Attendance check")),"neutral","calendar")));
        if(r.decisions?.length){
          const evidenceWrap=el("details",{class:"ai-evidence-drawer"},
            el("summary",{},icon("shield"),"School details"+" ("+r.decisions.length+")"),
            el("div",{class:"ai-evidence-cards"},r.decisions.map((d,i)=>parentCard(d,{alias:r.labels?.[i]||gradeLabel(d.grade),school_name:d.school_name,grade:d.grade})))
          );
          reply.append(evidenceWrap);
        }
        if(r.decisions?.length && r.checks?.length && r.engine==="amazon_bedrock"){
          const summary=el("div",{class:"grounded-status"});
          for(const c of r.checks)summary.append(el("div",{},el("strong",{text:c.label+" "}),
            el("span",{text:c.headline+(c.start?" / "+c.start+" IST":"")})));
          reply.append(summary);
        }
        if(r.warning)reply.append(message(r.warning,"amber","shield"));
        reply.append(renderFormattedAnswer(r.answer));
        if(r.directory)reply.append(publicOriginals(r.directory));
        if(r.proof?.length){
          const sources=el("details",{class:"answer-proof"},el("summary",{text:"Evidence for this answer ("+r.proof.length+")"}));
          for(const fact of r.proof){
            const title="["+fact.id+"] "+fact.name+(fact.page?" / page "+fact.page:"");
            const head=fact.url?.startsWith("https://")?el("a",{href:fact.url,target:"_blank",rel:"noopener noreferrer",text:title}):el("strong",{text:title});
            sources.append(el("div",{},head,el("p",{text:fact.text})));
          }
          reply.append(sources);
        }
        if(r.related?.length){
          const related=el("details",{class:"answer-proof"},el("summary",{text:"Other public files awaiting review ("+r.related.length+")"}),
            el("p",{text:"These files matched keywords. Their dates and class coverage are unconfirmed. They were excluded from attendance decisions."}));
          r.related.forEach((file,i)=>{
            if(file.url?.startsWith("https://"))related.append(el("div",{},el("a",{href:file.url,target:"_blank",rel:"noopener noreferrer",text:file.name+" / file "+(i+1)})));
          });
          reply.append(related);
        }
        const origin = r.bedrock_intent ? "Amazon Bedrock · Ergo interpreted the question. School records and schedules determine the answer." : r.verification==="schedule" ? "Schedule check · Timetables, calendar dates and available notices" : r.engine==="public_schools" ? "Public school sources / class and date checks" : r.engine==="checked_circulars" ? "Checked circulars · Original evidence linked above" : r.engine==="public_index" ? "Public circular index / no Bedrock call" : r.engine==="amazon_bedrock" ? "Amazon Bedrock / answer and evidence checked"
          : r.ai_fallback ? "Local answer / Bedrock unavailable or answer failed validation"
          : "Local answer / no Bedrock call";
        reply.append(el("p",{class:"tiny muted answer-origin",text:origin}));
        if(r.fallback_reason)reply.append(el("p",{class:"tiny muted",text:r.fallback_reason}));
        if(r.references?.length){
          const links=el("div",{class:"parent-sources"});
          for(const ref of r.references){
            if(ref.url?.startsWith("https://"))links.append(el("div",{},el("a",{href:ref.url,target:"_blank",rel:"noopener noreferrer",text:ref.name})));
          }
          reply.append(links);
        }
        if(r.follow_ups?.length){
          reply.append(el("div",{class:"ai-followups"},r.follow_ups.slice(0,3).map(q=>el("button",{type:"button",class:"ai-chip ai-chip-small",text:q,onClick:()=>askQuestion(q)}))));
        }
      }
      card.append(reply);
      aiThread.append(card);
    }
  }

  async function askQuestion(rawText){
    const question=String(rawText||"").trim();
    if(!question)return;
    if(/^(?:please\s+)?(?:add|register|save)\b/i.test(question)){
      startSetup(null,question);return;
    }
    state.askController?.abort();
    const controller=new AbortController();
    state.askController=controller;
    state.turns=state.turns.filter(t=>!t.pending);
    state.asking=true;
    const turn={id:randomId(),question,pending:true,response:null,error:null};
    state.turns=[turn,...state.turns].slice(0,8);
    if(aiInput)aiInput.value="";
    if(aiSubmit)busy(aiSubmit,true,"Asking…");
    renderAiThread();
    try{
      const payload={
        question,
        mode:"live",profiles:app.state.profiles.map(p=>({alias:p.alias,school_id:p.school_id,grade:p.grade,timetable:p.timetable})),
        date:state.date,
        activity:state.activity
      };
      const data=await app.api.post("/api/ask",payload,{signal:controller.signal,timeout:115000});
      turn.pending=false;
      turn.response=data;
    }catch(e){
      if(controller.signal.aborted)return;
      turn.pending=false;
      turn.error=e.message?.includes("changed while answering")?"School information changed. Please ask again.":e.status===400?"Please include a class and a school, or choose My Children to add them.":"I couldn\u2019t check that right now. Please try again.";
    }finally{
      if(state.askController===controller){
        state.asking=false;
        if(aiSubmit)busy(aiSubmit,false);
        renderAiThread();
      }
    }
  }

  function profileForm(existing=null,dialog=false){
    const alias=el("input",{class:"input",type:"text",value:existing?.alias||"",required:true,maxlength:"32",autocomplete:"off",placeholder:"e.g., Sunshine","aria-label":"Child’s nickname or alias"});
    const school=schoolSelect(app.state.schools,existing?.school_id||"");
    if(existing&&!app.state.schools.some(s=>s.id===existing.school_id))school.prepend(el("option",{value:existing.school_id,text:"Previously saved school · update required"}));
    const grade=gradeSelect(existing?.grade??1);
    if(!existing)for(const picker of [school,grade]){
      picker.required=true;picker.prepend(el("option",{value:"",text:"Select",disabled:true}));picker.value="";
    }
    const form=el("form",{class:"form-grid"},field("Nickname or alias",alias),field("School",school),field("Class",grade));
    if(!app.state.schools.length)form.append(message("No schools are available yet. Please check directly with your school.","amber"));
    const submit=button(existing?"Save changes":"Add to my morning",{type:"submit",icon:existing?"check":"plus",disabled:!app.state.schools.length});
    const actions=el("div",{class:"button-row"});
    if(dialog)actions.append(button("Cancel",{variant:"secondary",onClick:()=>document.getElementById("app-dialog").close()}));
    actions.append(submit);form.append(actions);
    form.append(el("div",{class:"privacy-note"},icon("lock"),el("span",{text:"Use a nickname. Family questions send it to the server with the school, class, date and activity."})));
    form.addEventListener("submit",event=>{
      event.preventDefault();if(!form.reportValidity())return;
      const name=alias.value.trim();
      if(!name){alias.setCustomValidity("Enter a nickname or alias.");alias.reportValidity();return;}
      alias.setCustomValidity("");
      if(app.state.profiles.some(x=>x.id!==existing?.id&&x.alias.toLowerCase()===name.toLowerCase())){toast("Use a unique nickname.","error");return;}
      if(!existing&&app.state.profiles.length>=6){toast("You can save up to six child profiles on this device.","error");return;}
      const p={id:existing?.id||randomId(),alias:name,school_id:school.value,grade:Number(grade.value)};
      const issue=campusProblem(app,p);
      if(issue){toast(issue,"error");return;}
      const profiles=existing?app.state.profiles.map(x=>x.id===existing.id?p:x):[...app.state.profiles,p];
      if(dialog)document.getElementById("app-dialog").close();
      app.setProfiles(profiles);toast(existing?"Your local profile has been updated.":"Added to your morning. Checking the notices now.");
    });
    alias.addEventListener("input",()=>alias.setCustomValidity(""));
    return form;
  }
  function startSetup(existing=null,text=""){
    if(!existing&&app.state.profiles.length>=6){toast("You can save up to six children.","error");return;}
    state.editing=existing;state.composing=true;
    if(app.state.route!=="children")app.navigate("children");else renderChildren();
    const box=familyRoot.querySelector(".family-message");
    box?.focus();
    if(text&&box){box.value=text;box.form.requestSubmit();}
  }
  function addProfile(){startSetup();}
  function editProfile(p){startSetup(p);}
  function exitSetup(){
    state.composing=false;state.editing=null;
    if(app.state.route==="children"&&app.state.profiles.length){renderChildren();return;}
    state.setup=false;render();if(app.state.route!=="today")app.navigate("today");
    aiInput?.focus();
  }
  async function removeProfile(p){
    if(await confirmDialog("Remove this child?","Remove "+p.alias+" from this browser? You can manage alerts separately in Updates.","Remove profile",true)){
      app.setProfiles(app.state.profiles.filter(x=>x.id!==p.id));
      toast("Child removed from this browser.");
    }
  }
  function renderChildren(){
    const saved=app.state.profiles;
    familyRoot.replaceChildren();
    if(state.composing||!saved.length){
      familyRoot.append(familySetup(app,{manual:profileForm(state.editing),editing:state.editing,hindi:localStorage.getItem("ks-hi")==="1",exit:exitSetup}));
      return;
    }
    const head=el("div",{class:"family-title"},el("div",{},el("div",{class:"eyebrow",text:"Your family"}),el("h1",{text:"My Children"})),
      saved.length<6?button("Add a child",{icon:"plus",onClick:addProfile}):null);
    familyRoot.append(head,el("p",{class:"family-copy",text:"Use a nickname for each child. These profiles are saved in this browser."}));
    for(const p of saved){
      familyRoot.append(el("article",{class:"profile-head child-entry"},
        el("div",{class:"avatar",text:p.alias.slice(0,1).toUpperCase()}),
        el("div",{class:"profile-info"},el("h3",{text:p.alias}),el("p",{text:gradeLabel(p.grade)+" \u00b7 "+schoolName(p)}),timetableButton(app,p)),profileActions(p)));
    }
    familyRoot.append(button("See school updates",{variant:"secondary",icon:"arrow",onClick:()=>app.navigate("today")}));
  }
  function profileActions(p){
    return el("div",{class:"profile-actions"},
      button("",{variant:"quiet",size:"icon",icon:"edit","aria-label":"Edit "+p.alias,onClick:()=>editProfile(p)}),
      button("",{variant:"quiet",size:"icon",icon:"trash","aria-label":"Remove "+p.alias,onClick:()=>removeProfile(p)}));
  }
  function renderError(p,error,previous){
    const card=el("article",{class:"decision-card"},el("div",{class:"profile-head"},el("div",{class:"avatar","aria-hidden":"true",text:p.alias.slice(0,1).toUpperCase()}),el("div",{class:"profile-info"},el("h3",{text:p.alias}),el("p",{text:schoolName(p)+" · "+gradeLabel(p.grade)}))));
    const body=el("div",{class:"decision-body"},el("div",{class:"decision-status-line amber"},icon("wifi"),"Unable to verify this check"),el("h3",{class:"result-title",text:"Let’s check that again."}),el("p",{class:"result-summary",text:"Please check your connection and try again."}),el("div",{class:"button-row spacer-top"},button("Retry check",{variant:"secondary",icon:"refresh",size:"small",onClick:()=>checkAll()})));
    if(previous)body.append(el("details",{class:"evidence-details"},el("summary",{},icon("history"),"Previous answer · "+formatStamp(previous.checked_at)),el("div",{class:"evidence-content"},message("This is the last saved answer from this page visit. It has not been confirmed again.","amber"),decisionCard(previous))));
    card.append(body);return card;
  }
  function renderCards(){
    if(!grid)return;grid.replaceChildren();
    const profiles=app.state.profiles;
    if(!profiles.length){
      grid.className="";
      if(!state.setup)grid.append(button("Set up my family",{icon:"sparkles",onClick:()=>{state.setup=true;render();}}));
      return;
    }
    grid.className="children-grid";
    for(const p of profiles){
      const d=state.results.get(key(p)),error=state.errors.get(key(p)),display={...p,school_name:schoolName(p)};
      if(error){grid.append(renderError(display,error,d));continue;}
      if(!d&&!state.checking){
        const card=el("article",{class:"decision-card"},el("div",{class:"profile-head"},el("div",{class:"avatar",text:p.alias.slice(0,1).toUpperCase()}),el("div",{class:"profile-info"},el("h3",{text:p.alias}),el("p",{text:schoolName(p)+" · "+gradeLabel(p.grade)}))),el("div",{class:"decision-body"},el("h3",{class:"result-title",text:"Ready when you are."}),el("p",{class:"result-summary",text:"Check the reviewed notices for this date and activity."}),button("Check notices",{variant:"secondary",size:"small",icon:"search",onClick:()=>checkAll()})));
        grid.append(card);continue;
      }
      const card=parentCard(d,display);
      if(d&&campusProblem(app,p)){
        card.querySelector(".result-title").textContent="Choose the school campus";
        card.querySelector(".ks-verdict").textContent="Select the campus in School notices below.";
      }
      if(!campusProblem(app,p))card.querySelector(".decision-body")?.append(timetableButton(app,p));
      if(!d?.plan&&d?.mode==="live" && d.school_id==="mams-delhi" && d.activity==="regular" &&
          d.status!=="confirmed" && d.coverage?.sources?.some(s=>s.id==="mams-circulars"&&s.url==="https://agrasenschool.com/e_circular.php")){
        const contact=el("details",{class:"parent-sources mams-reference"},
          el("summary",{text:"Usual school hours and contact"}),
          el("p",{text:"The school lists "+(d.grade>0?"7:50 am to 2:05 pm for Classes 1 to 12.":"8:30 am to 12:30 pm for PS and PP.")+" These are general hours. Confirm whether this date is a school day before travelling."}),
          el("a",{href:"https://agrasenschool.com/contact_details.php",target:"_blank",rel:"noopener noreferrer",text:"School contact page"}),
          el("span",{text:"Hours checked 19 Dec 2026. Call 011-40453808."}));
        card.querySelector(".decision-body")?.append(contact);
      }
      if(d?.mode==="live"&&d.coverage?.status!=="fresh"){
        const info=el("div",{class:"parent-sources"},el("strong",{text:"Check the original notices"}));
        for(const src of d.coverage?.sources||[]){
          if(!src.url?.startsWith("https://"))continue;
          const campus=app.state.config?.features?.campus_grades?.[p.school_id]&&src.id==="public-"+p.school_id;
          const scan=scans[app.state.profiles.indexOf(p)];
          const label=campus?scanLabel(scan):src.status==="error"?"Check failed":src.issue==="source_unconfigured"?"Not set up":src.pending_review?"Awaiting review":src.fresh?"Up to date":"Not verified";
          info.append(el("div",{},el("a",{href:src.url,target:"_blank",rel:"noopener noreferrer",text:src.name}),
            el("span",{text:label+(!campus&&src.last_success_at?" / Last success "+formatStamp(src.last_success_at):"")})));
        }
        if(info.children.length>1)card.querySelector(".decision-body")?.append(info);
      }
      if(state.checking&&d)card.querySelector(".decision-body").prepend(el("div",{class:"tiny muted",role:"status"},"Refreshing this answer…"));
      if(d && app.state.inbox.some(n=>n.read===false && n.school_id===d.school_id && n.grade===d.grade && n.date===d.date && n.activity===d.activity))
        card.prepend(message(localStorage.getItem("ks-hi")==="1"?"निर्देश बदले हैं। अपडेट देखें।":"Instructions changed. See Updates for details.","amber","bell"));
      grid.append(card);
    }
  }

  function render(){
    clearTimeout(feedTimer);
    root.replaceChildren();
    const hindi=localStorage.getItem("ks-hi")==="1";
    const hasChildren=!!app.state.profiles.length;
    root.setAttribute("aria-labelledby",state.setup?"family-heading":"today-heading");
    if(state.setup){
      grid=null;checkButton=null;
      root.append(familySetup(app,{manual:profileForm(),hindi,exit:exitSetup}));
      root.append(el("div",{class:"setup-foot"},icon("lock"),el("span",{text:"Profiles stay in this browser. You can change them in My Children."}),languageButton()));
      return;
    }
    aiInput=el("input",{
      type:"text",class:"ai-input",maxlength:"400",autocomplete:"off",
      placeholder:hasChildren?"Ask about classes, exams or timings":"Does Class 4 at MAMS have school tomorrow?",
      "aria-label":"Ask Kal Subah about school tomorrow"
    });
    aiSubmit=button(hindi?"पूछें":"Ask",{type:"submit",icon:"send",class:"button ai-send-button"});
    const askForm=el("form",{class:"ai-composer"},icon("sparkles","ai-input-icon"),aiInput,aiSubmit);
    askForm.addEventListener("submit",e=>{e.preventDefault();askQuestion(aiInput.value);});

    const promptChips=el("div",{class:"ai-chips",role:"group","aria-label":"Suggested questions"},
      suggestedPrompts().map(q=>el("button",{type:"button",class:"ai-chip",text:q,onClick:()=>askQuestion(q)}))
    );

    const aiStage=el("section",{class:"ai-stage parent-ask","aria-label":"Ask about school"},
      el("div",{class:"ai-stage-top"},el("div",{class:"eyebrow"},icon("sparkles"),"Ask Kal Subah"),languageButton()),
      hasChildren?null:el("h1",{id:"today-heading",text:"What\u2019s happening at school?"}),
      askForm,app.state.config?.features?.bedrock?el("p",{class:"tiny muted",text:"Some questions or public documents may go to Amazon Bedrock. Leave out personal details. Usage charges may apply."}):null,hasChildren?promptChips:el("p",{class:"small muted",text:"Include a school and class. Leave out full names and contact details."})
    );

    aiThread=el("div",{class:"ai-thread","aria-live":"polite"});
    renderAiThread();


    const date=el("input",{type:"date",class:"input",value:state.date,required:true,"aria-label":"Date to check",onChange:()=>{if(date.value)changeDate(date.value);}});
    const dateActions=el("div",{class:"segmented",role:"group","aria-label":"Day to check"},el("button",{type:"button",text:"Today","aria-pressed":String(state.date===dateIST()),onClick:()=>changeDate(dateIST(),false,0)}),el("button",{type:"button",text:"Tomorrow","aria-pressed":String(state.date===nextDate(dateIST())),onClick:()=>changeDate(nextDate(dateIST()),false,1)}));
    const activity=activityControl(state.activity,value=>{state.activity=value;render();if(app.state.profiles.length)checkAll();});
    checkButton=button("Check notices",{icon:"refresh",disabled:!app.state.profiles.length,onClick:()=>checkAll()});
    const toolbar=el("div",{class:"toolbar parent-day-controls"},field("Planning for",dateActions),checkButton);
    const options=el("details",{class:"parent-options",open:state.manualDate||state.activity==="exam"},el("summary",{},icon("calendar"),"Another date or an exam?"),el("div",{class:"parent-options-content"},field("Choose a date",date),field("What’s on the day?",activity)));
    if(state.checking)busy(checkButton,true,"Checking…");
    const when=state.manualDate?formatDate(state.date,{weekday:"long"}):state.dateOffset?"Tomorrow":"Today";
    const header=el("div",{class:"family-title morning-title"},el("div",{},
      el("div",{class:"eyebrow"},icon("sun"),istGreeting()),
      el("h1",{id:"today-heading"},state.activity==="exam"?"Exams ":"School ",el("em",{text:state.manualDate?"on "+when:when.toLowerCase()})),
      state.manualDate?null:el("p",{class:"muted",text:formatDate(state.date,{weekday:"long"})})));
    grid=el("div",{id:"children-cards","aria-live":"polite","aria-busy":String(state.checking)});
    if(hasChildren){
      root.append(header,toolbar,options,grid);
      if(app.state.config?.features?.preview_feed&&app.state.profiles.some(p=>p.school_id==="mams-delhi"))root.append(watchFeed());
      if(app.state.config?.features?.multi_school)root.append(campusPanel(app,state.date,state.activity,updates=>{
        const finished=updates.some((u,i)=>u&&["partial","scanned"].includes(u.status)&&scans[i]&&u.at!==scans[i].at);
        scans=updates;renderCards();
        if(finished&&!state.checking)checkAll();
      }));
      root.append(aiStage,aiThread);
    }
    else root.append(aiStage,aiThread,grid);
    renderCards();
  }

  async function checkAll(){
    const profiles=[...app.state.profiles];if(!profiles.length)return;
    const date=state.date,activity=state.activity;
    const seq=++state.sequence;state.controller?.abort();state.controller=new AbortController();state.checking=true;
    profiles.forEach(p=>state.errors.delete(key(p,date,activity)));
    if(checkButton)busy(checkButton,true,"Checking…");if(grid)grid.setAttribute("aria-busy","true");renderCards();
    try{
      const data=await app.api.post("/api/compare",{requests:profiles.map(p=>({school_id:p.school_id,grade:p.grade,date,activity,mode:"live",timetable:p.timetable}))},{signal:state.controller.signal});
      if(seq!==state.sequence)return;
      const decisions=data.decisions||[];if(decisions.length!==profiles.length)throw new Error("The server returned an incomplete set of checks. Please try again.");
      decisions.forEach((d,i)=>{state.results.set(key(profiles[i],date,activity),d);app.recordDecision(profiles[i],d);});
      state.lastChecked=Date.now();app.connection();

    }catch(e){
      if(seq!==state.sequence)return;
      profiles.forEach(p=>state.errors.set(key(p,date,activity),e));
      if(e.status===0)app.connection(e);else toast(errorText(e),"error");
    }finally{
      if(seq===state.sequence){state.checking=false;if(checkButton){busy(checkButton,false);checkButton.disabled=!app.state.profiles.length;}if(grid)grid.setAttribute("aria-busy","false");renderCards();}
    }
  }
  function activate(){
    if(!state.manualDate&&state.baseDate!==dateIST()){state.lastChecked=0;state.date=nextDate(dateIST(),state.dateOffset);state.baseDate=dateIST();render();}
    if(app.state.profiles.length&&(!state.lastChecked||Date.now()-state.lastChecked>60000))checkAll();
  }
  app.on("profiles",()=>{
    scans=[];
    const saving=state.composing&&app.state.route==="children";
    state.setup=!app.state.profiles.length;state.editing=null;state.composing=false;state.lastChecked=0;
    state.askController?.abort();state.asking=false;state.turns=[];
    state.results.clear();state.errors.clear();state.controller?.abort();state.sequence++;state.checking=false;
    render();
    if(saving)app.navigate("today");
    else if(app.state.route==="children")renderChildren();
    else if(app.state.route==="today")checkAll();});
  app.on("route",route=>{
    if(route!=="children"){familyRoot.replaceChildren();state.composing=false;state.editing=null;}
    if(route!=="today"&&state.setup)root.replaceChildren();
    if(route==="today"&&!root.childElementCount)render();
  });
  app.on("schools",()=>{render();});
  render();
  return {children:{activate:renderChildren},activate,onVisible:activate,poll(){if(!state.checking&&app.state.profiles.length){if(!state.manualDate&&state.baseDate!==dateIST())activate();else checkAll();}},checkAll};
}