import {downloadCollectedOriginal} from "../api.js";
import {el,icon,button,field,chip,pageHeading,message,emptyState,loading,busy,toast,errorText,formatStamp,externalLink,sourceHealth,copyText,confirmDialog,safeUrl,tabKeydown} from "../ui.js";
import {createGuidedReview,guidedDraft,renderNoticeSummary} from "./guided-review.js";

const clone=value=>JSON.parse(JSON.stringify(value));
const json=value=>JSON.stringify(value,null,2);
const parse=text=>{const value=JSON.parse(text);if(!value||Array.isArray(value)||typeof value!=="object")throw new Error("The editor must contain one JSON object.");return value;};
const statusLabels={pending:"Awaiting review",approved:"Approved",rejected:"Rejected",needs_ocr:"Needs transcription",processing_ocr:"OCR processing",error:"Processing error",failed:"Processing failed"};
const statusTone=status=>status==="approved"?"green":["error","failed","rejected"].includes(status)?"red":["pending","needs_ocr","processing_ocr"].includes(status)?"amber":"neutral";

export function createReviewer(app,root){
  const state={tab:app.state.reviewTab||"documents",documents:[],sources:[],schools:[],notices:[],readiness:null,audit:[],loaded:false,loading:false,auditLoaded:false,error:null,notice:null,docId:null,docDrafts:new Map(),sourceId:null,sourceDrafts:new Map(),schoolId:null,schoolDrafts:new Map(),pending:new Set()};
  let contentHost,alertHost,refreshButton,jobHost;
  const allowed=()=>app.auth.user.authenticated&&app.auth.user.reviewer;
  function setError(e){state.error=errorText(e);toast(state.error,"error");if(e.status===0)app.connection(e);renderAlerts();}
  function renderAlerts(){
    if(!alertHost)return;alertHost.replaceChildren();
    if(state.error)alertHost.append(message(state.error,"error"));
    if(state.notice)alertHost.append(message(state.notice,"success"));
  }
  function progress(text){if(jobHost){jobHost.replaceChildren(message(text,"","clock"));jobHost.hidden=!text;}}
  async function action(key,b,fn){
    if(state.pending.has(key))return;
    state.pending.add(key);state.error=null;state.notice=null;if(b)busy(b,true,"Working…");renderAlerts();
    try{await fn();}
    catch(e){setError(e);}
    finally{state.pending.delete(key);if(b?.isConnected)busy(b,false);else if(app.state.route==="reviewer")render();}
  }
  async function job(response,label){
    progress(label+" · queued for processing");
    try{return await app.waitForJob(response,status=>progress(label+" · "+status.replaceAll("_"," ")),330000);}
    finally{progress("");}
  }
  function setTab(tab){
    state.tab=tab;app.state.reviewTab=tab;render();
    if(tab==="audit")loadAudit();
  }
  function header(){
    refreshButton=button("Refresh desk",{variant:"secondary",icon:"refresh",onClick:()=>state.tab==="audit"?loadAudit():loadAll()});
    return pageHeading("reviewer-heading","A HUMAN CHECK BEFORE A LIVE ANSWER","The reviewer desk.","Collect an original, check its scope, and approve only what the evidence says. AI can draft; it cannot publish.",refreshButton);
  }
  function render(){
    root.replaceChildren(header());
    if(!allowed()){
      if(app.auth.mode==="public"){
        root.append(emptyState("Reviewer desk is locked on public deployments.","Parents can check school notices without signing in. Reviewer tools are available locally or when AWS Cognito is configured.",[button("Back to Ask & Today",{icon:"sparkles",onClick:()=>app.navigate("today")})],"shield"));
        return;
      }
      const u=app.auth.user;
      root.append(emptyState(u.authenticated?"Reviewer access is required.":"Sign in to review notices.",u.authenticated?"This account can follow school updates. A Cognito administrator can add it to the reviewers group when appropriate.":"The reviewer desk changes which notices can inform live decisions. Sign in with an account in the reviewers group.",[button(u.authenticated?"Back to my morning":"Sign in",{icon:u.authenticated?"sun":"user",onClick:()=>u.authenticated?app.navigate("today"):app.auth.signIn("reviewer").catch(setError)})],"shield"));
      return;
    }
    root.append(message(app.auth.user.local?"Local reviewer mode. Actions update this development server’s live dataset.":"Reviewed records stay in the audit trail. Reopen an interpretation to correct a review; use a source relationship only when the issuer publishes one.","reviewer-note","shield"));
    const tabs=el("div",{class:"tabbar",role:"tablist","aria-label":"Reviewer workspace",onKeydown:tabKeydown});
    for(const [key,label] of [["documents","Documents"],["sources","Sources"],["schools","Schools"],["audit","Audit trail"]]){
      tabs.append(el("button",{type:"button",id:"reviewer-tab-"+key,role:"tab",tabindex:state.tab===key?"0":"-1","aria-controls":"reviewer-panel","aria-selected":String(state.tab===key),text:label,onClick:()=>setTab(key)}));
    }
    alertHost=el("div",{class:"review-alerts","aria-live":"polite"});jobHost=el("div",{class:"spacer-top",hidden:true});
    contentHost=el("div",{id:"reviewer-panel",role:"tabpanel","aria-labelledby":"reviewer-tab-"+state.tab});root.append(tabs,alertHost,jobHost,contentHost);renderAlerts();
    if(state.loading&&!state.loaded){contentHost.append(loading("Opening the reviewer desk…"));return;}
    if(state.tab==="documents")renderDocuments();
    if(state.tab==="sources")renderSources();
    if(state.tab==="schools")renderSchools();
    if(state.tab==="audit")renderAudit();
  }
  async function loadAll({pickUrl=null,reloadDocument=null,reloadSource=null,reloadSchool=null}={}){
    if(!allowed())return;state.loading=true;state.error=null;if(refreshButton)busy(refreshButton,true,"Refreshing…");
    if(!state.loaded)render();
    const results=await Promise.allSettled([app.api.get("/api/admin/documents",{private:true}),app.api.get("/api/admin/sources",{private:true}),app.api.get("/api/schools"),app.api.get("/api/notices"),app.api.get("/api/readiness")]);
    if(results[0].status==="fulfilled")state.documents=results[0].value.documents||[];else state.error=errorText(results[0].reason);
    if(results[1].status==="fulfilled"){state.sources=results[1].value.sources||[];app.state.sources=state.sources;app.emit("sources",state.sources);}else state.error=errorText(results[1].reason);
    if(results[2].status==="fulfilled"){state.schools=results[2].value.schools||[];app.state.schools=state.schools;app.emit("schools",state.schools);}else state.error=errorText(results[2].reason);
    if(results[3].status==="fulfilled")state.notices=results[3].value.notices||[];else state.error=errorText(results[3].reason);
    state.readiness=results[4].status==="fulfilled"?results[4].value:null;
    if(reloadDocument)state.docDrafts.delete(reloadDocument);
    if(reloadSource)state.sourceDrafts.delete(reloadSource);
    if(reloadSchool)state.schoolDrafts.delete(reloadSchool);
    if(pickUrl){const doc=state.documents.find(d=>d.url===pickUrl);if(doc)state.docId=doc.id;}
    if(!state.docId&&state.documents.length)state.docId=state.documents[0].id;
    if(state.sourceId===null&&state.sources.length)state.sourceId=state.sources[0].id;
    if(state.schoolId===null&&state.schools.length)state.schoolId=state.schools[0].id;
    state.loading=false;state.loaded=true;render();
  }
  function evidenceTemplate(doc){return {source_id:doc.source_id,document_id:doc.id,url:doc.url,quote:"",page:1};}
  function manualNotice(doc){
    const source=state.sources.find(s=>s.id===doc.source_id);
    return {id:"notice-"+doc.id,title:doc.title||"",source_id:doc.source_id,document_id:doc.id,reference:"",issued_at:"",observed_at:doc.observed_at||doc.created_at,effective_from:"",effective_to:null,school_ids:source?.kind==="school"?[source.school_id]:[],district:source?.district||"",state:source?.state||"",review_status:"pending",rules:[],relations:[],evidence:[evidenceTemplate(doc)]};
  }
  function docDraft(id){
    if(state.docDrafts.has(id))return state.docDrafts.get(id);
    const doc=state.documents.find(d=>d.id===id);if(!doc)return null;
    const draft={document:clone(doc),text:json(doc.candidate||manualNotice(doc)),note:"",verified:false};
    state.docDrafts.set(id,draft);return draft;
  }
  function chooseDocument(id){state.docId=id;render();}
  function ingestPanel(){
    const source=el("select",{"aria-label":"Registered issuing source",required:true},state.sources.map(s=>el("option",{value:s.id,text:s.name})));
    const url=el("input",{class:"input",type:"url",required:true,maxlength:"2048",value:"",placeholder:"https://school.example/official-notice.pdf"});
    const help=el("p",{class:"field-help",text:"Only URLs on this source’s registered allowed hosts can be collected."});
    source.addEventListener("change",()=>{url.value="";});
    const submit=button("Collect original",{type:"submit",icon:"upload",disabled:!state.sources.length||state.pending.has("ingest")});
    const form=el("form",{class:"ingest-form"},field("Issuing source",source),field("Official notice URL",url),submit);
    form.addEventListener("submit",e=>{
      e.preventDefault();if(!form.reportValidity())return;
      if(!safeUrl(url.value)){toast("Enter a complete HTTP or HTTPS source URL.","error");return;}
      const target=url.value.trim();
      action("ingest",submit,async()=>{
        const r=await app.api.post("/api/admin/ingest",{source_id:source.value,url:target},{private:true});
        await job(r,"Collecting the original");state.notice="Collection finished. Check the document status before reviewing.";await loadAll({pickUrl:target});
      });
    });
    const panel=el("div",{class:"panel ingest-panel"},el("div",{class:"section-heading"},el("div",{},el("h3",{text:"Bring in an official notice"}),el("p",{text:"Collect a document using its official link, or check a connected notice page for updates."})),button("Check notice sources",{variant:"secondary",size:"small",icon:"refresh",onClick:()=>setTab("sources")})),form,help);
    if(!state.sources.length)panel.append(button("Register a source",{variant:"secondary",size:"small",icon:"plus",onClick:()=>setTab("sources")}));
    return panel;
  }
  function renderDocuments(){
    contentHost.replaceChildren(ingestPanel());
    if(state.readiness){
      const schools=(state.readiness.schools||[]).filter(s=>s.id!=="example-school");
      if(schools.length){
        const details=el("details",{class:"panel panel-pad pilot-coverage"},el("summary",{},icon("shield"),"Before families use the pilot"));
        details.append(el("p",{class:"small muted spacer-top",text:state.readiness.note||"Each school needs reviewed instructions and current source coverage."}));
        for(const school of schools){
          const label=school.coverage_status==="fresh"?"Sources checked":school.coverage_status==="stale"?"Check overdue":"Setup or review needed";
          details.append(el("div",{class:"pilot-school"},el("div",{class:"flex-between"},el("h4",{text:school.name}),chip(label,school.coverage_status==="fresh"?"green":"amber")),el("p",{class:"small muted spacer-top",text:(school.reviewed_notice_count||0)+" reviewed notices · "+(school.source_count||0)+" sources"}),school.reasons?.length?el("ul",{class:"reason-list"},school.reasons.map(reason=>el("li",{text:reason}))):el("p",{class:"small muted spacer-top",text:"The selected date and class still need an applicable instruction."})));
        }
        details.append(button("Review source checks",{variant:"secondary",size:"small",icon:"layers",onClick:()=>setTab("sources")}));
        contentHost.append(details);
      }
    }
    if(!state.documents.length){contentHost.append(el("div",{class:"spacer-top"},emptyState("The review queue is clear.","Collect a real notice from a registered source to begin.",[],"file")));return;}
    const list=el("div",{class:"document-list","aria-label":"Collected documents"});
    for(const doc of state.documents){
      list.append(el("button",{type:"button",class:"doc-button","aria-pressed":String(doc.id===state.docId),onClick:()=>chooseDocument(doc.id)},chip(statusLabels[doc.status]||doc.status,statusTone(doc.status)),el("h4",{text:doc.title||doc.id}),el("p",{text:formatStamp(doc.created_at)})));
    }
    const side=el("aside",{class:"panel review-list-panel"},el("h3",{text:"Collected originals"}),el("p",{class:"small muted",text:state.documents.length+" documents · newest first"}),list);
    const workspace=el("div",{class:"review-workspace"});
    const draft=docDraft(state.docId);
    if(draft)renderDocumentWorkspace(workspace,draft);
    else workspace.append(emptyState("Choose an original.","Select a document to inspect its source and review a draft.",[],"file"));
    contentHost.append(el("div",{class:"reviewer-layout"},side,workspace));
  }
  function versionWarning(latest,snapshot,onReload){
    if(!latest||latest.version===snapshot.version)return null;
    return el("div",{class:"sticky-flag"},message("This record changed on the server. Your editor still holds version "+snapshot.version+". Load the latest version before submitting another review.","amber"),el("div",{class:"button-row spacer-top"},button("Load latest version",{variant:"secondary",size:"small",icon:"refresh",onClick:onReload})));
  }
  function renderDocumentWorkspace(host,draft){
    const doc=draft.document,latest=state.documents.find(d=>d.id===doc.id);
    const warning=versionWarning(latest,doc,async()=>{if(await confirmDialog("Load the latest version?","Replace this editor’s unsaved draft with the latest collected record?","Load latest")){state.docDrafts.delete(doc.id);render();}});
    if(warning)host.append(warning);
    const readOnly=["approved","rejected"].includes(doc.status)||Boolean(doc.replaced_by);
    const panel=el("div",{class:"panel review-document"},chip(statusLabels[doc.status]||doc.status,statusTone(doc.status)),el("h3",{text:doc.title||"Collected notice"}));
    const download=button("Download collected original",{variant:"secondary",size:"small",icon:"file",onClick:()=>action("download:"+doc.id,download,async()=>{await downloadCollectedOriginal(doc.id);toast("The collected original is ready to download.");})});
    const copy=button("Copy SHA-256",{variant:"quiet",size:"small",icon:"copy",disabled:!doc.sha256,onClick:()=>copyText(doc.sha256).then(()=>toast("Document fingerprint copied.")).catch(setError)});
    const isUpload=String(doc.url||"").startsWith("urn:kal-subah:upload:");
    panel.append(el("div",{class:"document-meta"},el("span",{text:"Collected "+formatStamp(doc.created_at)}),isUpload?el("span",{text:"Submitted document · original retained"}):externalLink("Open current source",doc.url)),el("div",{class:"button-row"},download));
    const record=el("details",{class:"evidence-details"},el("summary",{},icon("file"),"Document record"),el("p",{class:"tiny muted spacer-top",text:"Record version "+doc.version}),doc.sha256?el("p",{class:"tiny muted break-word spacer-top",text:"SHA-256 · "+doc.sha256}):null,el("div",{class:"button-row spacer-top"},copy));
    panel.append(record);
    if(!readOnly && app.state.config?.features?.auto_draft && doc.origin==="official_website"){
      panel.append(message(doc.candidate?"A draft is ready. Confirm each quotation and date before publishing.":"Automatic drafting is enabled. Refresh the desk to load a finished draft, or review manually.","blue"));
    }
    if(doc.automatic_review?.reason){
      panel.append(el("p",{text:"Held for review · "+doc.automatic_review.reason}));
      for(const draft of doc.automatic_review.draft||[]){
        panel.append(el("p",{text:"Unverified suggestion · "+draft.kind+" · "+draft.day+" · grades "+draft.grades.join(", ")+(draft.at?" · "+draft.at:"")}),
          el("blockquote",{text:draft.quote}));
      }
    }
    if(doc.error)panel.append(el("div",{class:"spacer-top"},message(doc.error,"error")));
    if(doc.replaced_by)panel.append(el("div",{class:"spacer-top"},message("New bytes were collected for this source. This record was replaced by "+doc.replaced_by+". Review the newer original.","amber")));
    const original=el("details",{class:"evidence-details",open:true},el("summary",{},icon("book"),"Collected text"),el("pre",{class:"original-text",text:doc.text||"No readable text is available yet. Check OCR status or supply a checked transcription below."}));
    if(doc.text_parts){
      panel.append(message("Long document. Check exceptions in the original before approving a draft. Use the section controls to read all extracted text.","blue"));
      const box=original.querySelector("pre");
      let pos=0;
      const index=el("span",{class:"small muted"});
      const prev=button("Previous section",{variant:"quiet",size:"small",onClick:()=>show(pos-1)});
      const next=button("Next section",{variant:"quiet",size:"small",onClick:()=>show(pos+1)});
      async function show(n){
        if(n<0||n>=doc.text_parts)return;
        prev.disabled=next.disabled=true;
        index.textContent="Loading section...";
        try{
          const r=await app.api.get("/api/admin/documents/"+encodeURIComponent(doc.id)+"/text/"+n,{private:true});
          if(r.hash!==doc.text_hash)throw new Error("The original changed. Refresh the desk.");
          pos=n;box.textContent=r.text;box.scrollTop=0;
          index.textContent="Section "+(pos+1)+" of "+doc.text_parts;
        }catch(e){index.textContent=errorText(e);}
        finally{prev.disabled=pos===0;next.disabled=pos===doc.text_parts-1;}
      }
      original.insertBefore(el("div",{class:"button-row"},prev,index,next),box);
      show(0);
    }
    panel.append(original);
    if(!readOnly&&(!doc.text||["needs_ocr","processing_ocr"].includes(doc.status)))panel.append(transcriptionForm(doc));
    host.append(panel);
    if(!readOnly){
      const source=state.sources.find(s=>s.id===doc.source_id);
      if(!draft.guided)draft.guided=guidedDraft(doc,source);
      const guided=createGuidedReview(app,{document:doc,source,schools:state.schools,notices:state.notices,scope:"admin",draft:draft.guided,stale:Boolean(warning),onPublished:async()=>{
        state.notice="The reviewed notice was published. Its dates, scope and source coverage determine the parent answer.";toast("Notice published.");await loadAll({reloadDocument:doc.id});
      }});
      host.append(el("div",{class:"panel editor-panel guided-default"},el("div",{class:"editor-heading"},el("div",{},el("h3",{text:"Review the notice"}),el("p",{text:"Fill in what the original says. Preview the interpretation before publishing."}))),guided));
    }
    let correction=null;
    const editorPanel=el("div",{class:"panel editor-panel"});
    const editor=el("textarea",{class:"json-editor","aria-label":"Notice candidate JSON",spellcheck:"false",value:draft.text,readOnly,rows:"18",onInput:()=>{draft.text=editor.value;}});
    const format=button("Format JSON",{variant:"secondary",size:"small",icon:"code",onClick:()=>{try{draft.text=json(parse(editor.value));editor.value=draft.text;toast("JSON syntax is valid. Evidence and scope are checked separately on approval.");}catch(e){toast("JSON error: "+errorText(e),"error");}}});
    const extract=button("Draft with Bedrock",{variant:"secondary",size:"small",icon:"wand",disabled:readOnly||doc.status!=="pending"||!doc.text||state.pending.has("extract:"+doc.id),onClick:async()=>{
      if(editor.value!==json(doc.candidate||manualNotice(doc))&&!(await confirmDialog("Replace this draft?","Bedrock will produce a new untrusted draft. Your current JSON edits will be replaced if extraction succeeds.","Create new draft")))return;
      action("extract:"+doc.id,extract,async()=>{
        const r=await app.api.post("/api/admin/documents/"+encodeURIComponent(doc.id)+"/extract",{},{private:true});await job(r,"Creating an untrusted draft");
        state.notice="Draft created. Check every field and evidence quotation against the collected original.";await loadAll({reloadDocument:doc.id});
      });
    }});
    editorPanel.append(el("div",{class:"editor-heading"},el("div",{},el("h3",{text:readOnly?"Reviewed record":"The notice, in review"}),el("p",{text:readOnly?"This record is no longer editable.":"Strict JSON · fill every source-dependent field from the original."})),el("div",{class:"button-row"},format,extract)));
    if(!doc.candidate&&!readOnly)editorPanel.append(el("div",{class:"review-error"},message("This manual draft intentionally leaves dates, quotations and instructions empty. Fill them from the original; do not infer an exact start from “not before”.","amber")));
    editorPanel.append(editor);
    if(!readOnly){
      const addRule=button("Add rule template",{variant:"quiet",size:"small",icon:"plus",onClick:()=>{
        try{const value=parse(editor.value);if(!Array.isArray(value.rules))value.rules=[];value.rules.push({id:"rule-"+(value.rules.length+1),field:"attendance",value:"",grades:[],activities:["regular"],evidence:[evidenceTemplate(doc)]});draft.text=json(value);editor.value=draft.text;}
        catch(e){toast("Fix the JSON syntax first: "+errorText(e),"error");}
      }});
      const addRelation=button("Add withdrawal template",{variant:"quiet",size:"small",icon:"plus",onClick:()=>{
        try{const value=parse(editor.value);if(!Array.isArray(value.relations))value.relations=[];value.relations.push({kind:"withdraws",target_notice_id:"",rule_ids:[],evidence:[evidenceTemplate(doc)]});draft.text=json(value);editor.value=draft.text;}
        catch(e){toast("Fix the JSON syntax first: "+errorText(e),"error");}
      }});
      editorPanel.append(el("div",{class:"button-row spacer-top"},addRule,addRelation));
    }
    editorPanel.append(el("p",{class:"editor-caption",text:"Grade values: Nursery −2, Kindergarten −1, Classes 1–12. Activities: regular / exam. Rules may use attendance, physical_attendance, start_time, earliest_start, latest_end, exam or online. Quote the exact document and page. A relationship needs an already reviewed notice from the same issuer."}));
    if(readOnly){
      if(doc.review_note)editorPanel.append(message("Review note: "+doc.review_note));
      if(["approved","rejected"].includes(doc.status)&&!doc.replaced_by){
        const reason=el("textarea",{rows:"2",minlength:"10",maxlength:"2000",required:true,placeholder:"Explain the interpretation or review mistake that needs correction.","aria-label":"Reopen interpretation reason"});
        const reopen=button("Reopen interpretation",{type:"submit",variant:"secondary",icon:"edit",disabled:Boolean(warning)||state.pending.has("reopen:"+doc.id)});
        const form=el("form",{class:"form-grid"},message("This retracts the active interpretation and returns the collected original to review. Earlier records remain in the audit trail. It does not mean the school or authority withdrew its notice.","amber"),field("REASON FOR REOPENING",reason),reopen);
        form.addEventListener("submit",async e=>{
          e.preventDefault();if(!form.reportValidity())return;
          if(!(await confirmDialog("Reopen this interpretation?","Its current interpretation will stop informing live answers while the correction is pending. The original and earlier reviews are preserved.","Reopen interpretation")))return;
          action("reopen:"+doc.id,reopen,async()=>{
            await app.api.post("/api/admin/documents/"+encodeURIComponent(doc.id)+"/reopen",{expected_version:doc.version,review_note:reason.value.trim()},{private:true});
            state.notice="The interpretation was reopened for correction. Check and approve the new candidate before it can inform a live answer.";await loadAll({reloadDocument:doc.id});
          });
        });
        correction=el("details",{class:"panel panel-pad"},el("summary",{},icon("edit"),"Correct a previous review"),el("div",{class:"spacer-top"},form));
      }
    }else{
      const note=el("textarea",{rows:"2",minlength:"10",maxlength:"2000",required:true,placeholder:"What did you check, and why does this interpretation follow?",value:draft.note,"aria-label":"Review note",onInput:()=>{draft.note=note.value;}});
      const checked=el("input",{type:"checkbox",id:"verify-notice-"+doc.id,checked:draft.verified,onChange:()=>{draft.verified=checked.checked;}});
      const approve=button("Approve reviewed notice",{icon:"check",disabled:doc.status!=="pending"||!doc.text||state.pending.has("approve:"+doc.id)||Boolean(warning),onClick:()=>{
        if(note.value.trim().length<10){note.setCustomValidity("Add a review note of at least 10 characters.");note.reportValidity();return;}
        note.setCustomValidity("");
        if(!checked.checked){toast("Confirm you checked the original, scope, dates and quoted evidence before approving.","error");checked.focus();return;}
        let notice;try{notice=parse(editor.value);}catch(e){toast("JSON error: "+errorText(e),"error");editor.focus();return;}
        action("approve:"+doc.id,approve,async()=>{
          await app.api.post("/api/admin/documents/"+encodeURIComponent(doc.id)+"/approve",{notice,expected_version:doc.version,review_note:note.value.trim()},{private:true});
          state.notice="The notice was approved. Live checks will apply it only where its reviewed scope matches.";toast("Notice approved.");await loadAll({reloadDocument:doc.id});
        });
      }});
      const reject=button("Reject document",{variant:"danger",icon:"x",disabled:state.pending.has("reject:"+doc.id)||Boolean(warning),onClick:async()=>{
        if(note.value.trim().length<10){note.setCustomValidity("Explain the rejection in at least 10 characters.");note.reportValidity();return;}
        note.setCustomValidity("");
        if(!(await confirmDialog("Reject this document?","The document will stay in the audit trail but cannot inform live decisions. Your review note records why.","Reject document",true)))return;
        action("reject:"+doc.id,reject,async()=>{
          await app.api.post("/api/admin/documents/"+encodeURIComponent(doc.id)+"/reject",{expected_version:doc.version,review_note:note.value.trim()},{private:true});
          state.notice="The document was rejected and the review was recorded.";await loadAll({reloadDocument:doc.id});
        });
      }});
      note.addEventListener("input",()=>note.setCustomValidity(""));
      editorPanel.append(el("div",{class:"review-actions"},field("REVIEW NOTE",note),el("label",{class:"checkbox",for:checked.id},checked,el("span",{text:"I checked the collected original, school/class scope, effective dates and evidence quotations."})),el("div",{class:"button-row"},reject,approve)));
    }
    if(readOnly&&doc.candidate)host.append(el("div",{class:"panel editor-panel"},renderNoticeSummary(doc.candidate,doc.status==="approved"?"Reviewed interpretation":"Excluded interpretation")));
    host.append(el("details",{class:"advanced-review"},el("summary",{},icon("code"),"Advanced editor · JSON"),editorPanel));
    if(correction)host.append(correction);
    if(!readOnly){
      const reason=el("textarea",{rows:"2",minlength:"10",maxlength:"2000",required:true,placeholder:"Explain why this original should not inform school-day answers."});
      const exclude=button("Exclude document",{type:"submit",variant:"danger",disabled:Boolean(warning)||state.pending.has("reject:"+doc.id)});
      const form=el("form",{class:"form-grid spacer-top"},field("Reason for excluding this document",reason),exclude);
      form.addEventListener("submit",async event=>{event.preventDefault();if(!form.reportValidity())return;if(!(await confirmDialog("Exclude this document?","The original and your reason stay in the record. It will not provide an instruction for parent answers.","Exclude document",true)))return;action("reject:"+doc.id,exclude,async()=>{await app.api.post("/api/admin/documents/"+encodeURIComponent(doc.id)+"/reject",{expected_version:doc.version,review_note:reason.value.trim()},{private:true});state.notice="Document excluded with your review note.";await loadAll({reloadDocument:doc.id});});});
      host.append(el("details",{class:"panel panel-pad"},el("summary",{},icon("x"),"This document is not relevant"),form));
    }
  }
  function transcriptionForm(doc){
    const text=el("textarea",{rows:"8",minlength:"30",maxlength:"140000",required:true,spellcheck:"false",placeholder:"[Page 1]\nType the original page text here. Preserve its wording and page markers.","aria-label":"Checked transcription"});
    const note=el("textarea",{rows:"2",minlength:"10",maxlength:"2000",required:true,placeholder:"Explain how you checked this transcription.","aria-label":"Transcription review note"});
    const checked=el("input",{type:"checkbox",id:"ocr-confirm-"+doc.id,required:true});
    const submit=button("Save checked transcription",{type:"submit",variant:"secondary",icon:"check"});
    const form=el("form",{class:"form-grid"},message("Download the collected original first. Preserve page breaks as [Page 1], [Page 2], and so on. A transcription remains pending until the notice itself is reviewed.","amber"),field("TRANSCRIBED ORIGINAL",text),field("TRANSCRIPTION REVIEW NOTE",note),el("label",{class:"checkbox",for:checked.id},checked,el("span",{text:"I checked this transcription against the collected original."})),submit);
    form.addEventListener("submit",e=>{
      e.preventDefault();if(!form.reportValidity())return;
      action("transcribe:"+doc.id,submit,async()=>{
        await app.api.post("/api/admin/documents/"+encodeURIComponent(doc.id)+"/transcribe",{text:text.value,expected_version:doc.version,review_note:note.value.trim(),confirm_original_viewed:true},{private:true});
        state.notice="Checked transcription saved. Review the notice interpretation next.";await loadAll({reloadDocument:doc.id});
      });
    });
    return el("details",{class:"manual-transcription"},el("summary",{},icon("edit"),"Provide a checked manual transcription"),form);
  }
  const sourceKeys=["id","name","url","kind","school_id","district","state","allowed_hosts","link_pattern","connector_type","max_listing_pages","max_discovered_documents","lookback_days","monitor_enabled","max_age_minutes","coverage_note"];
  function sourceDraft(id){
    if(state.sourceDrafts.has(id))return state.sourceDrafts.get(id);
    const s=id==="__new__"?{id:"",name:"",url:"",kind:"school",school_id:state.schools[0]?.id||"",district:"",state:"",allowed_hosts:[],link_pattern:".pdf",connector_type:"generic",max_listing_pages:10,max_discovered_documents:100,lookback_days:90,monitor_enabled:false,max_age_minutes:120,coverage_note:"Only this registered source is monitored.",version:0}:state.sources.find(s=>s.id===id);
    if(!s)return null;
    const value=Object.fromEntries(sourceKeys.filter(k=>s[k]!==undefined).map(k=>[k,s[k]]));
    const d={record:clone(s),text:json(value)};state.sourceDrafts.set(id,d);return d;
  }
  function renderSources(){
    contentHost.replaceChildren(el("div",{class:"section-heading"},el("div",{},el("h2",{text:"The monitored boundary"}),el("p",{text:"Register exact hosts and a bounded listing. Health comes from successful checks and review."})),button("Add a source",{variant:"secondary",size:"small",icon:"plus",onClick:()=>{state.sourceId="__new__";render();}})));
    const list=el("div",{class:"document-list"});
    state.sources.forEach(s=>{
      const health=sourceHealth(s);list.append(el("button",{type:"button",class:"doc-button","aria-pressed":String(state.sourceId===s.id),onClick:()=>{state.sourceId=s.id;render();}},chip(health.label,health.tone),el("h4",{text:s.name}),el("p",{text:s.id})));
    });
    const side=el("aside",{class:"panel review-list-panel"},el("h3",{text:"Source registry"}),el("p",{class:"small muted",text:state.sources.length+" registered sources"}),list);
    const workspace=el("div",{class:"review-workspace"}),draft=sourceDraft(state.sourceId);
    if(!draft)workspace.append(emptyState("Add an official source.","Sources must point to an authority or a school in the registry.",[button("Add source",{icon:"plus",onClick:()=>{state.sourceId="__new__";render();}})],"layers"));
    else{
      const source=draft.record,latest=state.sources.find(s=>s.id===source.id),isNew=state.sourceId==="__new__";
      const warning=!isNew?versionWarning(latest,source,()=>{state.sourceDrafts.delete(state.sourceId);render();}):null;if(warning)workspace.append(warning);
      const editor=el("textarea",{class:"json-editor",rows:"18",spellcheck:"false","aria-label":"Source configuration JSON",value:draft.text,onInput:()=>{draft.text=editor.value;}});
      const save=button("Save source",{icon:"check",disabled:Boolean(warning),onClick:()=>{
        let value;try{value=parse(editor.value);}catch(e){toast("JSON error: "+errorText(e),"error");return;}
        if(!value.id){toast("Give the source a unique ID before saving.","error");return;}
        action("source-save:"+state.sourceId,save,async()=>{
          await app.api.put("/api/admin/sources/"+encodeURIComponent(value.id),{source:value,expected_version:source.version||0},{private:true});
          state.sourceId=value.id;state.sourceDrafts.delete("__new__");state.notice="Source saved. Run a complete source check, review the documents, and acknowledge the monitored coverage.";await loadAll({reloadSource:value.id});
        });
      }});
      const format=button("Format JSON",{variant:"secondary",size:"small",icon:"code",onClick:()=>{try{editor.value=json(parse(editor.value));draft.text=editor.value;}catch(e){setError(e);}}});
      const panel=el("div",{class:"panel editor-panel"},el("div",{class:"editor-heading"},el("div",{},el("h3",{text:isNew?"Register a source":source.name}),el("p",{text:isNew?"Set the exact issuer scope.":"Editing version "+source.version+". Worker health is read-only."})),format),editor,el("p",{class:"editor-caption",text:"allowed_hosts contains exact hostnames without paths or wildcards. An authority source uses school_id: null. A school source names its school. link_pattern contains literal keywords separated by |, such as .pdf|circular. Set monitor_enabled to true to opt this source into scheduled collection; it defaults to false."}),el("div",{class:"button-row spacer-top"},save));
      if(isNew)workspace.append(panel);
      else workspace.append(el("details",{class:"advanced-review"},el("summary",{},icon("settings"),"Advanced source settings"),panel));
      if(!isNew&&latest){
        const check=button("Check this source",{variant:"secondary",icon:"refresh",disabled:state.pending.has("check:"+latest.id),onClick:()=>action("check:"+latest.id,check,async()=>{
          const r=await app.api.post("/api/admin/sources/"+encodeURIComponent(latest.id)+"/check",{},{private:true});try{await job(r,"Checking source coverage");}
          catch(err){await loadAll({reloadSource:latest.id});throw err;}
          state.notice="Source check finished. Review any collected documents and the listing before acknowledging coverage.";await loadAll({reloadSource:latest.id});
        })});
        const status=el("div",{class:"panel panel-pad"},el("div",{class:"flex-between"},el("h3",{text:"Check & coverage review"}),chip(sourceHealth(latest).label,sourceHealth(latest).tone)),el("p",{class:"small muted spacer-top",text:"Last attempt: "+formatStamp(latest.last_checked_at)}),el("p",{class:"small muted",text:"Last successful fetch: "+formatStamp(latest.last_success_at)}),el("p",{class:"small muted spacer-top",text:latest.coverage_note||""}),el("div",{class:"button-row spacer-top"},check,externalLink("Open monitored listing",latest.url)));
        status.append(el("p",{class:"small muted spacer-top",text:"Recent notices are checked first. The public archive follows. Older files may be reused for up to seven days when the listing is unchanged."}));
        if(app.state.config.features?.auto_draft)status.append(message("Automatic drafting is on. New documents may use multiple paid Bedrock requests. Check the Documents tab for drafts.","blue"));
        const schedulesEnabled=app.state.config.features?.scheduled_checks===true;
        const monitor=button(latest.monitor_enabled?"Pause automatic checks":"Enable automatic checks",{variant:"secondary",size:"small",icon:latest.monitor_enabled?"pause":"refresh",disabled:!schedulesEnabled||state.pending.has("monitor:"+latest.id),onClick:()=>action("monitor:"+latest.id,monitor,async()=>{
          if(!latest.monitor_enabled&&!(await confirmDialog("Check this source automatically?", "Checks run in the background while the server is running. New documents may trigger paid AI drafts. Only reviewed notices can change a confirmed answer.","Enable checks")))return;
          await app.api.post("/api/admin/sources/"+encodeURIComponent(latest.id)+"/monitor",{enabled:!latest.monitor_enabled,expected_version:latest.version},{private:true});
          state.notice=latest.monitor_enabled?"Automatic checks were paused for this source.":"Automatic checks were enabled. Collected notices still need human review.";await loadAll({reloadSource:latest.id});
        })});
        status.append(el("div",{class:"button-row spacer-top"},monitor),el("p",{class:"field-help spacer-top",text:schedulesEnabled?(latest.monitor_enabled?(app.auth.user.local?"Automatic checks run while this server is open.":"This source is included in scheduled checks."):"This source currently uses manual checks."):"Automatic checks are off for this installation. Use Check this source until the AWS schedule is enabled."}));
        if(latest.last_error)status.append(el("div",{class:"spacer-top"},message(latest.last_error,"error")));
        const note=el("textarea",{rows:"2",required:true,minlength:"10",maxlength:"2000",placeholder:"Describe the listing you checked and the limits of this coverage.","aria-label":"Source coverage review note"});
        const checked=el("input",{type:"checkbox",id:"coverage-confirm-"+latest.id,required:true});
        const ack=button("Acknowledge checked coverage",{type:"submit",icon:"check",disabled:!latest.last_success_at||latest.status==="error"});
        const form=el("form",{class:"form-grid spacer-top"},field("COVERAGE REVIEW NOTE",note),el("label",{class:"checkbox",for:checked.id},checked,el("span",{text:"I checked the monitored listing and reviewed its relevant documents. This is a bounded coverage statement."})),ack);
        form.addEventListener("submit",e=>{
          e.preventDefault();if(!form.reportValidity())return;
          action("ack:"+latest.id,ack,async()=>{
            await app.api.post("/api/admin/sources/"+encodeURIComponent(latest.id)+"/acknowledge",{expected_version:latest.version,review_note:note.value.trim()},{private:true});state.notice="The coverage review was recorded. Pending documents still need their own review.";await loadAll({reloadSource:latest.id});
          });
        });
        status.append(el("details",{class:"evidence-details",open:Boolean(latest.coverage_review_required)},el("summary",{},icon("shield"),latest.coverage_review_required?"Coverage acknowledgement required":"Review the coverage boundary"),form));
        if(latest.known_links?.length)status.append(el("details",{class:"evidence-details"},el("summary",{},icon("layers"),"Collected listing links · "+latest.known_links.length),el("ul",{class:"reason-list"},latest.known_links.map(url=>el("li",{class:"break-word"},externalLink(url,url))))));
        if(latest.checked_pages?.length)status.append(el("details",{class:"evidence-details"},el("summary",{},icon("layers"),"Pages checked · "+latest.checked_pages.length),el("ul",{class:"reason-list source-check-pages"},latest.checked_pages.map(url=>el("li",{},externalLink(url,url))))));
        if(latest.collection_gaps?.length){
          const gaps=el("div",{class:"spacer-top"},el("h4",{text:"Unresolved downloads from the last partial check"}),
            el("p",{class:"small muted",text:"Other downloads are in Documents. Review the original listing for gaps. A matching title alone cannot verify a missing file."}));
          for(const gap of latest.collection_gaps){
            const item=el("div",{class:"spacer-top break-word"},el("strong",{text:"Document "+gap.position+" - "+gap.error}));
            if(gap.url.startsWith("https://")&&gap.url.length<1024)item.append(el("div",{},externalLink("Open original",gap.url)));
            item.append(el("div",{class:"tiny muted break-word",text:gap.url}));
            if(gap.alternate_url?.startsWith("https://")){
              item.append(el("div",{},externalLink("Read the other listing with this number and date",gap.alternate_url)),
                el("p",{class:"tiny muted",text:"The other file was collected. Its contents may differ, so coverage remains incomplete."}));
            }
            gaps.append(item);
          }
          status.append(gaps);
        }
        if(latest.collection_report){const report=latest.collection_report;status.append(el("p",{class:"tiny muted spacer-top",text:"Last complete collection: "+(report.selected_count??latest.known_links?.length??0)+" selected documents"+(report.window_start?" · discovery from "+report.window_start:"")+". Older reviewed instructions remain in the record."}));}
        workspace.prepend(status);
      }
    }
    contentHost.append(el("div",{class:"source-edit-layout"},side,workspace));
  }
  function schoolDraft(id){
    if(state.schoolDrafts.has(id))return state.schoolDrafts.get(id);
    const s=id==="__new__"?{id:"",name:"",district:"",state:"",source_ids:[],timezone:"Asia/Kolkata",version:0}:state.schools.find(s=>s.id===id);if(!s)return null;
    const value={id:s.id,name:s.name,district:s.district,state:s.state,source_ids:s.source_ids||[],timezone:"Asia/Kolkata"};
    const d={record:clone(s),text:json(value)};state.schoolDrafts.set(id,d);return d;
  }
  function renderSchools(){
    contentHost.replaceChildren(el("div",{class:"section-heading"},el("div",{},el("h2",{text:"Schools & their sources"}),el("p",{text:"Create the school, register its source, then link the source IDs here."})),button("Add a school",{variant:"secondary",size:"small",icon:"plus",onClick:()=>{state.schoolId="__new__";render();}})));
    const list=el("div",{class:"document-list"},state.schools.map(s=>el("button",{type:"button",class:"doc-button","aria-pressed":String(state.schoolId===s.id),onClick:()=>{state.schoolId=s.id;render();}},chip(s.district,"neutral"),el("h4",{text:s.name}),el("p",{text:(s.source_ids?.length||0)+" linked sources"}))));
    const side=el("aside",{class:"panel review-list-panel"},el("h3",{text:"School registry"}),el("p",{class:"small muted",text:state.schools.length+" schools"}),list);
    const workspace=el("div",{class:"review-workspace"}),draft=schoolDraft(state.schoolId);
    if(!draft)workspace.append(emptyState("Add a school to begin.","Use the official school name and its matching district/state scope.",[button("Add school",{icon:"plus",onClick:()=>{state.schoolId="__new__";render();}})],"school"));
    else{
      const s=draft.record,latest=state.schools.find(x=>x.id===s.id),isNew=state.schoolId==="__new__";
      const warning=!isNew?versionWarning(latest,s,()=>{state.schoolDrafts.delete(state.schoolId);render();}):null;if(warning)workspace.append(warning);
      const editor=el("textarea",{class:"json-editor",rows:"15",spellcheck:"false","aria-label":"School configuration JSON",value:draft.text,onInput:()=>{draft.text=editor.value;}});
      const save=button("Save school",{icon:"check",disabled:Boolean(warning),onClick:()=>{
        let school;try{school=parse(editor.value);}catch(e){setError(e);return;}
        if(!school.id){toast("Give the school a unique ID.","error");return;}
        action("school-save:"+state.schoolId,save,async()=>{
          await app.api.put("/api/admin/schools/"+encodeURIComponent(school.id),{school,expected_version:s.version||0},{private:true});state.schoolId=school.id;state.schoolDrafts.delete("__new__");state.notice="School saved. Live answers still require linked, checked sources and reviewed notices.";await loadAll({reloadSchool:school.id});
        });
      }});
      workspace.append(el("div",{class:"panel editor-panel"},el("div",{class:"editor-heading"},el("div",{},el("h3",{text:isNew?"Register a school":s.name}),el("p",{text:isNew?"Start with source_ids: [] if its source has not been registered.":"Editing version "+s.version})),button("Format JSON",{variant:"secondary",size:"small",icon:"code",onClick:()=>{try{editor.value=json(parse(editor.value));draft.text=editor.value;}catch(e){setError(e);}}})),editor,el("p",{class:"editor-caption",text:"Source IDs must belong to the same school or a matching authority. District and state are exact matching fields. All school-day dates use Asia/Kolkata."}),el("div",{class:"button-row spacer-top"},save)));
    }
    contentHost.append(el("div",{class:"source-edit-layout"},side,workspace));
  }
  function renderAudit(){
    contentHost.replaceChildren(el("div",{class:"section-heading"},el("div",{},el("h2",{text:"A record of every review"}),el("p",{text:"Source changes, transcriptions and review decisions retain their actor and time."}))));
    if(!state.auditLoaded){contentHost.append(loading("Loading the audit trail…"));return;}
    if(!state.audit.length){contentHost.append(emptyState("No reviewer actions yet.","Actions taken in this live dataset will appear here.",[],"shield"));return;}
    contentHost.append(el("div",{class:"audit-list"},state.audit.map(event=>el("article",{class:"audit-event"},icon("shield"),el("div",{},el("h3",{text:String(event.action||"Review event").replaceAll("."," · ")}),el("p",{text:formatStamp(event.at)+" · "+(event.actor||"System")}),el("details",{class:"evidence-details"},el("summary",{text:"Event details"}),el("pre",{text:json(event.details||{})})))))));
  }
  async function loadAudit(){
    if(!allowed())return;if(refreshButton)busy(refreshButton,true,"Refreshing…");
    try{const data=await app.api.get("/api/admin/audit",{private:true});state.audit=data.events||[];state.auditLoaded=true;state.error=null;}
    catch(e){setError(e);state.auditLoaded=true;}
    finally{if(refreshButton)busy(refreshButton,false);if(state.tab==="audit")renderAudit();}
  }
  render();
  return {activate(){if(app.state.reviewTab&&state.tab!==app.state.reviewTab)state.tab=app.state.reviewTab;render();if(allowed()&&!state.loaded&&!state.loading)loadAll();if(allowed()&&state.tab==="audit")loadAudit();}};
}
