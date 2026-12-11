import io, math, os, re, uuid
from collections import Counter

import pdfplumber
import pandas as pd
import streamlit as st
from supabase import create_client

st.set_page_config(page_title="Resume Matcher", page_icon="📄")
st.title("📄 Resume Matcher")
st.caption("Upload resumes, paste a job description, and find the best fit.")

BUCKET = "resumes"
STOP_WORDS = set("""a about above after again against all am an and any are as at be because been before being below between both but by can could did do does doing down during each few for from further had has have having he her here hers herself him himself his how i if in into is it its itself just me more most my myself no nor not of off on once only or other our ours ourselves out over own same she should so some such than that the their theirs them themselves then there these they this those through to too under until up very was we were what when where which while who whom why will with would you your yours yourself yourselves""".split())

@st.cache_resource
def get_db():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        return None
    return create_client(url, key)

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

db = get_db()
if db is None:
    st.error("App configuration is incomplete. The owner must set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY as private environment variables.")
    st.stop()

if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())

st.info("Resumes are stored in a private bucket. Only upload files you are authorized to process.")
files = st.file_uploader("1. Upload resumes (PDF or TXT)", type=["pdf", "txt"], accept_multiple_files=True)
jd = st.text_area("2. Paste the job description", height=250)

if st.button("Find best resume", type="primary"):
    if not files or not jd.strip():
        st.warning("Please upload at least one resume and paste a job description.")
        st.stop()
    try:
        resumes, rows = {}, []
        for f in files:
            data = f.getvalue()
            extracted = extract_text(f.name, data)
            if not extracted.strip():
                st.warning(f"Could not extract text from {f.name}; it may be a scanned PDF.")
                continue
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", f.name)
            path = f"{st.session_state.session_id}/{uuid.uuid4()}_{safe}"
            mime = "application/pdf" if f.name.lower().endswith(".pdf") else "text/plain"
            db.storage.from_(BUCKET).upload(path, data, file_options={"content-type": mime, "upsert": "true"})
            rows.append({"session_id": st.session_state.session_id, "filename": f.name, "storage_path": path, "extracted_text": extracted})
            resumes[f.name] = extracted
        if not resumes:
            st.error("No readable resumes were found.")
            st.stop()
        if rows:
            db.table("resume_records").insert(rows).execute()
        result = rank_resumes(resumes, jd)
        db.table("match_results").insert({"session_id": st.session_state.session_id, "job_description": jd, "results": result.to_dict(orient="records")}).execute()
        st.subheader("Results")
        st.success(f"Best match: {result.loc[0, 'Resume']} ({result.loc[0, 'Match %']}%)")
        st.dataframe(result, use_container_width=True)
        st.bar_chart(result.set_index("Resume"))
        st.caption("Resume files and match results were saved successfully.")
    except Exception as e:
        st.error(f"Could not process or save the resumes: {e}")
        st.caption("Check that the private 'resumes' bucket and both database tables exist, and that environment variables are set correctly.")
