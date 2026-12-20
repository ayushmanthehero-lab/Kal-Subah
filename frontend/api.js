import {auth} from "./auth.js";
export class ApiError extends Error {
  constructor(message,status=0,details=null){super(message);this.name="ApiError";this.status=status;this.details=details;}
}
function detailMessage(detail) {
  if(typeof detail==="string") return detail;
  if(Array.isArray(detail)) return detail.map(x=>{const where=Array.isArray(x.loc)?x.loc.filter(p=>p!=="body").join("."):"";return (where?where+": ":"")+(x.msg||"Invalid value");}).join("; ");
  if(detail&&typeof detail==="object") return detail.message||detail.error||JSON.stringify(detail);
  return "";
}
const raw=window.KAL_SUBAH_CONFIG||{};
let base=String(raw.API_BASE||"").replace(/\/+$/,"");
if(base) {
  try {const u=new URL(base);if(!["http:","https:"].includes(u.protocol)||u.username||u.password)base="";}catch{base="";}
}
export const api={
  base,
  async request(path,{method="GET",body,private:privateRoute=false,signal,timeout=45000,_retried=false}={}) {
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort("timeout"),timeout);
    const onAbort=()=>controller.abort();if(signal) signal.addEventListener("abort",onAbort,{once:true});
    try {
      const headers={Accept:"application/json"};
      if(body!==undefined) headers["Content-Type"]="application/json";
      if(privateRoute) Object.assign(headers,await auth.headers());
      let response;
      try {response=await fetch(base+path,{method,headers,body:body!==undefined?JSON.stringify(body):undefined,signal:controller.signal,cache:"no-store",credentials:"omit"});}
      catch(error){if(controller.signal.aborted)throw new ApiError("The request took too long. Your previous result has not been confirmed again.",0);throw new ApiError("We couldn’t reach the server. Check your connection and try again.",0);}
      let data;try{data=await response.json();}catch{throw new ApiError("The server returned an unexpected response. Check the API URL and try again.",response.status);}
      if(response.status===401&&privateRoute&&auth.mode==="local"&&!_retried){
        try{
          const fresh=await fetch(base+"/api/config",{headers:{Accept:"application/json"},cache:"no-store",credentials:"omit"});
          if(fresh.ok){await auth.configure(mergedConfig(await fresh.json()));return this.request(path,{method,body,private:privateRoute,signal,timeout,_retried:true});}
        }catch{}
      }
      if(!response.ok){
        let message=detailMessage(data.detail)||data.message||data.error||"The request could not be completed.";
        if(response.status===403&&!detailMessage(data.detail))message="This account does not have permission for that action. Ask the service administrator to check your access.";
        if(response.status===401){auth.clear();message="Your session is missing or expired. Please sign in again.";}
        throw new ApiError(message,response.status,data);
      }
      return data;
    } finally {clearTimeout(timer);if(signal)signal.removeEventListener("abort",onAbort);}
  },
  get(path,options={}){return this.request(path,options);},
  post(path,body,options={}){return this.request(path,{...options,method:"POST",body});},
  put(path,body,options={}){return this.request(path,{...options,method:"PUT",body});},
  delete(path,options={}){return this.request(path,{...options,method:"DELETE"});}
};
export function mergedConfig(server) {
  const mode=raw.AUTH_MODE||server.auth_mode||"";
  return {...server,auth_mode:mode,cognito_domain:raw.COGNITO_DOMAIN||server.cognito_domain||"",client_id:raw.CLIENT_ID||server.client_id||"",region:raw.REGION||server.region||"",
    local_admin_token:mode==="local"&&server.auth_mode==="local"?server.local_admin_token:undefined};
}

export async function downloadCollectedOriginal(documentId,{scope="admin"}={}) {
  if(!["admin","staff"].includes(scope))throw new Error("Unsupported document access scope.");
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),45000);
  try {
    const response=await fetch(api.base+"/api/"+scope+"/documents/"+encodeURIComponent(documentId)+"/original",{headers:await auth.headers(),signal:controller.signal,cache:"no-store",credentials:"omit"});
    if(!response.ok){
      let data={};try{data=await response.json();}catch{}
      throw new ApiError(detailMessage(data.detail)||"The collected original could not be downloaded.",response.status);
    }
    let url,filename=documentId+".bin",objectUrl=false;
    if((response.headers.get("content-type")||"").includes("application/json")){
      const data=await response.json();const parsed=new URL(data.download_url);
      if(parsed.protocol!=="https:"||parsed.username||parsed.password)throw new Error("The download URL was not a valid secure URL.");
      url=parsed.href;
    }else{
      const disposition=response.headers.get("content-disposition")||"";
      const match=disposition.match(/filename="?([^";]+)"?/i);
      if(match)filename=match[1].replace(/[\\/:*?"<>|]/g,"_");
      url=URL.createObjectURL(await response.blob());objectUrl=true;
    }
    const a=document.createElement("a");a.href=url;a.download=filename;a.rel="noopener noreferrer";a.className="sr-only";document.body.append(a);a.click();a.remove();
    if(objectUrl)setTimeout(()=>URL.revokeObjectURL(url),60000);
  }finally{clearTimeout(timer);}
}
