import {el,icon,button,field,chip,message,busy,errorText,formatDate,dateIST,toLocalIST,gradeLabel,clockLabel,renderEvidence} from "../ui.js";

const GRADES=[-2,-1,...Array.from({length:12},(_,i)=>i+1)];
const WEEKDAYS=[[0,"Mon"],[1,"Tue"],[2,"Wed"],[3,"Thu"],[4,"Fri"],[5,"Sat"],[6,"Sun"]];
const FIELDS=[
  ["attendance","Attendance mode"],
  ["physical_attendance","Physical attendance restriction"],
  ["start_time","Exact reporting / start time"],
  ["earliest_start","Earliest permitted start"],
  ["latest_end","Latest permitted finish"],
  ["online","Online-class instruction"],
  ["exam","Exam instruction"]
];
const VALUES={
  attendance:[["physical","Attend at school"],["remote","Attend remotely"],["closed","No classes for this activity"]],
  physical_attendance:[["prohibited","Physical attendance is prohibited"]],
  online:[["scheduled","Online classes are scheduled"],["optional","Online classes are optional"],["none","No online classes"],["confirm","Confirm online arrangements"]],
  exam:[["scheduled","Exams are scheduled"],["cancelled","Exams are cancelled"],["confirm","Confirm exam arrangements"]]
};
const copy=value=>JSON.parse(JSON.stringify(value));
const integer=value=>Number.parseInt(value,10);
const dateOf=value=>value?(String(value).length===10?String(value):dateIST(new Date(value))):"";
const evidenceOf=value=>value?.evidence?.[0]||{};

export function guidedDraft(document,source){
  const n=document.candidate||{};
  const e=evidenceOf(n);
  return {
    title:n.title||document.title||"",reference:n.reference||"",issued_date:dateOf(n.issued_at),notice_type:n.notice_type||"instruction",
    issued_time:n.issued_at&&!String(n.note||"").includes("midnight is a normalized")?toLocalIST(n.issued_at).slice(11,16):"",effective_from:n.effective_from||"",effective_to:n.effective_to||"",
    school_ids:source?.kind==="authority"?[...(n.school_ids||[])]:[],
    supporting_quote:e.quote||"",supporting_page:e.page||1,
    rules:Array.isArray(n.rules)?n.rules.map(r=>({field:r.field,value:r.value,grades:[...r.grades],activities:[...r.activities],weekdays:[...(r.weekdays||[])],quote:evidenceOf(r).quote||"",page:evidenceOf(r).page||1})):[{field:"attendance",value:"",grades:[],activities:["regular"],weekdays:[],quote:"",page:1}],
    relations:(n.relations||[]).map(r=>({kind:r.kind,target_notice_id:r.target_notice_id,rule_ids:[...(r.rule_ids||[])],scope:r.rule_ids?.length?"selected":"whole",quote:evidenceOf(r).quote||"",page:evidenceOf(r).page||1})),
    review_note:""
  };
}

function valueLabel(rule){
  const labels={start_time:"Exact start",earliest_start:"Not before",latest_end:"Must end by"};
  return labels[rule.field]?labels[rule.field]+" "+clockLabel(rule.value):VALUES[rule.field]?.find(v=>v[0]===rule.value)?.[1]||rule.value;
}

export function renderNoticeSummary(notice,label="Review preview · not published"){
  const statusTone=label==="Reviewed interpretation"?"green":label==="Excluded interpretation"?"neutral":"amber";
  const host=el("div",{class:"guided-summary",tabindex:"-1"},chip(label,statusTone),el("h3",{text:notice.title}),
    el("p",{class:"small muted",text:notice.reference+" · Effective "+formatDate(notice.effective_from)+(notice.effective_to?" through "+formatDate(notice.effective_to):" until a later instruction changes it")}));
  const entries=el("div",{class:"guided-summary-entries"});
  for(const rule of notice.rules||[]){
    entries.append(el("article",{},el("h4",{text:valueLabel(rule)}),el("p",{class:"small muted",text:rule.grades.map(gradeLabel).join(", ")+" · "+rule.activities.map(x=>x==="exam"?"Exams":"Regular classes").join(" and ")+(rule.weekdays?.length?" · "+rule.weekdays.map(d=>WEEKDAYS[d]?.[1]||"").join(", "):"")}),renderEvidence(rule.evidence)));
  }
  for(const relation of notice.relations||[]){
    entries.append(el("article",{},el("h4",{text:(relation.kind==="withdraws"?"Withdraws":"Replaces")+" an earlier notice"}),el("p",{class:"small break-word",text:relation.target_notice_id+(relation.rule_ids?.length?" · Selected instructions: "+relation.rule_ids.join(", "):" · All its instructions")}),renderEvidence(relation.evidence)));
  }
  host.append(entries);
  return host;
}

