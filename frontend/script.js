const pages=["dashboard","resumes","ats","match","history"];let selectedFiles=[];let toastTimer;
const $=s=>document.querySelector(s);const $$=s=>[...document.querySelectorAll(s)];
function notify(message){const t=$("#toast");t.textContent=message;t.classList.add("show");clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove("show"),2600)}
function showPage(name){pages.forEach(p=>$("#page-"+p).classList.toggle("active-page",p===name));$(".nav-item").forEach(b=>b.classList.toggle("active",b.dataset.page===name));$("#crumb").textContent=name==="ats"?"ATS Checker":name==="match"?"Match a Job":name==="history"?"Match History":name==="resumes"?"My Resumes":"Dashboard";$("#sidebar").classList.remove("open");window.scrollTo({top:0,behavior:"smooth"})}
$$(".nav-item").forEach(b=>b.addEventListener("click",()=>showPage(b.dataset.page)));$$("[data-go]").forEach(b=>b.addEventListener("click",()=>showPage(b.dataset.go)));$("#menuToggle").addEventListener("click",()=>$("#sidebar").classList.toggle("open"));$("#workspaceHome").addEventListener("click",()=>showPage("dashboard"));$("#notificationButton").addEventListener("click",()=>notify("You have no new notifications."));document.querySelector(".more-button").addEventListener("click",async()=>{if(!supabaseClient){notify("Account connection is not ready.");return}if(!confirm("Do you want to sign out?"))return;const {error}=await supabaseClient.auth.signOut();if(error){notify(error.message);return}activeSession=null;toggleLogin(true);loginMessage("You have signed out.");});$("#year").textContent=new Date().getFullYear();$("#atsCount").textContent="—";
async function loadAtsHistory() {
  const list=$("#atsHistoryList");
  try {
    const history=await apiRequest("/api/ats-history");
    $("#atsCount").textContent=String(history.length);
    if(!history.length){
      list.className="empty-state";
      list.innerHTML='<div class="empty-icon">◉</div><strong>No ATS checks yet</strong><p>Your saved ATS reviews will appear here.</p>';
      return;
    }
    list.className="resume-list";
    list.innerHTML=history.map(item=>{
      const date=item.created_at?new Date(item.created_at).toLocaleString():"Saved ATS check";
      const checks=Array.isArray(item.checks)?item.checks:[];
      return `<article class="panel"><div class="form-footer"><strong>${escapeHtml(date)}</strong><strong class="score-badge">${Number(item.score)||0}% ATS score</strong></div><p class="muted">${checks.filter(check=>check.passed).length} of ${checks.length} checks passed</p></article>`;
    }).join("");
  } catch(error) { notify(error.message); }
}

$("#resumeFiles").addEventListener("change",e=>{selectedFiles=[...e.target.files];$("#selectedFiles").textContent=selectedFiles.length?selectedFiles.map(f=>f.name).join(" · "):"No files selected";$("#uploadButton").disabled=!selectedFiles.length});
async function apiRequest(path, options={}) {
  if (!activeSession?.access_token) throw new Error("Please sign in again.");
  const response = await fetch(path, {
    ...options,
    headers: {
      ...(options.headers || {}),
      Authorization: "Bearer " + activeSession.access_token
    }
  });
  const body = await response.json().catch(()=>({}));
  if (!response.ok) throw new Error(body.detail || body.message || "Request failed.");
  return body;
}

