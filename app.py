import io
import math
import os
import re
import uuid
from collections import Counter

import pdfplumber
import pandas as pd
import streamlit as st
from supabase import create_client

st.set_page_config(page_title="ResumeMatch AI", page_icon="🎯", layout="wide")

st.markdown("""
<style>
:root { --ink:#172554; --muted:#64748b; --accent:#6257d9; --line:#e7eaf2; }
#MainMenu, footer, [data-testid="stDecoration"], [data-testid="stStatusWidget"] {display:none !important;}
header {background:transparent !important;}
.stApp {background:linear-gradient(180deg,#f8f9fd 0%,#f2f4fa 100%); color:var(--ink);}
.block-container {padding:2.2rem 2rem 3rem; max-width:1160px;}
.hero {padding:2rem 2.2rem; border:1px solid rgba(255,255,255,.18); border-radius:22px;
color:white; background:linear-gradient(120deg,#111d42 0%,#343b82 55%,#7165df 100%);
box-shadow:0 18px 45px rgba(35,43,100,.16); margin-bottom:1.7rem;}
.hero h1 {color:white; font-size:2.1rem; font-weight:750; letter-spacing:-.04em; margin:0;}
.hero p {color:#e4e8ff; font-size:1rem; margin:.55rem 0 0;}
h1,h2,h3 {color:var(--ink); letter-spacing:-.025em;}
.workspace-heading {display:flex;justify-content:space-between;align-items:center;margin:.4rem 0 1.5rem;}
.workspace-heading h1 {font-size:2rem;font-weight:760;margin:.2rem 0 .35rem;}
.workspace-heading p {color:#64748b;margin:0;font-size:1rem;}
.eyebrow,.section-label {font-size:.72rem;letter-spacing:.12em;font-weight:750;color:#7165df;}
.section-label {margin:1.7rem 0 .8rem;}
.feature-card {background:#fff;border:1px solid #e7eaf2;border-radius:18px;padding:1.35rem 1.4rem;min-height:170px;box-shadow:0 8px 24px rgba(20,32,70,.045);}
.feature-card h3 {font-size:1.12rem;margin:.75rem 0 .4rem;}
.feature-card p {font-size:.91rem;line-height:1.55;color:#64748b;margin:0;}
.feature-icon {width:42px;height:42px;border-radius:13px;background:#f0efff;display:flex;align-items:center;justify-content:center;font-size:1.35rem;}
[data-testid="stMetricLabel"] {font-weight:600;color:#64748b;}
[data-testid="stMetricValue"] {font-weight:760;color:#172554;}
p, label, .stCaption {color:#475569;}
[data-testid="stTabs"] button {font-weight:600;}
[data-testid="stTabs"] button[aria-selected="true"] {color:var(--accent);}
[data-testid="stMetric"] {background:rgba(255,255,255,.92); padding:18px 20px;
border:1px solid var(--line); border-radius:16px; box-shadow:0 5px 18px rgba(20,32,70,.04);}
[data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea {
border:1px solid #dce1ed; border-radius:11px; background:#fff;
}
div.stButton > button, div.stDownloadButton > button, a[data-testid="stLinkButton"] {
border-radius:11px; font-weight:650; transition:all .15s ease;
}
div.stButton > button[kind="primary"] {background:linear-gradient(110deg,#5145cd,#7165df);
border:0; color:white; box-shadow:0 5px 14px rgba(81,69,205,.18);}
div.stButton > button[kind="primary"]:hover {background:#4035b5; border:0; transform:translateY(-1px);}
[data-testid="stSidebar"] {background:#fff; border-right:1px solid var(--line);}
[data-testid="stSidebar"] .block-container {padding:1.5rem 1rem;}
hr {border-color:var(--line);}
</style>
""", unsafe_allow_html=True)

BUCKET = "resumes"
STOP_WORDS = set("""a about above after again against all am an and any are as at be because been before being below between both but by can could did do does doing down during each few for from further had has have having he her here hers herself him himself his how i if in into is it its itself just me more most my myself no nor not of off on once only or other our ours ourselves out over own same she should so some such than that the their theirs them themselves then there these they this those through to too under until up very was we were what when where which while who whom why will with would you your yours yourself yourselves""".split())