/** A plain-language editor shared by the operator and school-scoped staff desk.
 * The server supplies source/document scope and validates every quoted passage.
 * No result is published merely because the editor produced a preview.
 */
export function createGuidedReview(app,{document,source,schools=[],notices=[],scope="staff",draft=null,canPublish=true,stale=false,onPublished=()=>{}}){
  draft=draft||guidedDraft(document,source);
  const host=el("div",{class:"guided-editor"});
  const form=el("form",{class:"form-grid guided-form",novalidate:""});
  let pending=false,preview=null,previewForm=null,wasPublished=false;
  const alert=el("div",{class:"guided-alert","aria-live":"polite"});
  const previewHost=el("div",{class:"guided-preview-host","aria-live":"polite"});
  const publishHost=el("div",{class:"guided-publish",hidden:true});
  const checked=el("input",{type:"checkbox"});
  const reviewNote=el("textarea",{rows:"2",minlength:"10",maxlength:"2000",value:draft.review_note||"",placeholder:"Record what you checked against the original.",onInput:()=>{draft.review_note=reviewNote.value;}});
  const publish=button("Publish reviewed notice",{icon:"check",disabled:true,onClick:publishDraft});
  const previewButton=button("Preview this interpretation",{type:"submit",icon:"eye",disabled:stale||document.status!=="pending"||!document.text});
  const editable=document.status==="pending"&&Boolean(document.text)&&!stale;
  const lockable=[];

  function updatePublish(){publish.disabled=!editable||!canPublish||!preview||!checked.checked||pending||wasPublished;}
  function invalidate(){
    if(preview){preview=null;previewForm=null;previewHost.replaceChildren(message("The draft changed. Preview it again before publishing.","amber"));}
    checked.checked=false;publishHost.hidden=true;updatePublish();
  }
  function bind(input,target,key,convert=v=>v){
    input.addEventListener("input",()=>{target[key]=convert(input.value);invalidate();});
    lockable.push(input);return input;
  }
  function selectOptions(items,value,props={}){
    return el("select",{...props,value},items.map(([v,label])=>el("option",{value:v,text:label})));
  }
  function textInput(key,props={},target=draft){return bind(el("input",{class:"input",value:target[key]??"",...props}),target,key);}
  function quoteInput(target,label){
    const quote=bind(el("textarea",{rows:"3",required:true,minlength:"8",maxlength:"1500",value:target.quote||"",placeholder:"Copy the exact sentence that supports this instruction."}),target,"quote");
    const page=bind(el("input",{class:"input",type:"number",min:"1",max:String(document.page_count||1),required:true,value:target.page||1}),target,"page",integer);
    return el("div",{class:"guided-evidence-row"},field(label,quote),field("Page",page));
  }
  function selectionChecks(items,selected,change,label){
    const group=el("div",{class:"guided-checks",role:"group","aria-label":label});
    for(const [value,name] of items){
      const input=el("input",{type:"checkbox",checked:selected.includes(value),onChange:()=>{
        const values=[...group.querySelectorAll("input:checked")].map(n=>items[integer(n.dataset.index)][0]);change(values);invalidate();
      }});
      input.dataset.index=String(items.findIndex(x=>x[0]===value));lockable.push(input);
      group.append(el("label",{class:"guided-choice"},input,el("span",{text:name})));
    }
    return group;
  }
  const endDate=textInput("effective_to",{type:"date",required:draft.notice_type==="routine"});
  const metadata=el("fieldset",{class:"guided-section"},el("legend",{text:"1. Identify the notice"}),
    el("p",{class:"small muted",text:"Use the dates printed in the original. The day you upload it is recorded separately."}),
    field("Notice title",textInput("title",{required:true,maxlength:"2000"})),
    el("div",{class:"field-row"},field("Reference / circular number",textInput("reference",{required:true,maxlength:"2000",placeholder:"For example, MAMS/2026-27/52"})),field("Issue date",textInput("issued_date",{type:"date",required:true}))),
    el("div",{class:"field-row"},field("Effective from",textInput("effective_from",{type:"date",required:true})),field("Effective through",endDate,"A regular timetable requires a term end date. For a dated announcement, leave blank only if no end is stated.")));
  if(source?.kind==="school"){
    const type=selectOptions([["instruction","Dated announcement"],["routine","Regular term timetable"]],draft.notice_type||"instruction",{required:true});
    const help=el("div",{hidden:draft.notice_type!=="routine"},message("Use a regular timetable only when the school’s original states its normal schedule. Select the actual teaching days and term dates; holidays and later announcements are checked separately."));
    type.addEventListener("change",()=>{draft.notice_type=type.value;endDate.required=type.value==="routine";help.hidden=type.value!=="routine";if(type.value==="routine")draft.rules.forEach(r=>{r.activities=["regular"];});invalidate();renderRules();});
    lockable.push(type);const kindField=field("What are you recording?",type);metadata.insertBefore(kindField,metadata.children[2]);metadata.insertBefore(help,kindField.nextSibling);
  }
  const precise=el("details",{class:"guided-details"},el("summary",{text:"An issue time is printed in the notice"}),field("Issue time · IST",textInput("issued_time",{type:"time"}),"Optional. Leave empty when the original gives only a date."));
  metadata.append(precise);
  if(source?.kind==="authority"){
    const scoped=schools.filter(s=>s.district===source.district&&s.state===source.state);
    const choices=selectionChecks(scoped.map(s=>[s.id,s.name]),draft.school_ids||[],values=>{draft.school_ids=values;},"Schools explicitly covered by the authority notice");
    metadata.append(field("Schools covered by this order",choices,"Select only supported schools whose type and location fall within the order. No school is selected automatically."));
  }else{
    const school=schools.find(s=>s.id===source?.school_id);
    metadata.append(message("School scope: "+(school?.name||source?.school_id||"Registered school")+". This review cannot publish instructions for another school."));
  }
  const supporting={quote:draft.supporting_quote||"",page:draft.supporting_page||1};
  const support=quoteInput(supporting,"Passage identifying this notice and its scope");
  support.addEventListener("input",()=>{draft.supporting_quote=supporting.quote;draft.supporting_page=supporting.page;});
  metadata.append(support);
  form.append(metadata);

  const rulesHost=el("div",{class:"guided-rule-list"});
  const addRule=button("Add an instruction",{variant:"secondary",size:"small",icon:"plus",onClick:()=>{
    draft.rules.push({field:"attendance",value:"",grades:[],activities:["regular"],weekdays:[],quote:"",page:1});invalidate();renderRules();rulesHost.lastElementChild?.querySelector("select")?.focus();
  }});
  const rulesSection=el("fieldset",{class:"guided-section"},el("legend",{text:"2. Describe each instruction"}),el("p",{class:"small muted",text:"Choose the affected classes and activity for each instruction. “Not before 9 AM” is an earliest start, not an exact reporting time."}),el("p",{class:"field-help",text:"If only physical classes are suspended, choose Physical attendance restriction. Online classes need their own instruction."}),rulesHost,addRule);
  form.append(rulesSection);
  function renderRules(){
    rulesHost.replaceChildren();
    draft.rules.forEach((r,index)=>{
      const row=el("div",{class:"guided-rule"});
      const remove=button("Remove instruction "+(index+1),{variant:"quiet",size:"small",icon:"trash",onClick:()=>{draft.rules.splice(index,1);invalidate();renderRules();addRule.focus();}});
      const type=selectOptions(FIELDS,r.field,{required:true,"aria-label":"Instruction "+(index+1)+" type"});
      const valueHost=el("div",{});
      function renderValue(){
        const times=["start_time","earliest_start","latest_end"].includes(r.field);
        const input=times?el("input",{class:"input",type:"time",required:true,value:r.value||""}):selectOptions([["","Choose the stated instruction"],...(VALUES[r.field]||[])],r.value||"",{required:true});
        bind(input,r,"value");
        valueHost.replaceChildren(field(times?"Time · IST":"Instruction",input));
      }
      type.addEventListener("change",()=>{r.field=type.value;r.value="";invalidate();renderValue();});lockable.push(type);renderValue();
      const grades=selectionChecks(GRADES.map(g=>[g,gradeLabel(g)]),r.grades,values=>{r.grades=values;},"Classes for instruction "+(index+1));
      const quick=el("div",{class:"guided-class-shortcuts"});
      for(const [name,values] of [["Nursery–5",[-2,-1,1,2,3,4,5]],["6–12",[6,7,8,9,10,11,12]],["All classes",GRADES],["Clear",[]]]){
        quick.append(button(name,{variant:"quiet",size:"small",onClick:()=>{r.grades=[...values];grades.querySelectorAll("input").forEach((input,i)=>{input.checked=values.includes(GRADES[i]);});invalidate();}}));
      }
      const routine=draft.notice_type==="routine";
      const activities=selectionChecks(routine?[["regular","Regular classes"]]:[["regular","Regular classes"],["exam","Examinations"]],r.activities,values=>{r.activities=values;},"Activities for instruction "+(index+1));
      row.append(el("div",{class:"guided-row-heading"},el("h4",{text:"Instruction "+(index+1)}),remove),el("div",{class:"field-row"},field("What does it change?",type),valueHost),field("Affected classes",el("div",{},grades,quick)),field("Applies to",activities));
      if(routine){const days=selectionChecks(WEEKDAYS,r.weekdays||[],values=>{r.weekdays=values;},"Teaching days for instruction "+(index+1));row.append(field("Teaching days",days,"Choose only the weekdays established by the original timetable."));}
      row.append(quoteInput(r,"Exact supporting passage"));
      rulesHost.append(row);
    });
    if(!draft.rules.length)rulesHost.append(message("No new instructions. Add one, or record an explicit withdrawal / replacement below."));
  }
  renderRules();

  const relationsHost=el("div",{class:"guided-rule-list"});
  const sameIssuer=notices.filter(n=>n.source_id===source?.id&&n.review_status==="approved"&&n.document_id!==document.id);
  const addRelation=button("Add withdrawal or replacement",{variant:"secondary",size:"small",icon:"plus",disabled:!sameIssuer.length,onClick:()=>{
    draft.relations.push({kind:"withdraws",target_notice_id:"",rule_ids:[],scope:"",quote:"",page:1});invalidate();relations.open=true;renderRelations();relationsHost.lastElementChild?.querySelector("select")?.focus();
  }});
  const relations=el("details",{class:"guided-section guided-relations",open:draft.relations.length>0},el("summary",{},icon("history"),"Does this change an earlier notice?"),el("p",{class:"small muted spacer-top",text:"Only an explicit withdrawal or replacement creates this relationship. A later date by itself does not cancel earlier instructions."}),relationsHost,addRelation);
  if(!sameIssuer.length)relations.append(el("p",{class:"field-help spacer-top",text:"No earlier reviewed notices from this issuer are available. Collect and review the referenced original before linking a replacement."}));
  form.append(relations);
  function renderRelations(){
    relationsHost.replaceChildren();
    draft.relations.forEach((r,index)=>{
      const kind=bind(selectOptions([["withdraws","Withdraws"],["supersedes","Replaces"]],r.kind,{required:true}),r,"kind");
      const target=selectOptions([["","Choose an earlier notice"],...sameIssuer.map(n=>[n.id,n.reference+" · "+n.title])],r.target_notice_id,{required:true});
      const relationScope=selectOptions([["","Choose the scope"],["whole","All instructions in that notice"],["selected","Only selected instructions"]],r.scope||"",{required:true});
      const rules=el("div",{});
      function renderTargetRules(){
        rules.replaceChildren();
        if(r.scope!=="selected")return;
        const targetNotice=sameIssuer.find(n=>n.id===r.target_notice_id);
        const choices=(targetNotice?.rules||[]).map(x=>[x.id,valueLabel(x)+" · "+x.grades.map(gradeLabel).join(", ")]);
        rules.append(field("Instructions changed",selectionChecks(choices,r.rule_ids,values=>{r.rule_ids=values;},"Instructions changed by relationship "+(index+1))));
      }
      target.addEventListener("change",()=>{r.target_notice_id=target.value;r.rule_ids=[];invalidate();renderTargetRules();});
      relationScope.addEventListener("change",()=>{r.scope=relationScope.value;r.rule_ids=[];invalidate();renderTargetRules();});
      lockable.push(target,relationScope);renderTargetRules();
      const remove=button("Remove relationship "+(index+1),{variant:"quiet",size:"small",icon:"trash",onClick:()=>{draft.relations.splice(index,1);invalidate();renderRelations();addRelation.focus();}});
      relationsHost.append(el("div",{class:"guided-rule"},el("div",{class:"guided-row-heading"},el("h4",{text:"Relationship "+(index+1)}),remove),field("Action stated in this notice",kind),field("Earlier notice from the same issuer",target),field("Extent of the change",relationScope),rules,quoteInput(r,"Passage explicitly stating this change")));
    });
  }
  renderRelations();

  form.append(alert,el("div",{class:"button-row"},previewButton),el("p",{class:"field-help",text:"Preview checks the draft against the preserved original. It does not publish a parent answer or mark source coverage current."}));
  form.addEventListener("submit",async event=>{
    event.preventDefault();if(pending||!editable)return;
    for(const input of form.querySelectorAll("input,select,textarea")){
      if(!input.checkValidity()){let node=input.parentElement;while(node&&node!==form){if(node.tagName==="DETAILS")node.open=true;node=node.parentElement;}}
    }
    if(!form.reportValidity())return;
    alert.replaceChildren();
    try{
      const values=formValues();validate(values);pending=true;busy(previewButton,true,"Checking draft…");updatePublish();
      const suffix=scope==="admin"?"preview-guided":"preview";
      const result=await app.api.post("/api/"+scope+"/documents/"+encodeURIComponent(document.id)+"/"+suffix,{form:values},{private:true});
      if(!result.notice)throw new Error("The server did not return a review preview. Nothing was published.");
      // A user can edit while the request is in flight. Never approve the old draft.
      if(JSON.stringify(formValues())!==JSON.stringify(values)){preview=null;previewHost.replaceChildren(message("The draft changed while it was being checked. Preview the current text again.","amber"));return;}
      preview=result;previewForm=copy(values);checked.checked=false;
      previewHost.replaceChildren(renderNoticeSummary(result.notice,result.preview_label||"Review preview · not published"));
      if(result.decisions?.length)previewHost.append(message("The interpretation still needs publication and current source coverage before families can rely on it."));
      publishHost.hidden=false;previewHost.querySelector(".guided-summary")?.focus({preventScroll:true});
    }catch(error){alert.replaceChildren(message(errorText(error),"error"));}
    finally{pending=false;busy(previewButton,false);previewButton.disabled=!editable||wasPublished;updatePublish();}
  });

  function formValues(){
    const value={title:draft.title.trim(),reference:draft.reference.trim(),issued_date:draft.issued_date,notice_type:draft.notice_type||"instruction",effective_from:draft.effective_from,effective_to:draft.effective_to||null,supporting_quote:supporting.quote.trim(),supporting_page:supporting.page,
      rules:draft.rules.map(r=>({field:r.field,value:r.value,grades:[...r.grades],activities:[...r.activities],quote:r.quote.trim(),page:r.page,...(draft.notice_type==="routine"?{weekdays:[...(r.weekdays||[])]}:{})})),
      relations:draft.relations.map(r=>({kind:r.kind,target_notice_id:r.target_notice_id,rule_ids:[...r.rule_ids],quote:r.quote.trim(),page:r.page}))};
    if(draft.issued_time)value.issued_time=draft.issued_time;
    if(source?.kind==="authority")value.school_ids=[...(draft.school_ids||[])];
    return value;
  }
  function validate(values){
    if(source?.kind==="authority"&&!values.school_ids?.length)throw new Error("Select the supported schools explicitly covered by this authority notice.");
    if(!values.rules.length&&!values.relations.length)throw new Error("Add a supported instruction or an explicit withdrawal / replacement.");
    values.rules.forEach((r,i)=>{if(!r.grades.length||!r.activities.length)throw new Error("Choose the affected classes and activity for instruction "+(i+1)+".");});
    if(values.notice_type==="routine"){
      if(!values.effective_to)throw new Error("Record the term end date for this regular timetable.");
      values.rules.forEach((r,i)=>{if(!r.weekdays?.length)throw new Error("Choose the teaching days for instruction "+(i+1)+".");});
    }
    draft.relations.forEach((r,i)=>{if(r.scope==="selected"&&!r.rule_ids.length)throw new Error("Select the instructions changed by relationship "+(i+1)+".");});
    if(values.effective_to&&values.effective_to<values.effective_from)throw new Error("The effective end date must be on or after the start date.");
  }
  async function publishDraft(){
    if(pending||wasPublished||!editable||!canPublish||!preview||!checked.checked)return;
    if(JSON.stringify(formValues())!==JSON.stringify(previewForm)){invalidate();return;}
    if(reviewNote.value.trim().length<10){reviewNote.setCustomValidity("Describe the review in at least 10 characters.");reviewNote.reportValidity();return;}
    reviewNote.setCustomValidity("");
    const suffix=scope==="admin"?"publish-guided":"publish";
    pending=true;alert.replaceChildren();busy(publish,true,"Publishing…");previewButton.disabled=true;
    const locked=[...form.querySelectorAll("input,select,textarea,button")].map(input=>[input,input.disabled]);
    locked.forEach(([input])=>{input.disabled=true;});checked.disabled=true;reviewNote.disabled=true;
    try{
      const result=await app.api.post("/api/"+scope+"/documents/"+encodeURIComponent(document.id)+"/"+suffix,{form:previewForm,expected_version:document.version,review_note:reviewNote.value.trim(),confirm_original_viewed:true},{private:true});
      wasPublished=true;checked.disabled=true;form.querySelectorAll("input,select,textarea,button").forEach(input=>{input.disabled=true;});reviewNote.disabled=true;
      alert.replaceChildren(message("The reviewed notice was published. Parent answers still depend on its dates, scope and current source coverage.","success"));
      await onPublished(result.notice||result);
    }catch(error){
      alert.replaceChildren(message(errorText(error),"error"));
      if(error.status===409){preview=null;checked.checked=false;publishHost.hidden=true;previewHost.replaceChildren(message("This original changed on the server. Refresh the document and compare your draft before trying again.","amber"));}
    }finally{pending=false;if(!wasPublished){locked.forEach(([input,disabled])=>{input.disabled=disabled;});checked.disabled=false;reviewNote.disabled=false;}if(publish.isConnected)busy(publish,false);previewButton.disabled=!editable||wasPublished;updatePublish();}
  }
  checked.addEventListener("change",updatePublish);
  reviewNote.addEventListener("input",()=>reviewNote.setCustomValidity(""));
  publishHost.append(el("h3",{text:"3. Confirm your review"}),message("Publishing makes this interpretation available to parent answers. Check the original, affected classes, dates and every quoted passage."),field("Publication review note",reviewNote),el("label",{class:"checkbox"},checked,el("span",{text:"I checked the original document, school and class scope, dates, and exact supporting passages."})));
  if(canPublish)publishHost.append(publish);
  else publishHost.append(message("Your account can submit documents. A reviewer or a publisher authorized for this school must approve the interpretation.","amber"));
  host.append(form,previewHost,publishHost);
  if(!editable){
    form.querySelectorAll("input,select,textarea,button").forEach(input=>{input.disabled=true;});
    host.prepend(message(stale?"This document has a newer version. Reload it before continuing.":"A pending document with readable text is needed. Wait for processing or provide a checked transcription.","amber"));
  }
  return host;
}
