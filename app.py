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
#MainMenu, footer, [data-testid="stDecoration"], [data-testid="stStatusWidget"] {visibility:hidden;}
header {background:transparent !important;}
.stApp {background:#f6f7fc;}
.block-container {padding-top:2rem; max-width:1180px;}
.hero {padding:1.5rem 1.8rem; border-radius:18px; color:white;
background:linear-gradient(120deg,#172554,#5145cd); margin-bottom:1.2rem;}
.hero h1 {color:white; margin:0;}
.hero p {color:#e0e7ff; margin:.35rem 0 0;}
div.stButton > button[kind="primary"] {background:#5145cd; border:0; border-radius:10px;}
[data-testid="stMetric"] {background:white; padding:16px; border:1px solid #e8eaf2; border-radius:14px;}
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
    if st.session_state.get("access_token") and st.session_state.get("refresh_token"):
        try:
            response = sb.auth.set_session(st.session_state.access_token, st.session_state.refresh_token)
            if getattr(response, "session", None):
                save_session(response.session)
            return True
        except Exception:
            for key in ("access_token", "refresh_token", "user_id", "user_email"):
                st.session_state.pop(key, None)
    return False

# Supabase OAuth returns to this app with a PKCE authorization code.
if st.query_params.get("code"):
    try:
        auth_response = sb.auth.exchange_code_for_session({"auth_code": st.query_params["code"]})
        if auth_response.session:
            save_session(auth_response.session)
            st.query_params.clear()
            st.rerun()
    except Exception as exc:
        st.error(f"Google sign-in could not be completed: {exc}")

def extract_text(name, data):
    if name.lower().endswith(".pdf"):
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    return data.decode("utf-8", errors="ignore")

def rank_resumes(resumes, jd):
    names = list(resumes)
    docs = [resumes[n] for n in names] + [jd]
    tokenized = [[t for t in re.findall(r"(?u)\\b\\w\\w+\\b", d.lower()) if t not in STOP_WORDS] for d in docs]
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

page = st.sidebar.radio("Workspace", ["Dashboard", "My Resumes", "Match a Job", "Match History"])

def get_resumes():
    return sb.table("resume_records").select("id,filename,storage_path,extracted_text,created_at").eq("user_id", user_id).order("created_at", desc=True).execute().data or []

if page == "Dashboard":
    records = get_resumes()
    history = sb.table("match_results").select("id,created_at").eq("user_id", user_id).order("created_at", desc=True).execute().data or []
    a, b, c = st.columns(3)
    a.metric("Saved resumes", len(records))
    b.metric("Matches completed", len(history))
    c.metric("Account", "Active")
    st.subheader("Your workspace")
    st.write("Upload resumes once, reuse them for different job descriptions, and keep your matching history in one private place.")
    st.info("Use the sidebar to open My Resumes or Match a Job.")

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
