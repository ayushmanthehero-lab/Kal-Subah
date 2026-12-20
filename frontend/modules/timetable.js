import {el,field,button,openDialog,toast,dateIST,gradeLabel} from "../ui.js";

const week=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
const kinds={closed:"Holiday / break",working:"Special school day",remote:"Online classes",exam:"Exam"};
const datePattern=/^20\d\d-\d\d-\d\d$/;
function valid(d){
  return datePattern.test(d)&&!isNaN(Date.parse(d))&&new Date(d+"T00:00:00Z").toISOString().slice(0,10)===d;
}
export function readTable(t){
  if(!t||!valid(t.first)||!valid(t.last)||t.first>t.last||Date.parse(t.last)-Date.parse(t.first)>366*86400000)return;
  if(!Array.isArray(t.days)||!Array.isArray(t.entries)||t.entries.length>100||(!t.days.length&&!t.entries.length))return;
  if(new Set(t.days).size!==t.days.length||!t.days.every(d=>Number.isInteger(d)&&d>0&&d<=7))return;
  if(!t.entries.every(e=>Array.isArray(e)&&e.length===3&&Object.hasOwn(kinds,e[0])&&valid(e[1])&&valid(e[2])&&t.first<=e[1]&&e[1]<=e[2]&&e[2]<=t.last))return;
  if([t.start,t.end].some(s=>s!=null&&!/^([01]\d|2[0-3]):[0-5]\d$/.test(s))||t.end&&(!t.start||t.end<=t.start))return;
  return {first:t.first,last:t.last,days:t.days,start:t.start||null,end:t.end||null,entries:t.entries};
}

function parseCalendar(text){
  const rows=[];
  let skipped=0;
  const data=text.replace(/\r\n?/g,"\n").replace(/\n[ \t]/g,"");
  const iso=s=>s?.replace(/^(\d{4})(\d\d)(\d\d)$/,"$1-$2-$3");
  for(const [,block] of data.matchAll(/BEGIN:VEVENT\n([\s\S]*?)\nEND:VEVENT/gi)){
    const value=k=>block.match(new RegExp("^"+k+"(?:;VALUE=DATE)?:(.+)$","mi"))?.[1].trim();
    const label=value("SUMMARY")||"",from=iso(value("DTSTART")),until=iso(value("DTEND"));
    const types=[[/\b(?:holiday|vacation|winter break|summer break|school closed|no school)\b/i,"closed"],[/\b(?:working day|school reopens)\b/i,"working"],[/\bonline classes\b/i,"remote"],[/\b(?:exam|examination)\b/i,"exam"]].filter(([rx])=>rx.test(label));
    if(types.length!==1||/\b(?:tentative|cancelled|optional|restricted|postponed|homework|except|staff|ends|begins|last day|before|after|meeting|prep|results|schedule|revised|no exam)\b/i.test(label)
        ||/^(?:RRULE|RDATE|RECURRENCE-ID|EXDATE|DURATION|STATUS:(?:CANCELLED|TENTATIVE))/mi.test(block)
        ||!valid(from)||(/^DTEND/mi.test(block)&&(!valid(until)||until<=from))){skipped++;continue;}
    // iCalendar uses an exclusive end date for all-day events.
    const last=until?new Date(Date.parse(until)-86400000).toISOString().slice(0,10):from;
    rows.push([types[0][1],from,last,label.slice(0,100)]);
  }
  return {rows,skipped};
}