def make_client():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_ANON_KEY")
    if not url or not key:
        st.error("Missing SUPABASE_URL or SUPABASE_ANON_KEY in Render environment variables.")
        st.stop()
    return create_client(url, key)

if "supabase_client" not in st.session_state:
    st.session_state.supabase_client = make_client()
sb = st.session_state.supabase_client

def save_session(session):
    st.session_state.access_token = session.access_token
    st.session_state.refresh_token = session.refresh_token
    st.session_state.user_id = session.user.id
    st.session_state.user_email = session.user.email

def current_user():
    # Streamlit reruns this script after button clicks. The Supabase client
    # is kept in session_state and already holds the session established at
    # sign-in; do not call set_session on every rerun because that can reuse
    # a rotated refresh token and accidentally clear a valid login.
    return bool(
        st.session_state.get("user_id")
        and st.session_state.get("access_token")
        and st.session_state.get("refresh_token")
    )

def extract_text(name, data):
    if name.lower().endswith(".pdf"):
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    return data.decode("utf-8", errors="ignore")

def rank_resumes(resumes, jd):
    names = list(resumes)
    docs = [resumes[n] for n in names] + [jd]
    tokenized = [[t for t in re.findall(r"(?u)\b\w\w+\b", d.lower()) if t not in STOP_WORDS] for d in docs]
    terms = [Counter(tuple(ts[i:i+s]) for s in (1, 2) for i in range(len(ts)-s+1)) for ts in tokenized]
    dfreq = Counter(term for doc in terms for term in doc)
    if not dfreq:
        raise ValueError("No searchable terms found.")
    n = len(docs)
    idf = {t: math.log((1+n)/(1+f))+1 for t, f in dfreq.items()}
    vectors = []
    for doc in terms:
        weights = {t: c*idf[t] for t, c in doc.items()}
        norm = math.sqrt(sum(v*v for v in weights.values()))
        vectors.append({t: v/norm for t, v in weights.items()} if norm else {})
    jdvec = vectors[-1]
    scores = [sum(v*jdvec.get(t, 0) for t, v in vec.items()) for vec in vectors[:-1]]
    return pd.DataFrame({"Resume": names, "Match %": [round(x*100, 1) for x in scores]}).sort_values("Match %", ascending=False).reset_index(drop=True)

def sign_out():
    try:
        sb.auth.sign_out()
    except Exception:
        pass
    for key in ("access_token", "refresh_token", "user_id", "user_email"):
        st.session_state.pop(key, None)
    st.rerun()

st.markdown('<div class="hero"><h1>🎯 ResumeMatch AI</h1><p>Find the right resume for every opportunity.</p></div>', unsafe_allow_html=True)

if not current_user():
    _, panel, _ = st.columns([1, 1.2, 1])
    with panel:
        st.subheader("Welcome")
        st.write("Sign in to manage your private resume library and match your experience to jobs.")
        tab_login, tab_signup, tab_reset = st.tabs(["Sign in", "Create account", "Reset password"])
        with tab_login:
            with st.form("login_form"):
                email = st.text_input("Email", key="login_email")
                password = st.text_input("Password", type="password", key="login_password")
                submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)
            if submitted:
                try:
                    result = sb.auth.sign_in_with_password({"email": email.strip(), "password": password})
                    if result.session:
                        save_session(result.session)
                        st.rerun()
                    st.info("Check your email to confirm your account, then sign in.")
                except Exception as exc:
                    st.error(f"Sign in failed: {exc}")
        with tab_signup:
            with st.form("signup_form"):
                new_email = st.text_input("Email", key="signup_email")
                new_password = st.text_input("Create password", type="password", key="signup_password")
                confirm_password = st.text_input("Confirm password", type="password")
                create = st.form_submit_button("Create account", type="primary", use_container_width=True)
            if create:
                if new_password != confirm_password:
                    st.error("Passwords do not match.")
                elif len(new_password) < 8:
                    st.error("Use a password with at least 8 characters.")
                else:
                    try:
                        result = sb.auth.sign_up({"email": new_email.strip(), "password": new_password})
                        if result.session:
                            save_session(result.session)
                            st.rerun()
                        st.success("Account created. Check your email for the confirmation link, then sign in.")
                    except Exception as exc:
                        st.error(f"Account creation failed: {exc}")
        with tab_reset:
            reset_email = st.text_input("Account email", key="reset_email")
            if st.button("Send reset link", use_container_width=True):
                try:
                    sb.auth.reset_password_for_email(reset_email.strip(), options={"redirect_to": os.getenv("APP_URL", "https://fayaz3245.online")})
                    st.success("If the account exists, a password reset email will be sent.")
                except Exception as exc:
                    st.error(f"Could not send reset email: {exc}")
        st.divider()
        try:
            oauth = sb.auth.sign_in_with_oauth({"provider": "google", "options": {"redirect_to": os.getenv("APP_URL", "https://fayaz3245.online")}})
            if getattr(oauth, "url", None):
                # Keep OAuth in the same browser tab/session so the PKCE verifier
                # held by this Streamlit session is available on the callback.
                import html
                st.markdown(
                    f'<a href="{html.escape(oauth.url, quote=True)}" target="_self" '
                    'style="display:block;text-align:center;text-decoration:none;'
                    'background:#ffffff;border:1px solid #d8dbea;border-radius:10px;'
                    'padding:0.65rem 1rem;color:#172554;font-weight:600;">'
                    'Continue with Google</a>',
                    unsafe_allow_html=True,
                )
        except Exception as exc:
            st.caption(f"Google sign-in is not available yet: {exc}")
    st.stop()