async function loadResumes() {
  try {
    const resumes = await apiRequest("/api/resumes");
    const list = $("#resumeList");
    $("#resumeCount").textContent = resumes.length;
    $("#libraryCount").textContent = resumes.length + (resumes.length === 1 ? " file" : " files");
    if (!resumes.length) {
      list.className = "empty-state";
      list.innerHTML = '<div class="empty-icon">▤</div><strong>Your resume library is ready</strong><p>Uploaded resumes will appear here.</p>';
    } else {
      list.className = "resume-list";
      list.innerHTML = resumes.map(item => `
        <article class="panel resume-row">
          <div><strong>${escapeHtml(item.filename)}</strong><small class="muted">${item.created_at ? new Date(item.created_at).toLocaleDateString() : "Saved resume"}</small></div>
          <button class="button button-outline delete-resume" data-id="${item.id}">Delete</button>
        </article>`).join("");
    }
    const options = '<option value="">Select a resume</option>' + resumes.map(item =>
      `<option value="${item.id}">${escapeHtml(item.filename)}</option>`).join("");
    $("#atsResume").innerHTML = options;
    $("#matchResume").innerHTML = resumes.map(item =>
      `<option value="${item.id}">${escapeHtml(item.filename)}</option>`).join("") || '<option disabled>No saved resumes yet</option>';
    $("#resumeList").querySelectorAll(".delete-resume").forEach(button => {
      button.addEventListener("click", () => deleteResume(button.dataset.id));
    });
  } catch (error) { notify(error.message); }
}
async function loadMatchHistory() {
  const list=$("#historyList");
  try {
    const history=await apiRequest("/api/history");
    $("#matchCount").textContent=history.length;
    if(!history.length){
      list.className="empty-state";
      list.innerHTML='<div class="empty-icon">◷</div><strong>No saved matches yet</strong><p>Your completed job comparisons will appear here.</p>';
      return;
    }
    list.className="resume-list";
    list.innerHTML=history.map(item=>{
      const results=Array.isArray(item.results)?item.results:[];
      const date=item.created_at?new Date(item.created_at).toLocaleString():"Saved comparison";
      return `<article class="panel">
        <div class="form-footer"><strong>${escapeHtml(date)}</strong><span class="muted">${results.length} resume(s)</span></div>
        <p>${escapeHtml((item.job_description||"").slice(0,220))}${(item.job_description||"").length>220?"…":""}</p>
        ${results.map(result=>`<div class="resume-row"><strong>${escapeHtml(result.filename||"Resume")}</strong><b>${Number(result.score)||0}% match</b></div>`).join("")}
      </article>`;
    }).join("");
  } catch(error) {
    list.className="panel";
    list.textContent="Could not load match history: "+error.message;
  }
}
function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
}
async function deleteResume(id) {
  if (!confirm("Delete this resume from your private library?")) return;
  try {
    await apiRequest("/api/resumes/" + encodeURIComponent(id), {method:"DELETE"});
    notify("Resume deleted.");
    await loadResumes();
  } catch (error) { notify(error.message); }
}
$("#uploadButton").addEventListener("click", async () => {
  if (!selectedFiles.length) return;
  const button = $("#uploadButton");
  button.disabled = true; button.textContent = "Uploading…";
  try {
    for (const file of selectedFiles) {
      const form = new FormData(); form.append("file", file);
      await apiRequest("/api/resumes", {method:"POST", body:form});
    }
    selectedFiles = []; $("#resumeFiles").value = "";
    $("#selectedFiles").textContent = "No files selected";
    notify("Resume upload completed.");
    await loadResumes();
  } catch (error) { notify(error.message); }
  finally { button.textContent = "Upload selected files"; button.disabled = !selectedFiles.length; }
});
$("#runAts").addEventListener("click",async()=>{
  const resumeId=$("#atsResume").value;
  const file=$("#atsFile").files[0];
  if(!resumeId&&!file){notify("Choose a saved resume or upload a file first.");return}
  const button=$("#runAts"), output=$("#atsResults");
  button.disabled=true; button.textContent="Analyzing…"; output.innerHTML="";
  try {
    const form=new FormData();
    if(resumeId) form.append("resume_id",resumeId);
    else form.append("file",file);
    const result=await apiRequest("/api/ats-check",{method:"POST",body:form});await loadAtsHistory();
    output.innerHTML=`<div class="panel"><h3>ATS Readiness Score: ${result.score}%</h3><p class="muted">Practical resume checks</p><div class="resume-list">${result.checks.map(check=>`<article class="resume-row"><div><strong>${escapeHtml(check.name)}</strong><small class="muted">${check.passed?"Passed":"Needs improvement"}${check.suggestion?" — "+escapeHtml(check.suggestion):""}</small></div><b>${check.passed?"✓":"!"}</b></article>`).join("")}</div><p class="fine-print">${escapeHtml(result.disclaimer)}</p></div>`;
  } catch(error){notify(error.message)}
  finally{button.disabled=false;button.textContent="Check resume"}
});
$("#runMatch").addEventListener("click",async()=>{
  const resumeIds=[...$("#matchResume").selectedOptions].map(option=>option.value).filter(Boolean);
  const jobDescription=$("#jobDescription").value.trim();
  if(!resumeIds.length){notify("Select at least one saved resume.");return}
  if(!jobDescription){notify("Paste the job description first.");return}
  const button=$("#runMatch"), output=$("#matchResults");
  button.disabled=true; button.textContent="Analyzing…"; output.innerHTML="";
  try{
    const data=await apiRequest("/api/match",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({resume_ids:resumeIds,job_description:jobDescription})
    });
    output.innerHTML=(data.results||[]).map(result=>`
      <article class="panel">
        <div class="form-footer"><h3>${escapeHtml(result.filename||"Resume match")}</h3><strong class="score-badge">${Number(result.score)||0}% match</strong></div>
        <h4>Matched keywords (${(result.matched_keywords||[]).length})</h4>
        <p>${(result.matched_keywords||[]).length?(result.matched_keywords||[]).map(word=>`<span class="keyword-chip">${escapeHtml(word)}</span>`).join(" "):"No matching keywords found."}</p>
        <h4>Missing keywords (${(result.missing_keywords||[]).length})</h4>
        <p>${(result.missing_keywords||[]).length?(result.missing_keywords||[]).map(word=>`<span class="keyword-chip missing">${escapeHtml(word)}</span>`).join(" "):"No missing keywords found."}</p>
        <p class="fine-print">Keyword overlap estimate only; review the job requirements and tailor your resume honestly.</p>
      </article>`).join("")||'<div class="panel">No matching results were returned.</div>';
    await loadMatchHistory();
    await loadAtsHistory();
    notify("Job matching completed.");
  }catch(error){notify(error.message);output.innerHTML=`<div class="panel error">${escapeHtml(error.message)}</div>`;}
  finally{button.disabled=false;button.textContent="Analyze match →"}
});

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
  if (!window.supabase || !window.supabase.createClient) {
    loginMessage("Supabase library did not load. Refresh the page and try again.", true);
    return;
  }
  supabaseClient = window.supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
    auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true, flowType: "pkce" }
  });
  setupLoginHandlers();
  const { data, error } = await supabaseClient.auth.getSession();
  if (error) { loginMessage("Could not restore your sign-in session: " + error.message, true); toggleLogin(true); return; }
  await verifyLogin(data.session);
  if (data.session) {
    await loadPrivateWorkspace();
    await loadResumes();
    await loadMatchHistory();
  }
  // Use one auth-state listener. Defer work outside Supabase's auth callback
  // so session refresh and persistence are not blocked by network requests.
  supabaseClient.auth.onAuthStateChange((_event, session) => {
    activeSession = session;
    window.setTimeout(async () => {
      if (session) {
        await verifyLogin(session);
        await loadPrivateWorkspace();
        await loadResumes();
        await loadMatchHistory();
        await loadAtsHistory();
      } else {
        toggleLogin(true);
      }
    }, 0);
  });
}
async function loadPrivateWorkspace() {
  const response = await fetch("/api/me", { headers: { Authorization: "Bearer " + activeSession.access_token } });
  if (!response.ok) { notify("Sign-in session could not be verified."); return; }
  const user = await response.json();
  const profile = document.querySelector(".profile strong");
  if (profile) profile.textContent = user.email || "Signed in";
  // Keep successful sign-in quiet; show notifications only for actions and errors.
}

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
function setupLoginHandlers() {
  if (!loginForm) return;
  loginForm.addEventListener("submit",async event=>{
    event.preventDefault();
    const button=loginForm.querySelector('button[type="submit"]');
    button.disabled=true;
    loginMessage("Signing in…");
    try {
      const {data,error}=await supabaseClient.auth.signInWithPassword({
        email:document.querySelector("#loginEmail").value.trim(),
        password:document.querySelector("#loginPassword").value
      });
      if(error) throw error;
      await verifyLogin(data.session);
    } catch(error) {
      loginMessage(error.message||"Could not sign in.",true);
    } finally {
      button.disabled=false;
    }
  });
  document.querySelector("#googleLogin").addEventListener("click",async()=>{
    loginMessage("Connecting to Google…");
    const {error}=await supabaseClient.auth.signInWithOAuth({
      provider:"google",
      options:{redirectTo:window.location.origin}
    });
    if(error) loginMessage(error.message,true);
  });
}


// Start Supabase only after all login elements and handlers are defined.
connectSupabase();
