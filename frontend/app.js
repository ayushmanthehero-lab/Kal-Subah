import {api,mergedConfig} from "./api.js";
import {auth} from "./auth.js";
import {el,icon,hydrateIcons,button,toast,openDialog,formatDate,dateIST,errorText,loading,message} from "./ui.js";
import {createToday} from "./modules/today.js?v=13";
import {readTable} from "./modules/timetable.js?v=12";
import {createUpdates} from "./modules/updates.js";

const KEYS={profiles:"kal-subah.profiles.v1",inbox:"kal-subah.inbox.v1",baselines:"kal-subah.baselines.v1"};
function read(key,fallback) {try{const val=JSON.parse(localStorage.getItem(key)||"null");return val===null?fallback:val;}catch{return fallback;}}
let storageWarned=false;
function write(key,value) {
  try{localStorage.setItem(key,JSON.stringify(value));}
  catch{if(!storageWarned){storageWarned=true;toast("Browser storage is unavailable. Your settings will last only for this page visit.","error");}}
}
function validProfiles(value){
  if(!Array.isArray(value))return [];
  return value.filter(p=>p&&typeof p.id==="string"&&typeof p.alias==="string"&&typeof p.school_id==="string"&&Number.isInteger(p.grade)&&[-2,-1,...Array.from({length:12},(_,i)=>i+1)].includes(p.grade)).slice(0,6).map(p=>({id:p.id,alias:p.alias.trim().slice(0,32),school_id:p.school_id,grade:p.grade,timetable:readTable(p.timetable)}));
}
const savedInbox=read(KEYS.inbox,[]);
const savedBaseline=read(KEYS.baselines,{});
const bus=new EventTarget();
export const app={
  api,auth,
  state:{route:"today",config:{},schools:[],sources:[],profiles:validProfiles(read(KEYS.profiles,[])),inbox:Array.isArray(savedInbox)?savedInbox.filter(x=>x&&typeof x.id==="string").slice(0,100):[],baselines:savedBaseline&&typeof savedBaseline==="object"&&!Array.isArray(savedBaseline)?savedBaseline:{},loadErrors:[],reviewTab:"documents"},
  views:{},
  on(name,fn){const cb=e=>fn(e.detail);bus.addEventListener(name,cb);return ()=>bus.removeEventListener(name,cb);},
  emit(name,data){bus.dispatchEvent(new CustomEvent(name,{detail:data}));},
  navigate(route){
    const target=Object.keys(this.views).includes(route)?route:"today";
    try{
      if(location.hash!=="#"+target)history.pushState({route:target},"","#"+target);
    }catch{
      try{if(location.hash!=="#"+target)location.hash=target;}catch{}
    }
    this.route(target);
  },
  setProfiles(profiles){
    this.state.profiles=validProfiles(profiles.map(p=>{
      const old=this.state.profiles.find(row=>row.id===p.id);
      if(!old)return p;
      if(old.school_id!==p.school_id||old.grade!==p.grade)return {...p,timetable:undefined};
      return Object.hasOwn(p,"timetable")?p:{...p,timetable:old.timetable};
    }));write(KEYS.profiles,this.state.profiles);this.emit("profiles",this.state.profiles);},
  setInbox(inbox){this.state.inbox=inbox.slice(0,100);write(KEYS.inbox,this.state.inbox);this.updateBadge();this.emit("inbox",this.state.inbox);},
  updateBadge(){const n=this.state.inbox.filter(x=>!x.read).length,node=document.getElementById("inbox-count");node.textContent=String(n);node.hidden=!n;node.setAttribute("aria-label",n+" unread updates");},
  recordDecision(profile,d){
    if(d.mode!=="live"||!d.fingerprint)return;
    const key=[d.school_id,d.grade,d.date,d.activity].join("|"),previous=this.state.baselines[key];
    const detail=[d.headline,d.attendance,d.start_time?"Starts "+d.start_time:null,d.latest_end?"Ends by "+d.latest_end:null,d.earliest_start?"Not before "+d.earliest_start:null].filter(Boolean).join(" · ");
    if(previous&&previous.fingerprint!==d.fingerprint){
      const note={id:"update-"+Date.now()+"-"+Math.random().toString(36).slice(2,6),at:d.checked_at||new Date().toISOString(),read:false,alias:profile.alias,school_id:d.school_id,school_name:d.school_name,grade:d.grade,date:d.date,activity:d.activity,status:d.status,title:d.headline,message:"Previously: "+(previous.detail||previous.headline)+". Now: "+detail+".",summary:d.summary};
      this.setInbox([note,...this.state.inbox]);
      toast("An update for "+profile.alias+": "+d.headline);
    }
    this.state.baselines[key]={detail,fingerprint:d.fingerprint,headline:d.headline,checked_at:d.checked_at};
    const entries=Object.entries(this.state.baselines);if(entries.length>150)this.state.baselines=Object.fromEntries(entries.slice(-150));
    write(KEYS.baselines,this.state.baselines);
  },
  connection(error=null){
    const n=document.getElementById("connection-banner");
    if(error){n.replaceChildren(icon("wifi"),el("span",{text:errorText(error)+" A previous result is not a fresh confirmation."}));n.hidden=false;}
    else {n.hidden=true;n.replaceChildren();}
  },
  async refreshSources(){const data=await api.get("/api/sources");this.state.sources=data.sources||[];this.emit("sources",this.state.sources);return this.state.sources;},
  async waitForJob(response,onStatus=()=>{},maxMs=330000){
    if(!response.job_id)return response.document||response;
    const start=Date.now();
    while(Date.now()-start<maxMs){
      const data=await api.get("/api/admin/jobs/"+encodeURIComponent(response.job_id),{private:true});
      const job=data.job||data;onStatus(job.progress||job.status||"queued");
      if(["completed","succeeded","SUCCEEDED"].includes(job.status))return job;
      if(["failed","error","FAILED"].includes(job.status))throw new Error(job.error||"The background job failed. Check the document or source details.");
      await new Promise(resolve=>setTimeout(resolve,1800));
    }
    throw new Error("This job is still processing. You can refresh the list in a moment; no review has been approved.");
  },
  route(forcedRoute=null){
    const hash=typeof forcedRoute==="string"&&forcedRoute?forcedRoute:location.hash.slice(1);
    if(hash==="main-content"){document.getElementById("main-content").focus();return;}
    if(hash==="replay"||hash==="demo")history.replaceState({route:"today"},"","#today");
    const aliases={home:"today",admin:"reviewer"};
    const target=Object.hasOwn(aliases,hash)?aliases[hash]:hash;
    const route=Object.hasOwn(this.views,target)?target:"today";
    const staff=["sources","reviewer","school"].includes(route);
    const area=staff?"staff":"parent";
    document.body.dataset.area=area;
    document.getElementById("main-nav").hidden=staff;
    document.getElementById("staff-nav").hidden=!staff;
    document.getElementById("area-label").textContent=staff?"STAFF WORKSPACE":"YOUR MORNING";
    document.getElementById("area-crumb").textContent=staff?"STAFF":"FAMILY";
    document.getElementById("auth-button").hidden=!staff&&auth.mode!=="cognito";
    if(staff)document.querySelectorAll("#staff-nav [data-route]").forEach(n=>{
      n.hidden=["reviewer","sources"].includes(n.dataset.route)&&!auth.user.reviewer;
    });
    const changed=this.state.route!==route;
    this.state.route=route;
    document.querySelectorAll("[data-view]").forEach(n=>{n.hidden=n.dataset.view!==route;});
    document.querySelectorAll("[data-route]").forEach(n=>{if(n.dataset.route===route)n.setAttribute("aria-current","page");else n.removeAttribute("aria-current");});
    const names={today:"Home",children:"My Children",sources:"Sources & freshness",updates:"Updates",reviewer:"Reviewer desk",school:"School desk"};
    document.getElementById("route-name").textContent=names[route];
    document.title=names[route]+" · Kal Subah";
    this.views[route]?.activate?.();
    if(changed){window.scrollTo({top:0,left:0,behavior:"instant"});document.getElementById("main-content").focus({preventScroll:true});}
    this.emit("route",route);
  },
  account(){
    const user=auth.user;
    if(auth.mode==="public")return;
    if(!user.authenticated){auth.signIn(this.state.route).catch(e=>toast(errorText(e),"error"));return;}
    const content=el("div",{},el("p",{class:"dialog-copy",text:user.local?"Local reviewer access is enabled by this development server. It does not create an AWS account or send real email.":user.email||user.name}));
    const actions=el("div",{class:"dialog-actions"},button("My updates",{variant:"secondary",onClick:()=>{document.getElementById("app-dialog").close();this.navigate("updates");}}));
    if(!user.local)actions.append(button("Sign out",{variant:"quiet",icon:"logout",onClick:()=>{try{auth.signOut();}catch(e){toast(errorText(e),"error");}}}));
    content.append(actions);openDialog(user.local?"On this computer":"Your account",content);
  }
};
function renderAuthButton(){
  const u=auth.user,label=document.getElementById("auth-button-label");
  const isPublic=auth.mode==="public";
  document.querySelectorAll(".tools-label,.tools-nav").forEach(n=>{n.hidden=isPublic;});
  if(isPublic){label.textContent="Parent mode";document.getElementById("auth-button").setAttribute("aria-label","Public parent mode details");return;}
  label.textContent=u.authenticated?(u.local?"Local reviewer":"Account"):"Sign in";
  document.getElementById("auth-button").setAttribute("aria-label",u.authenticated?"Open account menu":"Sign in to your account");
}
function extra(route,build){
  const root=document.getElementById("view-"+route);
  let pending=false,view;
  return {async activate(){
    if(view){view.activate?.();return;}
    if(pending)return;
    if(!auth.user.authenticated||(route!=="school"&&!auth.user.reviewer)){
      root.replaceChildren(el("h1",{text:"Staff access required"}),message("Use an authorized school or reviewer account to open this page."),
        button("Back to Home",{onClick:()=>app.navigate("today")}));
      if(auth.mode==="cognito"&&!auth.user.authenticated)root.append(button("Sign in",{onClick:()=>app.account()}));
      return;
    }
    pending=true;root.replaceChildren(loading("Opening this page."));
    try{view=await build(root);if(app.state.route===route)view.activate?.();}
    catch(error){root.replaceChildren(message(errorText(error),"error"),button("Try again",{onClick:()=>this.activate()}));}
    finally{pending=false;}
  }};
}
async function bootstrap(){
  hydrateIcons();document.getElementById("current-date").textContent=formatDate(dateIST(),{weekday:"short",year:undefined});
  document.getElementById("auth-button").addEventListener("click",()=>app.account());
  document.addEventListener("click",event=>{
    if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
    const link=event.target?.closest?.("a[data-route], a[href^='#']");
    if(!link)return;
    const target=(link.dataset.route||(link.getAttribute("href")||"").slice(1)).trim();
    if(!target)return;
    if(target==="main-content"){event.preventDefault();document.getElementById("main-content")?.focus();return;}
    if(Object.keys(app.views).includes(target)){event.preventDefault();app.navigate(target);}
  });
  const boot=document.getElementById("boot-message");
  const results=await Promise.allSettled([api.get("/api/config"),api.get("/api/schools")]);
  const names=["configuration","schools"];
  results.forEach((r,i)=>{if(r.status==="rejected")app.state.loadErrors.push(names[i]);});
  if(results.every(r=>r.status==="rejected")){
    boot.replaceChildren(el("div",{},message("We couldn’t connect to Kal Subah. Start the backend, or check API_BASE in config.js.","error"),button("Try again",{icon:"refresh",onClick:()=>location.reload()})));return;
  }
  const values=results.map(r=>r.status==="fulfilled"?r.value:{});
  app.state.config=mergedConfig(values[0]);
  app.state.schools=values[1].schools||[];
  try{await auth.configure(app.state.config);}catch(e){toast(errorText(e),"error");}
  renderAuthButton();
  if(app.state.loadErrors.length)app.connection(new Error("Some school information is unavailable. Please try again in a moment."));
  const home=createToday(app,document.getElementById("view-today"));
  app.views={
    today:home,children:home.children,
    updates:createUpdates(app,document.getElementById("view-updates")),
    sources:extra("sources",async root=>{
      await app.refreshSources();
      return (await import("./modules/sources.js")).createSources(app,root);
    }),
    school:extra("school",async root=>(await import("./modules/school.js")).createSchool(app,root)),
    reviewer:extra("reviewer",async root=>(await import("./modules/reviewer.js")).createReviewer(app,root))
  };
  boot.hidden=true;app.updateBadge();app.route();
  window.addEventListener("hashchange",()=>app.route());
  window.addEventListener("popstate",()=>app.route());
  window.addEventListener("online",()=>{app.connection();app.views[app.state.route]?.activate?.();});
  window.addEventListener("offline",()=>app.connection(new Error("This browser is offline.")));
  window.addEventListener("storage",e=>{
    if(e.key===KEYS.profiles){app.state.profiles=validProfiles(read(KEYS.profiles,[]));app.emit("profiles",app.state.profiles);}
    if(e.key===KEYS.inbox){const data=read(KEYS.inbox,[]);app.state.inbox=Array.isArray(data)?data.slice(0,100):[];app.updateBadge();app.emit("inbox",app.state.inbox);}
  });
  document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible"){document.getElementById("current-date").textContent=formatDate(dateIST(),{weekday:"short",year:undefined});app.views[app.state.route]?.onVisible?.();}});
  if(!navigator.onLine)app.connection(new Error("This browser is offline."));
  setInterval(()=>{if(document.visibilityState==="visible"&&["today","updates","children"].includes(app.state.route))app.views.today.poll?.();},60000);
}
bootstrap().catch(error=>{
  const boot=document.getElementById("boot-message");
  boot.replaceChildren(message("The app could not start: "+errorText(error),"error"),button("Reload",{icon:"refresh",onClick:()=>location.reload()}));
  console.error("Kal Subah initialization failed",error);
});