export function timetableButton(app,p){
  const saved=readTable(p.timetable);
  return button(saved?"Edit timetable & calendar":"Add timetable & calendar",{variant:"secondary",size:"small",icon:"calendar",class:"button button-secondary button-small plan-button",onClick:()=>{
    const today=dateIST();
    const year=Number(today.slice(0,4))-(Number(today.slice(5,7))<4?1:0);
    const input=(type,value,label)=>el("input",{class:"input",type,value,"aria-label":label,required:type==="date"});
    const first=input("date",saved?.first||year+"-04-01","From");
    const last=input("date",saved?.last||(year+1)+"-03-31","Through");
    const start=input("time",saved?.start||"","Start time");
    const end=input("time",saved?.end||"","End time");
    const days=week.map((name,i)=>el("input",{type:"checkbox",value:i+1,checked:saved?.days.includes(i+1)||false,"aria-label":name}));
    const dates=el("div",{class:"plan-dates"});
    const error=el("p",{class:"plan-error",role:"alert"});
    const notice=el("p",{class:"small muted",role:"status"});
    const duplicate=entry=>[...dates.children].some(r=>JSON.stringify(r.getEntry())===JSON.stringify(entry.slice(0,3)));
    function add([kind,a,b,label]=["closed","","",""]){
      if(dates.children.length>=100){error.textContent="Use up to 100 calendar entries.";return;}
      const choice=el("select",{class:"input",value:kind,"aria-label":"Event type"},Object.entries(kinds).map(([value,text])=>el("option",{value,text})));
      const from=input("date",a,"Event start"),to=input("date",b===a?"":b,"Event end");
      to.required=false;
      const row=el("section",{class:"plan-entry"},el("div",{class:"plan-entry-head"},choice,button("",{variant:"quiet",icon:"trash","aria-label":"Remove date",onClick:()=>row.remove()})),
        label?el("p",{class:"small muted",text:label}):null,
        el("div",{class:"plan-pair"},field("Start",from),field("End (optional)",to)));
      row.getEntry=()=>[choice.value,from.value,to.value||from.value];
      dates.append(row);
      if(!a)from.focus();
    }
    for(const row of saved?.entries||[])add(row);
    const upload=el("input",{type:"file",accept:".ics,text/calendar","aria-label":"Import calendar"});
    upload.addEventListener("change",async()=>{
      const f=upload.files[0];if(!f)return;
      if(f.size>1000000){error.textContent="Choose a calendar under 1 MB.";return;}
      try{
        const {rows,skipped}=parseCalendar(await f.text());
        if(!form.isConnected)return;
        let count=0;
        for(const r of rows){
          if(!duplicate(r)&&r[1]>=first.value&&r[2]<=last.value&&dates.children.length<100){add(r);count++;}
        }
        notice.textContent=count+" added for review. "+(skipped+rows.length-count)+" skipped. Check the dates and remove events for other classes.";
      }catch{error.textContent="Calendar could not be read. Add the dates below.";}
      upload.value="";
    });
    const save=button("Save timetable",{type:"submit",icon:"check"});
    const pasted=el("textarea",{class:"input",rows:4,maxlength:20000,"aria-label":"School schedule text",
      placeholder:"Monday to Friday 7:50 am to 2:05 pm\nHoliday 25 December 2026"});
    const read=el("p",{class:"small muted",role:"status"});
    const apply=button("Fill from text",{variant:"secondary",size:"small",onClick:()=>{
      const draft=extractText(pasted.value);
      let added=0;
      if(draft.days.length)days.forEach((item,i)=>{item.checked=draft.days.includes(i+1);});
      if(draft.times.length)[start.value,end.value]=draft.times;
      for(const r of draft.rows){
        if(!duplicate(r)&&r[1]>=first.value&&r[2]<=last.value&&dates.children.length<100){add(r);added++;}
      }
      read.textContent=[draft.days.length?"Weekdays filled.":"",draft.times.length?"Hours filled.":"",added+" calendar entries added.",
       (draft.skipped+draft.rows.length-added)+" lines skipped. Verify all fields for this class. Nothing is saved yet."].filter(Boolean).join(" ");
    }});
    const form=el("form",{class:"plan-form"},
      el("p",{class:"muted",text:p.alias+" · "+gradeLabel(p.grade)+" · "+(app.state.schools.find(s=>s.id===p.school_id)?.name||"")}),
      el("div",{class:"plan-pair"},field("From",first),field("Through",last)),
      el("details",{class:"plan-paste"},el("summary",{text:"Paste a timetable or calendar"}),
        el("p",{class:"small muted",text:"Paste this class’s school days, hours or holiday dates. Use one item per line and include the year for dates."}),pasted,apply,read),
      el("fieldset",{},el("legend",{class:"field-label",text:"Regular school days"}),el("div",{class:"plan-week"},days.map((item,i)=>el("label",{},item,el("span",{text:week[i]}))))),
      el("div",{class:"plan-pair"},field("Start time (IST)",start),field("End time (IST)",end)),
      el("div",{},el("strong",{text:"Calendar dates"}),el("p",{class:"small muted",text:"Add days that differ from the weekly timetable. Exams are checked separately."})),
      el("details",{},el("summary",{text:"Import a school calendar (.ics)"}),el("p",{class:"small muted",text:"Use this class’s calendar. Only clearly labelled, non-repeating all-day events are read. Review each entry before saving."}),upload,notice),
      dates,button("Add date or break",{variant:"secondary",size:"small",icon:"plus",onClick:()=>add()}),
      el("p",{class:"small muted",text:"Saved in this browser. Only days, times and event types are sent with schedule checks. The original file stays on your device."}),
      error);
    const dialog=openDialog("Timetable & calendar",form);
    function commit(timetable){
      if(!app.state.profiles.includes(p)){error.textContent="This profile changed. Close and reopen the timetable.";return;}
      dialog.close();
      app.setProfiles(app.state.profiles.map(row=>row===p?{...row,timetable}:row));
      toast(timetable?"Timetable saved for "+p.alias+".":"Timetable removed.");
    }
    const actions=el("div",{class:"button-row"});
    if(saved)actions.append(button("Remove schedule",{variant:"quiet",onClick:e=>{
      if(e.currentTarget.dataset.sure)commit(undefined);
      else{e.currentTarget.dataset.sure="yes";e.currentTarget.textContent="Confirm removal";}
    }}));
    actions.append(save);
    form.append(actions);
    form.addEventListener("submit",e=>{
      e.preventDefault();
      const entries=[...dates.children].map(r=>r.getEntry());
      const selected=days.filter(x=>x.checked).map(x=>Number(x.value));
      const t=readTable({first:first.value,last:last.value,days:selected,start:start.value||null,end:end.value||null,entries});
      if(!t){
        error.textContent=(!entries.length&&!selected.length)?"Choose regular school days or add a calendar entry.":end.value&&(!start.value||end.value<=start.value)?"Check the start and end times.":"Check the dates. Use one school year and keep all entries within it.";
        return;
      }
      commit(t);
    });
  }});
}

