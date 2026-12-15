const pages=["dashboard","resumes","ats","match","history"];let selectedFiles=[];let toastTimer;
const $=s=>document.querySelector(s);const $$=s=>[...document.querySelectorAll(s)];
function notify(message){const t=$("#toast");t.textContent=message;t.classList.add("show");clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove("show"),2600)}
function showPage(name){pages.forEach(p=>$("#page-"+p).classList.toggle("active-page",p===name));$$(".nav-item").forEach(b=>b.classList.toggle("active",b.dataset.page===name));$("#crumb").textContent=name==="ats"?"ATS Checker":name==="match"?"Match a Job":name==="history"?"Match History":name==="resumes"?"My Resumes":"Dashboard";$("#sidebar").classList.remove("open");window.scrollTo({top:0,behavior:"smooth"})}
$$(".nav-item").forEach(b=>b.addEventListener("click",()=>showPage(b.dataset.page)));$$("[data-go]").forEach(b=>b.addEventListener("click",()=>showPage(b.dataset.go)));$("#menuToggle").addEventListener("click",()=>$("#sidebar").classList.toggle("open"));$("#year").textContent=new Date().getFullYear();
$("#resumeFiles").addEventListener("change",e=>{selectedFiles=[...e.target.files];$("#selectedFiles").textContent=selectedFiles.length?selectedFiles.map(f=>f.name).join(" · "):"No files selected";$("#uploadButton").disabled=!selectedFiles.length});
$("#uploadButton").addEventListener("click",()=>{notify("Frontend preview only: secure upload API is not connected yet.");});
$("#runAts").addEventListener("click",()=>{if(!$("#atsResume").value&&!$("#atsFile").files.length){notify("Choose a saved resume or upload a file first.");return}notify("ATS analysis API is not connected yet.");});
$("#runMatch").addEventListener("click",()=>{if(!$("#matchResume").selectedOptions.length){notify("Select at least one resume.");return}if(!$("#jobDescription").value.trim()){notify("Paste the job description first.");return}notify("Job matching API is not connected yet.");});

/* Supabase connection settings: replace these two placeholders with your project's URL and public anon key. */
const SUPABASE_URL = "https://kzhlrzcgfekqyzogufkf.supabase.co";
const SUPABASE_ANON_KEY = "sb_publishable_aIAcrXqgElInu5I4KJ_a6Q_JdecDsJ2";
let supabaseClient = null;
let activeSession = null;
async function connectSupabase() {
  if (SUPABASE_URL.includes("YOUR_PROJECT_REF") || SUPABASE_ANON_KEY.includes("YOUR_SUPABASE")) {
    notify("Add your Supabase URL and public anon key in script.js before using sign-in.");
    return;
  }
  supabaseClient = window.supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
    auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true, flowType: "pkce" }
  });
  const { data, error } = await supabaseClient.auth.getSession();
  if (error) { notify(error.message); return; }
  activeSession = data.session;
  if (activeSession) await loadPrivateWorkspace();
  supabaseClient.auth.onAuthStateChange(async (_event, session) => {
    activeSession = session;
    if (session) await loadPrivateWorkspace();
  });
}
async function loadPrivateWorkspace() {
  const response = await fetch("/api/me", { headers: { Authorization: "Bearer " + activeSession.access_token } });
  if (!response.ok) { notify("Sign-in session could not be verified."); return; }
  const user = await response.json();
  const profile = document.querySelector(".profile strong");
  if (profile) profile.textContent = user.email || "Signed in";
  notify("Signed in successfully. API workspace connection is ready for integration.");
}
connectSupabase();

/* Sign-in wiring for the Supabase project configured above. */
const loginForm = document.querySelector("#loginForm");
const loginStatus = document.querySelector("#loginStatus");
function loginMessage(message, isError=false) {
  loginStatus.textContent = message;
  loginStatus.classList.toggle("error", isError);
}
function toggleLogin(show) {
  document.querySelector("#loginPanel").hidden = !show;
  document.querySelector(".app-shell").style.visibility = show ? "hidden" : "visible";
}
async function verifyLogin(session) {
  if (!session) { toggleLogin(true); return; }
  activeSession = session;
  const response = await fetch("/api/me", {headers:{Authorization:"Bearer "+session.access_token}});
  if (!response.ok) { loginMessage("Session verification failed. Please sign in again.", true); toggleLogin(true); return; }
  toggleLogin(false);
  loginMessage("Signed in.");
}
if (supabaseClient && loginForm) {
  supabaseClient.auth.getSession().then(({data})=>verifyLogin(data.session));
  supabaseClient.auth.onAuthStateChange((_event,session)=>{verifyLogin(session)});
  loginForm.addEventListener("submit",async event=>{
    event.preventDefault();
    const button=loginForm.querySelector("button[type=submit]");button.disabled=true;
    try {
      const {data,error}=await supabaseClient.auth.signInWithPassword({
        email:document.querySelector("#loginEmail").value.trim(),
        password:document.querySelector("#loginPassword").value
      });
      if(error) throw error;
      await verifyLogin(data.session);
    } catch(error) { loginMessage(error.message||"Could not sign in.",true); }
    finally { button.disabled=false; }
  });
  document.querySelector("#googleLogin").addEventListener("click",async()=>{
    const {error}=await supabaseClient.auth.signInWithOAuth({provider:"google",options:{redirectTo:window.location.origin}});
    if(error) loginMessage(error.message,true);
  });
} else if(loginForm) {
  toggleLogin(true);
  loginMessage("Configure the Supabase URL and public anon key in script.js first.",true);
}
