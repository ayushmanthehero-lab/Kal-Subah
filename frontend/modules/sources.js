import {el,icon,button,chip,pageHeading,sourceHealth,formatStamp,ago,statCard,emptyState,message,busy,toast,errorText,externalLink} from "../ui.js";

export function createSources(app,root){
  let filter="all",refreshButton,listHost,statsHost;
  function sourceCard(s){
    const health=sourceHealth(s);
    const card=el("article",{class:"panel source-card"},el("div",{class:"source-top"},el("div",{class:"source-icon"},icon(s.kind==="school"?"school":"globe")),el("div",{},el("h3",{text:s.name}),el("p",{text:(s.kind==="school"?"School notice board":"Issuing authority")+" · "+s.district+", "+s.state})),chip(health.label,health.tone)));
    card.append(el("div",{class:"source-meta"},el("div",{},el("div",{class:"label",text:"LAST SUCCESSFUL CHECK"}),el("strong",{text:s.last_success_at?ago(s.last_success_at):"Not yet verified"})),el("div",{},el("div",{class:"label",text:"FRESHNESS WINDOW"}),el("strong",{text:s.max_age_minutes+" minutes"}))));
    card.append(el("p",{class:"coverage-note",text:s.coverage_note||"Only the registered URL and allowed links are checked. Other notices may exist."}));
    const details=el("details",{},el("summary",{},icon("eye"),"Source details"),el("p",{class:"tiny muted spacer-top",text:"Last attempted: "+formatStamp(s.last_checked_at)}),el("p",{class:"tiny muted",text:"Last successful: "+formatStamp(s.last_success_at)}),el("div",{class:"source-url"},externalLink("Open the monitored source",s.url)));
    if(s.pending_review)details.append(el("p",{class:"tiny spacer-top",text:"New or changed documents are awaiting human review."}));
    if(s.coverage_review_required)details.append(el("p",{class:"tiny spacer-top",text:"The collected listing needs a coverage review before it can support fresh answers."}));
    if(s.last_error)details.append(message(s.last_error,"error"));
    if(s.allowed_hosts?.length)details.append(el("p",{class:"tiny muted spacer-top break-word",text:"Allowed hosts: "+s.allowed_hosts.join(", ")}));
    if(s.collection_report){
      const report=s.collection_report;
      details.append(el("p",{class:"tiny muted spacer-top",text:"Last complete collection: "+(report.selected_count??s.known_links?.length??0)+" documents selected"+(report.window_start?" · discovery from "+report.window_start:"")+". Previously reviewed instructions are retained."}));
    }
    if(s.checked_pages?.length)details.append(el("details",{class:"evidence-details"},el("summary",{},icon("layers"),"Pages checked · "+s.checked_pages.length),el("ul",{class:"source-check-pages tiny"},s.checked_pages.map(url=>el("li",{},externalLink(url,url))))));
    card.append(details);return card;
  }
  function updateList(){
    const sources=app.state.sources;
    const fresh=sources.filter(s=>sourceHealth(s).key==="fresh").length;
    const needs=sources.filter(s=>sourceHealth(s).key==="attention").length;
    statsHost.replaceChildren(statCard(sources.length,"Registered sources","Explicitly monitored"),statCard(fresh,"Checked recently","Within their freshness window"),statCard(needs,"Need attention","Setup, review or check failure"));
    listHost.replaceChildren();const selected=sources.filter(s=>filter==="all"||sourceHealth(s).key===filter);
    if(!selected.length)listHost.append(emptyState(sources.length?"Nothing in this view.":"No sources registered yet.",sources.length?"Try another filter to see the other monitored sources.":"A reviewer can add an official notice page or school website. The app will keep live decisions unknown until the required sources have been checked and reviewed.",[],sources.length?"check":"layers"));
    else selected.forEach(s=>listHost.append(sourceCard(s)));
  }
  function render(){
    refreshButton=button("Refresh sources",{variant:"secondary",icon:"refresh",onClick:refresh});
    root.replaceChildren(pageHeading("sources-heading","KNOW WHAT’S BEHIND THE ANSWER","Good answers begin here.","Every live result depends on specific monitored sources. See what was checked, how recently, and where more review is needed.",refreshButton));
    statsHost=el("div",{class:"stat-grid"});
    const filters=el("div",{class:"source-filters",role:"group","aria-label":"Filter monitored sources"});
    for(const [key,label] of [["all","All sources"],["fresh","Checked recently"],["stale","Overdue"],["attention","Need attention"]]){
      const b=el("button",{type:"button",class:"filter-button","aria-pressed":String(filter===key),text:label,onClick:()=>{filter=key;filters.querySelectorAll("button").forEach(x=>x.setAttribute("aria-pressed",String(x===b)));updateList();}});filters.append(b);
    }
    listHost=el("div",{class:"source-grid","aria-live":"polite"});
    const actions=app.auth.mode==="public"?null:el("div",{class:"button-row spacer-top"},button("Open reviewer desk",{variant:"quiet",size:"small",icon:"shield",onClick:()=>{app.state.reviewTab="sources";app.navigate("reviewer");}}));
    root.append(statsHost,filters,listHost,el("div",{class:"source-notes"},icon("info"),el("p",{text:"Coverage has a boundary. We monitor only the sources listed here. A successful check means the source was fetched; a reviewed notice still has to match the school, class, date and activity."})),actions);
    updateList();
  }
  async function refresh(){
    busy(refreshButton,true,"Refreshing…");
    try{await app.refreshSources();app.connection();}catch(e){if(e.status===0)app.connection(e);toast(errorText(e),"error");}finally{busy(refreshButton,false);}
  }
  app.on("sources",()=>{if(statsHost)updateList();});
  render();return {activate(){updateList();}};
}