// A preview only. The original timetable text never leaves this browser.
function extractText(raw){
  const data=raw.replace(/[–—]/g,"-").slice(0,20000);
  const result={days:[],rows:[],times:[],skipped:0};
  const weekdays=["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"];
  const months="jan feb mar apr may jun jul aug sep oct nov dec".split(" ");
  const number=n=>String(n).padStart(2,"0");
  const asDay=m=>{
    if(m[1])return m[1];
    const month=m[3]?Number(m[3]):months.indexOf(m[4].slice(0,3).toLowerCase())+1;
    return [m[5],number(month),number(m[2])].join("-");
  };
  const asClock=([,h,m,s])=>{
    if(!s)return +h>12||h.startsWith("0")?number(h)+":"+m:null;
    if(+h<1||+h>12)return null;
    return number(Number(h)%12+(s.toLowerCase()==="p"?12:0))+":"+m;
  };
  const ranges=[],hours=[];
  for(const line of data.split(/[\n;]+/).map(x=>x.trim()).filter(Boolean)){
    if(/\b(?:except|only|alternate|tentative|cancel\w*|postponed|revised|optional|restricted|homework|fee|office|bus|staff|teacher|not|no longer|begins|ends|until further|subject to|special|remedial)\b/i.test(line)){
      result.skipped++;continue;
    }
    const dates=Array.from(line.matchAll(/\b(20\d\d-\d\d-\d\d)\b|\b(\d{1,2})(?:st|nd|rd|th)?(?:[./-](\d{1,2})[./-]|\s+([a-z]{3,9})\s+)(20\d\d)\b/gi));
    const types=[[/\b(?:holiday|vacation|winter break|summer break|school closed|no school)\b/i,"closed"],[/\b(?:working day|school reopens)\b/i,"working"],[/\bonline classes\b/i,"remote"],[/\b(?:exam|examination)\b/i,"exam"]].filter(([rx])=>rx.test(line));
    if(types.length||dates.length){
      if(types.length===1&&dates.length>0&&dates.length<=2){
        const a=asDay(dates[0]),b=asDay(dates.at(-1));
        const between=line.slice(dates[0].index+dates[0][0].length,dates.at(-1).index);
        if(valid(a)&&valid(b)&&b>=a&&(dates.length===1||/^\s*(?:-|to|through)\s*$/i.test(between))){
          result.rows.push([types[0][1],a,b,line.slice(0,100)]);continue;
        }
      }
      result.skipped++;continue;
    }
    const range=line.match(/\b(mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)\s*(?:to|through|-)\s*(mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)\b/i);
    const times=Array.from(line.matchAll(/\b([01]?\d|2[0-3]):([0-5]\d)(?:\s*([ap])\.?m\.?)?(?!\w)/gi));
    if(range){
      const [a,b]=range.slice(1).map(d=>weekdays.findIndex(v=>v.toLowerCase().startsWith(d.toLowerCase()))+1);
      if(a&&b>=a)ranges.push(Array.from({length:b-a+1},(_,i)=>a+i));
    }
    if(times.length===2){
      const [a,b]=times.map(asClock);
      if(a&&b&&a<b)hours.push([a,b]);
    }
    if(!range&&times.length!==2)result.skipped++;
  }
  if(ranges.length===1)result.days=ranges[0];
  if(hours.length===1)result.times=hours[0];
  return result;
}

