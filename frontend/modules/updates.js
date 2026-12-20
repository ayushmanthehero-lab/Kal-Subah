import {el,icon,button,field,gradeSelect,schoolSelect,gradeLabel,formatDate,formatStamp,pageHeading,message,emptyState,loading,chip,busy,toast,errorText,confirmDialog,tabKeydown} from "../ui.js";

export function createUpdates(app,root){
  const state={tab:"browser",subscriptions:[],notifications:[],loading:false,loaded:false,error:null};
  let contentHost,subscriptionHost,refreshButton;
  function signedIn(){return app.auth.user.authenticated;}
  function notice(n,local){
    const at=n.at||n.created_at||n.checked_at||n.sent_at;
    const title=n.title||n.headline||n.decision?.headline||"A school decision changed";
    const text=local?[n.message,n.summary].filter(Boolean).join(" "):n.summary||n.message||n.body||n.decision?.summary||"Open Home to check the most recent reviewed notices.";
    const note=el("article",{class:"notification"+(local&&!n.read?" unread":"")},el("div",{class:"notification-top"},local&&!n.read?el("span",{class:"status-dot"}):icon("bell"),local?"THIS BROWSER":"ACCOUNT UPDATE",at?el("time",{datetime:at,text:formatStamp(at)}):null),el("h3",{text:title}),el("p",{text}));
    if(local)note.append(el("p",{class:"notification-source",text:n.alias+" · "+gradeLabel(n.grade)+" · "+formatDate(n.date)}));
    else if(n.school_id)note.append(el("p",{class:"notification-source",text:(app.state.schools.find(s=>s.id===n.school_id)?.name||n.school_id)+(n.grade!==undefined?" · "+gradeLabel(n.grade):"")}));
    const actions=el("div",{class:"button-row"},button("Open your morning",{variant:"quiet",size:"small",icon:"arrow",onClick:()=>app.navigate("today")}));
    if(local && /^https:\/\//i.test(n.url||"")) actions.append(el("a",{href:n.url,target:"_blank",rel:"noopener noreferrer",text:"Read original"}));
    if(local&&!n.read)actions.append(button("Mark as read",{variant:"quiet",size:"small",icon:"check",onClick:()=>app.setInbox(app.state.inbox.map(x=>x.id===n.id?{...x,read:true}:x))}));
    note.append(actions);return note;
  }
  function renderContent(){
    if(!contentHost)return;contentHost.replaceChildren();
    if(state.tab==="browser"){
      const actions=el("div",{class:"section-heading"},el("div",{},el("h2",{text:"On this device"}),el("p",{text:"Changes to school plans appear here while this app is open."})),app.state.inbox.length?button("Mark all read",{variant:"quiet",size:"small",icon:"check",onClick:()=>app.setInbox(app.state.inbox.map(n=>({...n,read:true})))}):null);
      contentHost.append(actions);
      if(!app.state.inbox.length)contentHost.append(emptyState("No changes yet.","We’ll show changes here for your saved children while Kal Subah is open.",[button("Check my morning",{variant:"secondary",icon:"sun",onClick:()=>app.navigate("today")})],"bell"));
      else{
        contentHost.append(el("div",{class:"notification-list"},app.state.inbox.map(n=>notice(n,true))));
        contentHost.append(el("div",{class:"button-row spacer-top"},button("Clear browser history",{variant:"quiet",size:"small",icon:"trash",onClick:async()=>{
          if(await confirmDialog("Clear these updates?","Remove the update history stored in this browser? This does not remove account notifications or subscriptions.","Clear history",true))app.setInbox([]);
        }})));
      }
    }else{
      contentHost.append(el("div",{class:"section-heading"},el("div",{},el("h2",{text:"Your account updates"}),el("p",{text:"Recorded changes for the school subscriptions you follow."}))));
      if(!signedIn()){
        if(app.auth.mode==="public"){
          contentHost.append(emptyState("Browser updates work automatically.","Keep this page open to see changes for your family.",[button("Check my morning",{variant:"secondary",icon:"sun",onClick:()=>app.navigate("today")})],"shield"));return;
        }
        contentHost.append(emptyState("Keep your updates together.","Sign in to follow a school and view changes saved to your account.",[button("Sign in",{icon:"user",onClick:()=>app.auth.signIn("updates").catch(e=>toast(errorText(e),"error"))})],"lock"));return;
      }
      if(state.loading&&!state.loaded){contentHost.append(loading("Loading your account updates…"));return;}
      if(state.error)contentHost.append(message("Please refresh to try loading updates again.","error"));
      if(!state.notifications.length)contentHost.append(emptyState("No account updates yet.","Follow a school and class to begin. Today and tomorrow are checked separately in IST. A new notification is created when either live decision changes.",[],"bell"));
      else contentHost.append(el("div",{class:"notification-list"},state.notifications.map(n=>notice(n,false))));
    }
  }
  function renderSubscriptions(){
    if(!subscriptionHost)return;subscriptionHost.replaceChildren();
    subscriptionHost.append(el("div",{class:"section-heading"},el("div",{},el("h2",{text:"Follow a school"}),el("p",{text:"Choose a child to follow changes for their school and class."}))));
    if(!signedIn()){
      if(app.auth.mode==="public"){
        subscriptionHost.append(message("Keep Kal Subah open to see school updates here."),el("div",{class:"button-row spacer-top"},button("Go to Home",{variant:"secondary",icon:"sparkles",onClick:()=>app.navigate("today")})));return;
      }
      subscriptionHost.append(message("Your saved child aliases stay in this browser. School subscriptions belong to a signed-in account."),el("div",{class:"button-row spacer-top"},button("Sign in to follow",{icon:"user",onClick:()=>app.auth.signIn("updates").catch(e=>toast(errorText(e),"error"))})));return;
    }
    if(app.auth.user.local)subscriptionHost.append(message("Updates appear here on this device. Email is unavailable.","amber"));
    if(state.error)subscriptionHost.append(message("Please refresh to try loading updates again.","error"));
    if(state.loading&&!state.loaded)subscriptionHost.append(loading("Loading subscriptions…"));
    if(state.subscriptions.length){
      const list=el("div",{class:"subscription-list"});
      for(const sub of state.subscriptions){
        const name=app.state.schools.find(s=>s.id===sub.school_id)?.name||sub.school_id;
        const remove=button("",{variant:"quiet",size:"icon",icon:"trash","aria-label":"Unfollow "+name+" "+gradeLabel(sub.grade),onClick:async()=>{
          busy(remove,true,"");
          try{await app.api.delete("/api/me/subscriptions/"+encodeURIComponent(sub.id),{private:true});toast("School subscription removed.");await loadAccount();}
          catch(e){toast(errorText(e),"error");}finally{if(remove.isConnected)busy(remove,false);}
        }});
        list.append(el("div",{class:"subscription-item"},el("div",{},el("h4",{text:name}),el("p",{text:gradeLabel(sub.grade)+" · "+(sub.activity==="exam"?"Exams":"Regular classes")+" · "+(sub.email_enabled?"Email enabled":"In-app updates")+(sub.daily_enabled?" / Daily after 6 pm IST":"")})),remove));
      }
      subscriptionHost.append(list);
    }
    const profiles=app.state.profiles.filter(p=>app.state.schools.some(s=>s.id===p.school_id));
    const school=schoolSelect(app.state.schools,profiles[0]?.school_id),grade=gradeSelect(profiles[0]?.grade??1);
    const familyChoices=el("div",{class:"button-row spacer-top"});
    function highlight(){
      for(const [i,control] of Array.from(familyChoices.children).entries()){
        control.setAttribute("aria-pressed",String(profiles[i].school_id===school.value&&profiles[i].grade===Number(grade.value)));
      }
    }
    for(const p of profiles){
      familyChoices.append(button(p.alias+" / "+gradeLabel(p.grade),{variant:"secondary",size:"small",onClick:()=>{
        school.value=p.school_id;grade.value=String(p.grade);
        syncEmail();highlight();
      }}));
    }
    if(profiles.length){highlight();subscriptionHost.append(familyChoices);}
    const activity=el("select",{},el("option",{value:"regular",text:"Regular classes"}),el("option",{value:"exam",text:"Exams"}));
    const emailAvailable=Boolean(app.state.config.features?.email)&&!app.auth.user.local;
    const email=el("input",{type:"checkbox",id:"subscription-email",disabled:!emailAvailable});
    const daily=el("input",{type:"checkbox",id:"subscription-daily"});
    function syncEmail(){
      const current=state.subscriptions.find(s=>s.school_id===school.value&&s.grade===Number(grade.value)&&s.activity===activity.value);
      daily.checked=Boolean(current?.daily_enabled);
      email.checked=Boolean(emailAvailable&&current?.email_enabled);
    }
    for(const control of [school,grade,activity])control.addEventListener("change",syncEmail);
    syncEmail();
    const submit=button("Follow these updates",{type:"submit",icon:"bell",disabled:!app.state.schools.length});
    const pickers=el("div",{class:"field-row"},field("School",school),field("Class",grade));
    const form=el("form",{class:"form-grid spacer-top"},
      profiles.length?el("details",{class:"other-class"},el("summary",{},"Choose a different school or class"),pickers):pickers,
      field("Activity",activity),
      el("label",{class:"checkbox",for:daily.id},daily,el("span",{text:"Send tomorrow's summary after 6 pm IST, even when nothing changes."})),
      emailAvailable?el("label",{class:"checkbox",for:email.id},email,el("span",{text:"Also email me at my verified address."})):null,submit);
    for(const picker of [school,grade])picker.addEventListener("change",highlight);
    form.addEventListener("submit",async e=>{
      e.preventDefault();if(!form.reportValidity())return;busy(submit,true,"Following…");
      try{
        await app.api.post("/api/me/subscriptions",{school_id:school.value,grade:Number(grade.value),activity:activity.value,daily_enabled:daily.checked,email_enabled:emailAvailable&&email.checked},{private:true});
        toast("You’re now following these school updates.");await loadAccount();
      }catch(error){toast(errorText(error),"error");}finally{if(submit.isConnected)busy(submit,false);}
    });
    subscriptionHost.append(form,el("div",{class:"privacy-note"},icon("shield"),el("span",{text:"Subscriptions use a school and class. They do not include your child’s alias or full name. Notifications are about changed decisions, not a guarantee that every school announcement was found."})));
  }
  function render(){
    refreshButton=button("Refresh updates",{variant:"secondary",icon:"refresh",onClick:()=>{if(signedIn())loadAccount();else{renderContent();toast("Browser updates are up to date.");}}});
    root.replaceChildren(pageHeading("updates-heading","WHEN THE PLAN CHANGES","Updates","Changes deserve a clear explanation. Keep track of the live school decisions you’ve checked or chosen to follow.",refreshButton));
    const tabs=el("div",{class:"tabbar",role:"tablist","aria-label":"Update history",onKeydown:tabKeydown});
    for(const [value,label] of [["browser","This browser"],["account","Your account"]]){
      const b=el("button",{type:"button",id:"updates-tab-"+value,role:"tab",tabindex:state.tab===value?"0":"-1","aria-controls":"updates-panel","aria-selected":String(state.tab===value),text:label,onClick:()=>{state.tab=value;tabs.querySelectorAll("button").forEach(x=>{x.setAttribute("aria-selected",String(x===b));x.tabIndex=x===b?0:-1;});contentHost.setAttribute("aria-labelledby",b.id);renderContent();if(value==="account"&&signedIn()&&!state.loaded)loadAccount();}});
      tabs.append(b);
    }
    contentHost=el("div",{id:"updates-panel",role:"tabpanel","aria-labelledby":"updates-tab-"+state.tab,"aria-live":"polite"});
    subscriptionHost=el("aside",{class:"panel subscriptions-panel","aria-label":"School subscriptions"});
    if(app.auth.mode==="public"){state.tab="browser";root.append(contentHost);contentHost.removeAttribute("aria-labelledby");}
    else root.append(tabs,el("div",{class:"updates-layout"},contentHost,subscriptionHost));
    renderContent();renderSubscriptions();
  }
  async function loadAccount(){
    if(!signedIn())return;state.loading=true;state.error=null;if(refreshButton)busy(refreshButton,true,"Refreshing…");renderContent();renderSubscriptions();
    const results=await Promise.allSettled([app.api.get("/api/me/subscriptions",{private:true}),app.api.get("/api/me/notifications",{private:true})]);
    if(results[0].status==="fulfilled")state.subscriptions=results[0].value.subscriptions||[];else state.error=results[0].reason;
    if(results[1].status==="fulfilled")state.notifications=results[1].value.notifications||[];else state.error=results[1].reason;
    state.loading=false;state.loaded=true;if(refreshButton)busy(refreshButton,false);renderContent();renderSubscriptions();
  }
  app.on("profiles",renderSubscriptions);
  app.on("inbox",()=>{if(contentHost)renderContent();});
  render();return {activate(){renderContent();renderSubscriptions();if(signedIn()&&!state.loaded&&!state.loading)loadAccount();}};
}
