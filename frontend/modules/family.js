import {el,button,gradeLabel,gradeSelect,schoolSelect,randomId,busy,toast,errorText,message,icon} from "../ui.js";

import {campusProblem} from "./campus.js";

export function familySetup(app,{manual,exit,editing=null,hindi=false}){
  const saved=app.state.profiles;
  const registered=app.state.schools;
  const school=id=>registered.find(s=>s.id===id);
  const ai=app.state.config.features?.bedrock&&!app.state.config.features?.multi_school;
  const example=app.state.config.features?.multi_school?"My daughter studies in Class 6 at Delhi Public School, RK Puram.":"Aru is in Class 4 and Ani is in Class 9. Both go to MAMS.";
  const section=el("section",{class:"ai-stage family-stage","aria-label":"Family setup"});
  const input=el("textarea",{rows:2,required:true,maxlength:400,class:"family-message",
    "aria-label":"Describe your family",placeholder:example,autocomplete:"off",
    value:editing?[editing.alias,gradeLabel(editing.grade),school(editing.school_id)?.name].filter(Boolean).join(", "):""});
  const run=button(hindi?"जानकारी भरें":"Fill details",{type:"submit",icon:"sparkles"});
  const feedback=el("div",{class:"family-feedback","aria-live":"polite"});
  const form=el("form",{class:"family-compose"},input,el("div",{class:"family-actions"},
    el("span",{class:"small muted",text:ai?"Bedrock processes this message. Processing may occur outside India.":"Try the example format above."}),run));
  const cancel=button(editing||saved.length?"Cancel":"Ask without saving",{variant:"quiet",size:"small",onClick:()=>{request?.abort();exit();}});
  const details=el("details",{class:"family-manual"},el("summary",{},hindi?"खुद भरें":"Enter manually"),manual);
  section.append(el("div",{class:"ai-stage-top"},el("div",{class:"eyebrow"},icon("sparkles"),"Family setup"),cancel),
    el("h1",{id:app.state.route==="children"?"children-heading":"family-heading",text:editing?"Update "+editing.alias:hindi?"बच्चों की जानकारी एक बार लिखें":"Tell me about your children."}),
    el("p",{class:"ai-stage-lead",text:hindi?"उपनाम, कक्षा और स्कूल लिखें। फोन नंबर, पता या पहचान पत्र न भेजें।":"Tell me the classes and schools. Nicknames are optional. You can describe siblings together. Leave out full names, IDs, addresses and phone numbers."}),
    app.state.config.features?.judge_demo?el("p",{class:"small muted",text:"Use fictional nicknames only. Family details and questions are sent to the server for processing. Browser profiles stay on this device."+(app.state.config.features.bedrock?" Questions are screened for personal details and may be processed outside India by Amazon Bedrock.":"")}):null,
    form,feedback,details);
  const schoolNames=registered.filter(s=>!s.name.toLowerCase().includes("synthetic")).map(s=>s.name);
  section.append(el("details",{class:"school-list"},el("summary",{},"Which schools can I check?"),
    el("p",{text:schoolNames.length?schoolNames.join(" / "):"No schools are available yet."}),
    el("p",{text:"Once you select a school, we check its notices and linked education authority automatically."})));
  let items=[],request=null;
  const save=button(hindi?"सेव करें और जाँचें":"Save & check notices",{icon:"check",onClick:commit});
  const error=el("div",{role:"alert",class:"family-warning"});
  function validate(){
    const names=new Set(app.state.profiles.filter(p=>p.id!==editing?.id).map(p=>p.alias.trim().toLowerCase()));
    let problem="";
    if(editing && items.length!==1)problem="Update one child at a time.";
    else if(saved.length+items.length-(editing?1:0)>6)problem="You can save up to six children.";
    for(const item of items){
      if(problem)break;
      const key=item.alias.trim().toLowerCase();
      if(!key)problem="Add a nickname or use a label like Child 1.";
      else if(names.has(key))problem="That nickname is already in use. Choose a different one or edit the saved child.";
      else if(!school(item.school_id))problem="Choose a school from the list. If yours is missing, we don't have its notices yet.";
      else if(![-2,-1,1,2,3,4,5,6,7,8,9,10,11,12].includes(item.grade))problem="Which class is this child in?";
      if(!problem)problem=campusProblem(app,item);
      names.add(key);
    }
    error.textContent=problem;
    save.disabled=!!problem||!items.length;
    return !save.disabled;
  }
  function commit(){
    if(!validate()||!section.isConnected)return;
    if(saved!==app.state.profiles){toast("Your family changed. Please review again.","error");return;}
    const profiles=items.map(item=>({id:editing?.id||randomId(),alias:item.alias.trim(),grade:item.grade,school_id:item.school_id}));
    const next=editing?saved.map(p=>p.id===editing.id?profiles[0]:p):[...saved,...profiles];
    if(next.length>6)return;
    save.disabled=true;
    app.setProfiles(next);
    toast("Checking school notices for your family.");
    document.getElementById("children-cards")?.scrollIntoView({block:"start"});
  }
  function choose(row,field,control,label){
    const index=items.indexOf(row)+1;
    control.setAttribute("aria-label",label+" for child "+index);
    if(control.tagName==="SELECT"&&(row[field]===null||row[field]==="")){
      control.prepend(el("option",{text:"Choose "+label.toLowerCase(),value:"",disabled:true}));
      control.value="";
    }
    control.addEventListener("input",()=>{
      row[field]=field==="grade"?(control.value?Number(control.value):null):control.value;
      validate();
    });
    return el("label",{class:"family-field"},el("span",{text:label}),control);
  }
  function preview(engine){
    const note=engine==="amazon_bedrock"?"Amazon Ergo filled these details.":engine==="fallback"?"I could only match some details. Please check them.":"Check each name, school and class.";
    feedback.replaceChildren(el("strong",{text:"Check before saving"}),el("p",{class:"small muted",text:note+" Saved on this browser only."}));
    for(const row of items){
      const nick=el("input",{type:"text",value:row.alias,maxlength:32,placeholder:"Nickname",autocomplete:"off"});
      const schoolPicker=schoolSelect(registered,row.school_id||"");
      const gradePicker=gradeSelect(row.grade??1);
      const line=el("div",{class:"family-row"},choose(row,"alias",nick,"Nickname"),choose(row,"grade",gradePicker,"Class"),choose(row,"school_id",schoolPicker,"School"));
      if(items.length>1)line.append(button("Remove",{variant:"quiet",size:"small",onClick:()=>{items=items.filter(i=>i!==row);preview(engine);}}));
      const summary=el("summary",{});
      function summarize(){
        summary.replaceChildren(el("strong",{text:row.alias||"Nickname needed"}),
          el("span",{text:row.grade===null?"Class needed":gradeLabel(row.grade)}),
          el("span",{text:school(row.school_id)?.name||"School needed"}),el("small",{text:"Correct details"}));
      }
      summarize();line.addEventListener("input",summarize);
      const incomplete=!row.alias||!row.school_id||row.grade===null||
        saved.some(p=>p.id!==editing?.id&&p.alias.toLowerCase()===row.alias.toLowerCase())||
        items.some(p=>p!==row&&p.alias.trim().toLowerCase()===row.alias.trim().toLowerCase());
      feedback.append(el("details",{class:"family-confirm",open:incomplete},summary,line));
    }
    if(items.length>1 && items.some(i=>!i.school_id)){
      feedback.append(button("Use the first school for missing entries",{variant:"secondary",size:"small",onClick:()=>{
        if(!items[0].school_id){toast("Choose the first child's school first.");return;}
        for(const i of items)if(!i.school_id)i.school_id=items[0].school_id;
        preview(engine);
      }}));
    }
    feedback.append(error,save);validate();
  }
  input.addEventListener("input",()=>{items=[];feedback.replaceChildren();});
  input.addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();form.requestSubmit();}});
  form.addEventListener("submit",async e=>{
    e.preventDefault();
    const text=input.value.trim();
    if(!text||request)return;items=[];save.disabled=true;
    request=new AbortController();
    input.readOnly=true;busy(run,true,"Reading…");feedback.replaceChildren();
    try{
      const data=await app.api.post("/api/family/preview",{message:text},{timeout:60000,signal:request.signal});
      if(!section.isConnected)return;
      items=data.children;
      if(editing&&items.length===1){
        const row=items[0];
        if(!row.alias)row.alias=editing.alias;
      }
      const taken=new Set([...saved,...items].map(p=>p.alias.trim().toLowerCase()));
      let number=1;
      for(const row of items){
        if(!row.alias){
          while(taken.has("child "+number))number++;
          row.alias="Child "+number++;
          taken.add(row.alias.toLowerCase());
        }
      }
      preview(data.engine);
    }catch(e){
      feedback.replaceChildren(message(e.status===429?"Please wait a moment before trying again.":e.status===400||e.status===422?"Use a nickname, school and class. Leave out contact details.":"I couldn\u2019t fill the details. Try again or use Enter manually.","amber"));
    }finally{input.readOnly=false;busy(run,false);request=null;}
  });
  return section;
}