user_id = st.session_state.user_id
st.sidebar.success(f"Signed in as {st.session_state.get('user_email', 'User')}")
if st.sidebar.button("Sign out", use_container_width=True):
    sign_out()

page = st.sidebar.radio("Workspace", ["Dashboard", "My Resumes", "Match a Job", "Match History"], index=["Dashboard", "My Resumes", "Match a Job", "Match History"].index(st.session_state.get("dashboard_page", "Dashboard")) if st.session_state.get("dashboard_page", "Dashboard") in ["Dashboard", "My Resumes", "Match a Job", "Match History"] else 0)
st.session_state["dashboard_page"] = page

def get_resumes():
    return sb.table("resume_records").select("id,filename,storage_path,extracted_text,created_at").eq("user_id", user_id).order("created_at", desc=True).execute().data or []

if page == "Dashboard":
    records = get_resumes()
    history = sb.table("match_results").select("id,created_at").eq("user_id", user_id).order("created_at", desc=True).execute().data or []
    st.markdown("""
    <div class="workspace-heading">
      <div><div class="eyebrow">YOUR WORKSPACE</div><h1>Good to see you again 👋</h1>
      <p>Make every application stronger with a resume built for the role.</p></div>
    </div>
    """, unsafe_allow_html=True)
    a, b, c = st.columns(3)
    a.metric("Saved resumes", len(records))
    b.metric("Matches completed", len(history))
    c.metric("Account status", "Active")
    st.markdown("<div class='section-label'>GET STARTED</div>", unsafe_allow_html=True)
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("""<div class="feature-card"><div class="feature-icon">📄</div>
        <h3>Build your resume library</h3><p>Keep your resumes in one private place and reuse them whenever you apply for a job.</p></div>""", unsafe_allow_html=True)
        if st.button("Open my resumes →", key="dash_resumes", type="primary", use_container_width=True):
            st.session_state["dashboard_page"] = "My Resumes"
            st.rerun()
    with right:
        st.markdown("""<div class="feature-card"><div class="feature-icon">🎯</div>
        <h3>Find your best job match</h3><p>Compare your resume with a job description and see which resume is the closest fit.</p></div>""", unsafe_allow_html=True)
        if st.button("Match a job →", key="dash_match", type="primary", use_container_width=True):
            st.session_state["dashboard_page"] = "Match a Job"
            st.rerun()
    st.markdown("<div class='section-label'>RECENT ACTIVITY</div>", unsafe_allow_html=True)
    if history:
        st.caption(f"You have {len(history)} saved matching result(s). Open Match History to review them.")
    else:
        st.info("No matches yet. Start by matching one of your resumes to a job description.")

