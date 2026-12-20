/* Cognito public-client authorization-code flow with S256 PKCE.
 * Access tokens authenticate APIs. The ID token is used for display only.
 */
const SESSION_KEY="kal-subah.auth.v1";
const PENDING_KEY="kal-subah.oauth.v1";
const RETRY_KEY="kal-subah.auth-route.v1";
let config={},session=null,refreshFlight=null;
const storage={
  read(key){try{return JSON.parse(sessionStorage.getItem(key)||"null");}catch{return null;}},
  write(key,value){try{sessionStorage.setItem(key,JSON.stringify(value));return true;}catch{return false;}},
  remove(key){try{sessionStorage.removeItem(key);}catch{}}
};
function base64url(bytes) {
  let s=""; for(const b of bytes) s+=String.fromCharCode(b);
  return btoa(s).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,"");
}
function randomString(){const bytes=new Uint8Array(48);crypto.getRandomValues(bytes);return base64url(bytes);}
function payload(token) {
  try {const s=token.split(".")[1].replace(/-/g,"+").replace(/_/g,"/");return JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(s.padEnd(Math.ceil(s.length/4)*4,"=")),c=>c.charCodeAt(0))));}catch{return {};}
}
function domain(){
  let u;try{u=new URL(config.cognito_domain);}catch{throw new Error("Cognito sign-in is not configured. Check the public deployment settings.");}
  if(u.protocol!=="https:"||u.username||u.password) throw new Error("Cognito must use a valid HTTPS hosted UI domain.");
  return u.origin;
}
function redirectURI(){return window.location.origin+"/";}
async function tokenRequest(body){
  const response=await fetch(domain()+"/oauth2/token",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:new URLSearchParams(body),cache:"no-store",credentials:"omit"});
  let data;try{data=await response.json();}catch{throw new Error("The sign-in provider returned an unreadable response.");}
  if(!response.ok) throw new Error(data.error_description||data.error||"Sign-in could not be completed.");
  if(!data.access_token) throw new Error("The sign-in provider did not return an access token.");
  return data;
}
function saveTokens(data) {
  session={access_token:data.access_token,id_token:data.id_token||session?.id_token||"",refresh_token:data.refresh_token||session?.refresh_token||"",expires_at:Date.now()+Number(data.expires_in||3600)*1000};
  storage.write(SESSION_KEY,session);
}
export const auth={
  async configure(runtime) {
    config=runtime; session=storage.read(SESSION_KEY);
    if(config.auth_mode!=="cognito"){session=null;storage.remove(SESSION_KEY);return;}
    const params=new URLSearchParams(location.search),code=params.get("code"),oauthError=params.get("error");
    if(!code&&!oauthError) return;
    const pending=storage.read(PENDING_KEY); storage.remove(PENDING_KEY);
    const restore=storage.read(RETRY_KEY)||"today";storage.remove(RETRY_KEY);
    history.replaceState({},document.title,location.pathname+"#"+restore);
    if(oauthError) throw new Error("Sign-in was not completed: "+(params.get("error_description")||oauthError));
    if(!pending||!params.get("state")||pending.state!==params.get("state")||Date.now()-pending.created_at>600000) throw new Error("This sign-in request expired or did not match this browser. Please sign in again.");
    const data=await tokenRequest({grant_type:"authorization_code",client_id:config.client_id,code,redirect_uri:pending.redirect_uri,code_verifier:pending.verifier});
    saveTokens(data);
  },
  get mode(){return config.auth_mode;},
  get user(){
    if(config.auth_mode==="local"&&config.local_admin_token) return {authenticated:true,reviewer:true,local:true,name:"Local reviewer",email:"",groups:["reviewers"]};
    if(!session?.access_token) return {authenticated:false,reviewer:false,local:false,name:"",email:"",groups:[]};
    const access=payload(session.access_token),id=payload(session.id_token||"");
    const groups=access["cognito:groups"]||[];
    return {authenticated:true,reviewer:groups.includes("reviewers"),local:false,name:id.given_name||id.name||id.email||access.username||"Your account",email:id.email||"",groups};
  },
  async signIn(route="today"){
    if(config.auth_mode!=="cognito") throw new Error("Account sign-in is available after Cognito is configured.");
    if(!config.client_id) throw new Error("The Cognito app client ID is missing.");
    if(!crypto?.subtle) throw new Error("Secure sign-in needs HTTPS or localhost.");
    const verifier=randomString(),state=randomString();
    const challenge=base64url(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(verifier))));
    const pending={state,verifier,redirect_uri:redirectURI(),created_at:Date.now()};
    if(!storage.write(PENDING_KEY,pending)) throw new Error("Session storage is unavailable. Enable it to sign in securely.");
    storage.write(RETRY_KEY,route);
    const url=new URL(domain()+"/oauth2/authorize");
    url.search=new URLSearchParams({response_type:"code",client_id:config.client_id,redirect_uri:pending.redirect_uri,scope:"openid email profile aws.cognito.signin.user.admin",state,code_challenge:challenge,code_challenge_method:"S256"}).toString();
    location.assign(url.href);
  },
  async accessToken(){
    if(config.auth_mode!=="cognito") return null;
    if(!session?.access_token) throw Object.assign(new Error("Sign in to use this feature."),{status:401});
    if(session.expires_at>Date.now()+45000) return session.access_token;
    if(!session.refresh_token){this.clear();throw Object.assign(new Error("Your session expired. Please sign in again."),{status:401});}
    if(!refreshFlight) refreshFlight=tokenRequest({grant_type:"refresh_token",client_id:config.client_id,refresh_token:session.refresh_token}).then(saveTokens).catch(error=>{this.clear();throw error;}).finally(()=>{refreshFlight=null;});
    await refreshFlight;return session.access_token;
  },
  async headers(){
    if(config.auth_mode==="local"&&config.local_admin_token) return {"x-local-admin":config.local_admin_token};
    const token=await this.accessToken();if(!token) throw Object.assign(new Error("Authenticated access is not configured."),{status:401});
    return {Authorization:"Bearer "+token};
  },
  clear(){session=null;storage.remove(SESSION_KEY);},
  signOut(){
    this.clear();
    if(config.auth_mode==="cognito"&&config.client_id){
      const url=new URL(domain()+"/logout");url.search=new URLSearchParams({client_id:config.client_id,logout_uri:redirectURI()}).toString();location.assign(url.href);
    }
  }
};
