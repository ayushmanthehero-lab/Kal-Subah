import {downloadCollectedOriginal} from "../api.js";
import {el,icon,button,field,chip,pageHeading,message,emptyState,loading,busy,toast,errorText,formatStamp,schoolSelect,sourceHealth,copyText,confirmDialog,externalLink,tabKeydown} from "../ui.js";
import {createGuidedReview,guidedDraft,renderNoticeSummary} from "./guided-review.js";

const MAX_UPLOAD=2*1024*1024;
const labels={pending:"Needs review",approved:"Reviewed",rejected:"Excluded",needs_ocr:"Text needed",processing_ocr:"Reading scan",error:"Processing failed"};
const tone=s=>s==="approved"?"green":["rejected","error"].includes(s)?"red":"amber";
const uploaded=d=>d.origin_kind==="staff_upload"||d.collection_method==="staff_upload"||String(d.url||"").startsWith("urn:kal-subah:upload:");
const clone=value=>JSON.parse(JSON.stringify(value));

export function createSchool(app,root){
  const state={context:null,loading:false,loaded:false,schoolId:null,sourceId:null,documentId:null,documents:[],notices:[],grants:[],drafts:new Map(),tab:"notices",pending:new Set(),error:null,notice:null,job:"",loadSequence:0,file:null,url:"",grant:{account_id:"",role:"submitter",review_note:""}};
  let alertHost,jobHost,contentHost,refreshButton;
  const signedIn=()=>app.auth.user.authenticated;
  const selectedSchool=()=>state.context?.schools.find(s=>s.id===state.schoolId);
  const schoolSources=()=>state.context?.sources.filter(s=>s.kind==="school"&&s.school_id===state.schoolId)||[];
  const canPublish=()=>state.context?.can_manage_access||state.context?.permissions?.find(p=>p.school_id===state.schoolId)?.can_publish===true;

  function alerts(){
    if(alertHost){alertHost.replaceChildren();if(state.error)alertHost.append(message(state.error,"error"));if(state.notice)alertHost.append(message(state.notice,"success"));}
    if(jobHost){jobHost.replaceChildren();jobHost.hidden=!state.job;if(state.job)jobHost.append(message(state.job,"","clock"));}
  }
  function fail(error){state.error=errorText(error);if(error.status===0)app.connection(error);alerts();toast(state.error,"error");}
  async function action(key,b,fn){
    if(state.pending.has(key))return;
    state.pending.add(key);state.error=null;state.notice=null;alerts();if(b)busy(b,true,"Working…");
    try{await fn();}catch(error){fail(error);}finally{state.pending.delete(key);if(b?.isConnected)busy(b,false);}
  }
  async function waitJob(result){
    if(!result.job_id)return result.document||result;
    const began=Date.now();state.job="Collecting the original…";alerts();
    try{
      while(Date.now()-began<330000){
        const data=await app.api.get("/api/staff/jobs/"+encodeURIComponent(result.job_id),{private:true});
        const job=data.job||data;
        if(["completed","succeeded","SUCCEEDED"].includes(job.status))return job;
        if(["failed","error","FAILED"].includes(job.status))throw new Error(job.error||"Collection could not be completed. No instruction was published.");
        state.job="Collecting the original · "+String(job.status||"queued").replaceAll("_"," ");alerts();
        await new Promise(resolve=>setTimeout(resolve,1800));
      }
      throw new Error("The document is still processing. Refresh the desk shortly; it has not been approved.");
    }finally{state.job="";alerts();}
  }
  async function loadContext(){
    if(!signedIn()||state.loading)return;
    state.loading=true;state.error=null;render();
    try{
      const context=await app.api.get("/api/staff/context",{private:true});
      state.context={...context,schools:context.schools||[],sources:context.sources||[]};
      if(!state.context.schools.some(s=>s.id===state.schoolId))state.schoolId=state.context.schools[0]?.id||null;
      state.loaded=true;await loadSchool();
    }catch(error){state.error=errorText(error);state.context=null;state.loaded=false;}
    finally{state.loading=false;render();}
  }
  async function loadSchool({chooseId=null,chooseUrl=null,forgetDraft=false}={}){
    if(!state.schoolId)return;
    const sequence=++state.loadSequence,schoolId=state.schoolId;
    if(refreshButton)busy(refreshButton,true,"Refreshing…");
    const requests=[app.api.get("/api/staff/documents?school_id="+encodeURIComponent(schoolId),{private:true}),app.api.get("/api/staff/notices?school_id="+encodeURIComponent(schoolId),{private:true})];
    if(state.context?.can_manage_access)requests.push(app.api.get("/api/admin/staff?school_id="+encodeURIComponent(schoolId),{private:true}));
    const results=await Promise.allSettled(requests);
    if(sequence!==state.loadSequence)return;
    if(results[0].status==="fulfilled"){
      state.documents=results[0].value.documents||[];
      if(chooseId)state.documentId=chooseId;
      if(chooseUrl)state.documentId=state.documents.find(d=>d.url===chooseUrl)?.id||state.documentId;
      if(!state.documents.some(d=>d.id===state.documentId))state.documentId=state.documents[0]?.id||null;
      if(forgetDraft&&state.documentId)state.drafts.delete(state.documentId);
    }else{state.error=errorText(results[0].reason);state.documents=[];state.documentId=null;}
    if(results[1].status==="fulfilled")state.notices=results[1].value.notices||[];
    else{state.notices=[];state.error=errorText(results[1].reason);}
    if(results[2]?.status==="fulfilled")state.grants=results[2].value.grants||results[2].value.staff||[];
    else if(results[2]?.status==="rejected")state.error=errorText(results[2].reason);
    if(!schoolSources().some(s=>s.id===state.sourceId))state.sourceId=schoolSources()[0]?.id||null;
    render();
  }
  function setTab(tab){state.tab=tab;render();}
  function render(){
    refreshButton=button("Refresh desk",{variant:"secondary",icon:"refresh",disabled:state.loading||!signedIn(),onClick:loadContext});
    root.replaceChildren(pageHeading("school-heading","FOR AUTHORIZED SCHOOL STAFF","The school desk.","Bring in a school notice, check its meaning, and publish a reviewed instruction for the right families.",refreshButton));
    if(!signedIn()){
      if(app.auth.mode==="public"){
        root.append(emptyState("School desk is locked on public deployments.","Parents can check their family’s morning without school staff access. Staff tools are available locally or when AWS Cognito is configured.",[button("Back to Ask & Today",{icon:"sparkles",onClick:()=>app.navigate("today")})],"shield"));return;
      }
      root.append(emptyState("Sign in to use your school desk.","Parents can check their family’s morning without school staff access. Staff access is granted separately for a particular school.",[button("Sign in",{icon:"user",onClick:()=>app.auth.signIn("school").catch(fail)}),button("Back to my morning",{variant:"secondary",onClick:()=>app.navigate("today")})],"lock"));return;
    }
    alertHost=el("div",{class:"review-alerts","aria-live":"polite"});jobHost=el("div",{class:"spacer-top",hidden:true});root.append(alertHost,jobHost);alerts();
    if(state.loading&&!state.loaded){root.append(loading("Checking your school access…"));return;}
    if(!state.context){root.append(emptyState("The school desk is unavailable.","Your access could not be checked. Retry before submitting a notice.",[button("Retry",{icon:"refresh",onClick:loadContext})],"wifi"));return;}
    if(!state.context.schools.length){
      const account=state.context.account_id||"";
      root.append(emptyState("This account has no school staff access yet.","A service administrator must verify your school authorization before granting access. You can continue using the parent view.",[button("Back to my morning",{icon:"sun",onClick:()=>app.navigate("today")})],"shield"));
      if(account)root.append(el("div",{class:"panel panel-pad school-account"},el("h3",{text:"Your account reference"}),el("p",{class:"small muted spacer-top",text:"Share this reference with the service administrator when requesting access. It is not a password."}),el("div",{class:"button-row spacer-top"},el("code",{class:"break-word",text:account}),button("Copy reference",{variant:"secondary",size:"small",icon:"copy",onClick:()=>copyText(account).then(()=>toast("Account reference copied.")).catch(fail)}))));
      return;
    }
    const select=schoolSelect(state.context.schools,state.schoolId);
    select.addEventListener("change",()=>{state.schoolId=select.value;state.documentId=null;state.documents=[];state.sourceId=null;state.error=null;state.notice=null;state.file=null;state.url="";render();loadSchool();});
    root.append(el("div",{class:"toolbar school-toolbar"},field("School",select),chip(state.context.can_manage_access?"Service reviewer":canPublish()?"School publisher":"School submitter","neutral")));
    if(app.auth.user.local)root.append(message("Local development session. These actions update this computer’s dataset; they do not establish a school partnership.","amber"));
    const tabs=el("div",{class:"tabbar",role:"tablist","aria-label":"School workspace",onKeydown:tabKeydown});
    const names=[["notices","Notices"],["coverage","Coverage"]];if(state.context.can_manage_access)names.push(["access","Staff access"]);
    for(const [key,label]of names)tabs.append(el("button",{type:"button",role:"tab",id:"school-tab-"+key,tabindex:state.tab===key?"0":"-1","aria-selected":String(state.tab===key),"aria-controls":"school-panel",text:label,onClick:()=>setTab(key)}));
    contentHost=el("div",{id:"school-panel",role:"tabpanel","aria-labelledby":"school-tab-"+state.tab});root.append(tabs,contentHost);
    if(state.tab==="notices")renderNotices();
    if(state.tab==="coverage")renderCoverage();
    if(state.tab==="access"&&state.context.can_manage_access)renderAccess();
  }
  function intake(){
    const sources=schoolSources();
    if(!sources.length)return el("div",{class:"panel panel-pad"},emptyState("No school source is connected yet.","A reviewer must register the school’s source before documents can be submitted.",state.context.can_manage_access?[button("Set up a source",{variant:"secondary",onClick:()=>{app.state.reviewTab="sources";app.navigate("reviewer");}})]:[],"layers"));
    const source=el("select",{value:state.sourceId,required:true},sources.map(s=>el("option",{value:s.id,text:s.name})));
    source.addEventListener("change",()=>{state.sourceId=source.value;});
    const url=el("input",{class:"input",type:"url",required:true,maxlength:"2048",value:state.url,placeholder:"https://school.example/notice.pdf",onInput:()=>{state.url=url.value;}});
    const collect=button("Collect notice",{type:"submit",icon:"file",disabled:state.pending.has("collect")});
    const urlForm=el("form",{class:"school-url-form"},field("Official notice URL",url),collect);
    urlForm.addEventListener("submit",event=>{
      event.preventDefault();if(!urlForm.reportValidity())return;
      const target=url.value.trim(),sourceId=source.value;
      action("collect",collect,async()=>{await waitJob(await app.api.post("/api/staff/ingest",{source_id:sourceId,url:target},{private:true}));state.notice="The original was collected. Review it below before publishing.";await loadSchool({chooseUrl:target});});
    });
    const upload=el("details",{class:"school-upload"},el("summary",{},icon("upload"),"Upload a school document instead"));
    const input=el("input",{class:"input",type:"file",accept:".pdf,.txt,application/pdf,text/plain","aria-label":"School document file"});
    const chosen=el("p",{class:"small muted",text:state.file?state.file.name+" · "+Math.ceil(state.file.size/1024)+" KB":"PDF or plain text · maximum 2 MiB"});
    input.addEventListener("change",()=>{state.file=input.files?.[0]||null;chosen.textContent=state.file?state.file.name+" · "+Math.ceil(state.file.size/1024)+" KB":"PDF or plain text · maximum 2 MiB";});
    const authorized=el("input",{type:"checkbox",required:true});
    const uploadButton=button("Upload for review",{type:"submit",variant:"secondary",icon:"upload",disabled:state.pending.has("upload")});
    const uploadForm=el("form",{class:"form-grid spacer-top"},field("School document",input),chosen,el("label",{class:"checkbox"},authorized,el("span",{text:"I am authorized to submit this school document, and it contains no pupil personal details."})),uploadButton);
    uploadForm.addEventListener("submit",event=>{
      event.preventDefault();if(!uploadForm.reportValidity())return;
      const file=state.file;if(!file){fail(new Error("Choose a PDF or plain-text document."));return;}
      if(!file.size||file.size>MAX_UPLOAD){fail(new Error("Choose a nonempty document no larger than 2 MiB."));return;}
      const type=/\.pdf$/i.test(file.name)?"application/pdf":/\.txt$/i.test(file.name)?"text/plain":"";
      if(!type){fail(new Error("Only PDF and plain-text files can be submitted."));return;}
      const sourceId=source.value;
      action("upload",uploadButton,async()=>{
        const data=await fileData(file);
        const response=await app.api.post("/api/staff/uploads",{source_id:sourceId,filename:file.name,content_type:type,content_base64:data,confirm_authorized:true},{private:true,timeout:90000});
        state.file=null;state.notice="The uploaded original is awaiting review. Uploading does not confirm that the school’s notice coverage is complete.";
        await loadSchool({chooseId:response.document?.id});
      });
    });
    upload.append(uploadForm);
    return el("div",{class:"panel school-intake"},el("h3",{text:"Bring in a notice"}),el("p",{class:"small muted spacer-top",text:"Use an official website link, or submit a document you are authorized to share."}),field("Issuing school source",source),urlForm,upload);
  }
  async function fileData(file){
    return await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>{const value=String(reader.result||"");const i=value.indexOf(",");if(i<0)reject(new Error("This file could not be read."));else resolve(value.slice(i+1));};reader.onerror=()=>reject(new Error("This file could not be read. Choose it again."));reader.readAsDataURL(file);});
  }
  function renderNotices(){
    contentHost.replaceChildren(intake());
    if(!state.documents.length){contentHost.append(emptyState("No school documents to review yet.","Collect an original above. It will appear here with its publication status.",[],"file"));return;}
    const list=el("div",{class:"document-list"},state.documents.map(d=>el("button",{type:"button",class:"doc-button","aria-pressed":String(state.documentId===d.id),onClick:()=>{state.documentId=d.id;render();}},chip(labels[d.status]||d.status,tone(d.status)),el("h4",{text:d.title||d.filename||"School notice"}),el("p",{text:uploaded(d)?"Submitted document":"Collected from website"}),el("p",{text:formatStamp(d.created_at)}))));
    const aside=el("aside",{class:"panel review-list-panel"},el("h3",{text:"School notices"}),list);
    const workspace=el("div",{class:"review-workspace"});
    const latest=state.documents.find(d=>d.id===state.documentId);
    if(latest)renderDocument(workspace,latest);
    contentHost.append(el("div",{class:"reviewer-layout school-document-layout"},aside,workspace));
  }
  function renderDocument(host,latest){
    let snapshot=state.drafts.get(latest.id);
    const source=schoolSources().find(s=>s.id===latest.source_id);
    if(!snapshot){snapshot={document:clone(latest),form:guidedDraft(latest,source)};state.drafts.set(latest.id,snapshot);}
    const doc=snapshot.document,stale=latest.version!==doc.version;
    if(stale){
      const reload=button("Load latest version",{variant:"secondary",size:"small",icon:"refresh",onClick:async()=>{if(await confirmDialog("Load the latest version?","Replace this unsaved draft with the latest document record?","Load latest")){state.drafts.delete(doc.id);render();}}});
      host.append(el("div",{class:"form-grid"},message("This document changed on the server. Your current draft has been kept; reload before publishing.","amber"),reload));
    }
    const download=button("Download original",{variant:"secondary",size:"small",icon:"file",onClick:()=>action("download",download,()=>downloadCollectedOriginal(doc.id,{scope:"staff"}))});
    const original=el("div",{class:"panel review-document"},el("div",{class:"guided-row-heading"},el("h3",{text:doc.title||"School notice"}),chip(labels[latest.status]||latest.status,tone(latest.status))),el("p",{class:"small muted spacer-top",text:uploaded(doc)?"Submitted by an authorized account. This is not a website fetch or an automatic school endorsement.":"Original collected from the registered school website."}),el("div",{class:"button-row spacer-top"},download,uploaded(doc)?null:externalLink("View source",doc.url)),el("details",{class:"evidence-details",open:true},el("summary",{},icon("book"),"Read the original wording"),el("pre",{class:"original-text",text:doc.text||"The scan has no readable text yet. Wait for processing or ask a reviewer to provide a checked transcription."})));
    if(doc.error)original.append(message(doc.error,"error"));
    if(doc.replaced_by)original.append(message("A newer original replaced this document. Review the new document instead.","amber"));
    host.append(original);
    if(["approved","rejected"].includes(latest.status)){
      if(latest.candidate)host.append(el("div",{class:"panel editor-panel"},renderNoticeSummary(latest.candidate,latest.status==="approved"?"Reviewed interpretation":"Excluded interpretation")));
      if(latest.review_note)host.append(message(latest.review_note));return;
    }
    if(!source){host.append(message("This document’s source is no longer authorized for this account.","error"));return;}
    const editor=createGuidedReview(app,{document:doc,source,schools:state.context.schools,notices:state.notices,scope:"staff",draft:snapshot.form,canPublish:canPublish(),stale:stale||Boolean(doc.replaced_by),onPublished:async()=>{state.notice="The reviewed notice was published. Check Coverage to see whether parent answers can be confirmed.";await loadSchool({chooseId:doc.id,forgetDraft:true});app.refreshSources().catch(()=>{});}});
    host.append(el("div",{class:"panel editor-panel"},editor));
    if(canPublish()){
      const reason=el("textarea",{rows:"2",required:true,minlength:"10",maxlength:"2000",placeholder:"Explain why this document should not inform parent answers."});
      const reject=button("Exclude this document",{type:"submit",variant:"danger",disabled:stale||Boolean(doc.replaced_by)});
      const form=el("form",{class:"form-grid spacer-top"},field("Reason",reason),reject);
      form.addEventListener("submit",async event=>{event.preventDefault();if(!form.reportValidity())return;if(!(await confirmDialog("Exclude this document?","Its original and your reason remain in the record. It will not provide an instruction for parents.","Exclude document",true)))return;action("reject",reject,async()=>{await app.api.post("/api/staff/documents/"+encodeURIComponent(doc.id)+"/reject",{expected_version:doc.version,review_note:reason.value.trim()},{private:true});state.notice="Document excluded with your review note.";await loadSchool({chooseId:doc.id,forgetDraft:true});});});
      host.append(el("details",{class:"panel panel-pad"},el("summary",{},icon("x"),"This document should not be used"),form));
    }
  }
  function renderCoverage(){
    const sources=schoolSources();
    contentHost.replaceChildren(el("div",{class:"section-heading"},el("div",{},el("h2",{text:"Can families rely on current coverage?"}),el("p",{text:"Publishing a notice and checking the source coverage are separate steps."}))));
    for(const source of sources){
      const health=sourceHealth(source);
      contentHost.append(el("div",{class:"panel panel-pad school-coverage-card"},el("div",{class:"flex-between"},el("h3",{text:source.name}),chip(health.label,health.tone)),el("p",{class:"small muted spacer-top",text:source.coverage_note||"Only this registered source is covered."}),el("p",{class:"small muted spacer-top",text:"Last successful check: "+formatStamp(source.last_success_at)}),externalLink("Open the school’s notice page",source.url)));
    }
    contentHost.append(message("A school notice cannot prove that every relevant education-department order was checked. Parent answers also check the authority sources linked to this school."));
    if(state.context.can_manage_access)contentHost.append(el("div",{class:"button-row spacer-top"},button("Review all source coverage",{variant:"secondary",icon:"layers",onClick:()=>{app.state.reviewTab="sources";app.navigate("reviewer");}})));
  }
  function renderAccess(){
    contentHost.replaceChildren(el("div",{class:"section-heading"},el("div",{},el("h2",{text:"Give a verified staff member access"}),el("p",{text:"Check their school authorization first. A login alone does not grant school publishing access."}))));
    const account=el("input",{class:"input",required:true,value:state.grant.account_id,maxlength:"200",placeholder:"Their account reference from School desk",onInput:()=>{state.grant.account_id=account.value;}});
    const role=el("select",{value:state.grant.role,onChange:()=>{state.grant.role=role.value;}},el("option",{value:"submitter",text:"Submit documents for review"}),el("option",{value:"publisher",text:"Review and publish for this school"}));
    const note=el("textarea",{required:true,rows:"3",minlength:"10",maxlength:"2000",value:state.grant.review_note,placeholder:"How was this person’s authorization for this school verified?",onInput:()=>{state.grant.review_note=note.value;}});
    const checked=el("input",{type:"checkbox",required:true});
    const save=button("Grant school access",{type:"submit",icon:"shield"});
    const form=el("form",{class:"panel panel-pad form-grid"},field("Staff account reference",account),field("Permission",role),field("Authorization check",note),el("label",{class:"checkbox"},checked,el("span",{text:"I verified this person’s authority to act for the selected school."})),save);
    form.addEventListener("submit",event=>{
      event.preventDefault();if(!form.reportValidity())return;
      const id=account.value.trim();const existing=state.grants.find(g=>(g.user_sub||g.account_id||g.subject||g.user_id)===id);
      action("grant",save,async()=>{await app.api.put("/api/admin/staff/"+encodeURIComponent(state.schoolId)+"/"+encodeURIComponent(id),{active:true,role:role.value,expected_version:existing?.version||0,review_note:note.value.trim()},{private:true});state.notice="The school-specific access was recorded.";state.grant={account_id:"",role:"submitter",review_note:""};await loadSchool();});
    });
    contentHost.append(form);
    if(state.grants.length){
      const list=el("div",{class:"school-grants"});
      for(const grant of state.grants){
        const id=grant.user_sub||grant.account_id||grant.subject||grant.user_id;
        const revoke=button("Revoke access",{variant:"danger",size:"small",disabled:!grant.active,onClick:()=>revokeGrant(grant,id)});
        list.append(el("article",{class:"panel panel-pad"},el("div",{class:"guided-row-heading"},el("h3",{class:"break-word",text:id||"Staff account"}),chip(grant.active?"Active":"Revoked",grant.active?"green":"neutral")),el("p",{class:"small muted spacer-top",text:grant.role==="publisher"?"Can review and publish for this school":"Can submit documents for review"}),el("p",{class:"small muted spacer-top",text:grant.authorization_note||grant.review_note||grant.verification_note||""}),el("div",{class:"button-row spacer-top"},revoke)));
      }
      contentHost.append(list);
    }
  }
  async function revokeGrant(grant,id){
    const content=el("div",{class:"form-grid"},message("Revoking access stops this account from further school operations. Previously reviewed records remain in the audit history.","amber"));
    const reason=el("textarea",{rows:"3",required:true,minlength:"10",maxlength:"2000",placeholder:"Why is access being revoked?"});
    content.append(field("Reason for revocation",reason));
    const {openDialog}=await import("../ui.js");
    const dialog=openDialog("Revoke school access?",content);
    const revoke=button("Revoke access",{variant:"danger",onClick:()=>{
      if(reason.value.trim().length<10){reason.setCustomValidity("Give a reason of at least 10 characters.");reason.reportValidity();return;}
      action("revoke:"+id,revoke,async()=>{await app.api.put("/api/admin/staff/"+encodeURIComponent(state.schoolId)+"/"+encodeURIComponent(id),{active:false,role:grant.role,expected_version:grant.version,review_note:reason.value.trim()},{private:true});dialog.close();state.notice="School access was revoked.";await loadSchool();});
    }});
    reason.addEventListener("input",()=>reason.setCustomValidity(""));
    content.append(el("div",{class:"dialog-actions"},button("Cancel",{variant:"secondary",onClick:()=>dialog.close()}),revoke));
  }
  app.on("sources",sources=>{
    if(!state.context)return;
    const fresh=new Map(sources.map(source=>[source.id,source]));
    state.context.sources=state.context.sources.map(source=>fresh.get(source.id)||source);
    if(app.state.route==="school"&&state.tab==="coverage")render();
  });
  render();
  return {activate(){render();if(signedIn()&&!state.loaded&&!state.loading)loadContext();},refresh:loadContext};
}