elif page == "My Resumes":
    st.subheader("My Resumes")
    st.caption("Only you can view and manage the resumes saved to your account.")
    uploaded = st.file_uploader("Add PDF or TXT resumes", type=["pdf", "txt"], accept_multiple_files=True, key="library_upload")
    if st.button("Save uploaded resumes", type="primary"):
        if not uploaded:
            st.warning("Choose at least one file first.")
        else:
            added = 0
            for file in uploaded:
                data = file.getvalue()
                extracted = extract_text(file.name, data)
                if not extracted.strip():
                    st.warning(f"Could not extract text from {file.name}.")
                    continue
                safe = re.sub(r"[^A-Za-z0-9._-]", "_", file.name)
                path = f"{user_id}/{uuid.uuid4()}_{safe}"
                mime = "application/pdf" if file.name.lower().endswith(".pdf") else "text/plain"
                sb.storage.from_(BUCKET).upload(path, data, file_options={"content-type": mime, "upsert": "false"})
                sb.table("resume_records").insert({"user_id": user_id, "filename": file.name, "storage_path": path, "extracted_text": extracted, "session_id": str(uuid.uuid4())}).execute()
                added += 1
            st.success(f"Saved {added} resume(s).")
            st.rerun()
    records = get_resumes()
    if not records:
        st.info("Your resume library is empty. Upload a PDF or TXT file above.")
    for record in records:
        left, right = st.columns([5, 1])
        left.write(f"📄 **{record['filename']}**")
        if right.button("Delete", key=f"delete_{record['id']}"):
            sb.storage.from_(BUCKET).remove([record["storage_path"]])
            sb.table("resume_records").delete().eq("id", record["id"]).eq("user_id", user_id).execute()
            st.success("Resume deleted.")
            st.rerun()

elif page == "Match a Job":
    st.subheader("Match resumes to a job")
    records = get_resumes()
    if not records:
        st.info("Add resumes in My Resumes before matching.")
    else:
        selected = st.multiselect("Choose saved resumes", options=[r["id"] for r in records], default=[r["id"] for r in records], format_func=lambda x: next((r["filename"] for r in records if r["id"] == x), x))
        new_files = st.file_uploader("Or add new resumes for this match (optional)", type=["pdf", "txt"], accept_multiple_files=True)
        jd = st.text_area("Paste the job description", height=230)
        if st.button("Find best match", type="primary"):
            if not jd.strip():
                st.warning("Paste a job description first.")
            elif not selected and not new_files:
                st.warning("Select or upload at least one resume.")
            else:
                try:
                    resume_texts = {}
                    for record in records:
                        if record["id"] in selected:
                            resume_texts[record["filename"]] = record.get("extracted_text") or ""
                    for file in new_files or []:
                        data = file.getvalue()
                        extracted = extract_text(file.name, data)
                        if not extracted.strip():
                            continue
                        safe = re.sub(r"[^A-Za-z0-9._-]", "_", file.name)
                        path = f"{user_id}/{uuid.uuid4()}_{safe}"
                        mime = "application/pdf" if file.name.lower().endswith(".pdf") else "text/plain"
                        sb.storage.from_(BUCKET).upload(path, data, file_options={"content-type": mime, "upsert": "false"})
                        sb.table("resume_records").insert({"user_id": user_id, "filename": file.name, "storage_path": path, "extracted_text": extracted, "session_id": str(uuid.uuid4())}).execute()
                        resume_texts[file.name] = extracted
                    if not resume_texts:
                        st.error("No readable resume text found.")
                    else:
                        result = rank_resumes(resume_texts, jd)
                        sb.table("match_results").insert({"user_id": user_id, "session_id": str(uuid.uuid4()), "job_description": jd, "results": result.to_dict(orient="records")}).execute()
                        st.success(f"Top match: {result.iloc[0]['Resume']} — {result.iloc[0]['Match %']}%")
                        st.dataframe(result, use_container_width=True, hide_index=True)
                        st.bar_chart(result.set_index("Resume"))
                except Exception as exc:
                    st.error(f"Could not complete matching: {exc}")

else:
    st.subheader("Match History")
    history = sb.table("match_results").select("id,job_description,results,created_at").eq("user_id", user_id).order("created_at", desc=True).execute().data or []
    if not history:
        st.info("Your completed matches will appear here.")
    for item in history:
        title = (item.get("job_description") or "Job description").strip().replace("\n", " ")
        with st.expander(f"Match · {title[:75]}"):
            st.caption(f"Created: {item.get('created_at') or 'Date unavailable'}")
            st.dataframe(pd.DataFrame(item.get("results") or []), use_container_width=True, hide_index=True)
