import io
import math
import os
import re
import uuid
from collections import Counter
from pathlib import Path

import httpx
import pdfplumber
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "")
BUCKET = "resumes"
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="ResumeMatch AI API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.environ.get("APP_URL", "https://fayaz3245.online")],
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "apikey"],
)

STOP_WORDS = set("""a about above after again against all am an and any are as at be because been before being below between both but by can could did do does doing down during each few for from further had has have having he her here hers herself him himself his how i if in into is it its itself just me more most my myself no nor not of off on once only or other our ours ourselves out over own same she should so some such than that the their theirs them themselves then there these they this those through to too under until up very was we were what when where which while who whom why will with would you your yours yourself yourselves""".split())


def config():
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise HTTPException(503, "Server is missing Supabase environment variables.")
    return SUPABASE_URL, SUPABASE_ANON_KEY


def headers(token: str):
    _, key = config()
    return {"apikey": key, "Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def current_user(authorization: str | None = Header(default=None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Please sign in.")
    token = authorization.split(" ", 1)[1].strip()
    url, _ = config()
    try:
        response = httpx.get(f"{url}/auth/v1/user", headers=headers(token), timeout=15)
    except httpx.HTTPError:
        raise HTTPException(503, "Could not reach the authentication service.")
    if response.status_code != 200:
        raise HTTPException(401, "Your session is invalid or expired. Please sign in again.")
    return {"id": response.json()["id"], "email": response.json().get("email"), "token": token}


def db_request(method: str, table: str, user: dict, *, params=None, json=None):
    url, _ = config()
    response = httpx.request(
        method, f"{url}/rest/v1/{table}",
        headers={**headers(user["token"]), "Prefer": "return=representation"},
        params=params, json=json, timeout=30
    )
    if response.status_code >= 400:
        raise HTTPException(response.status_code, response.text[:500])
    return response.json() if response.content else []


def extract_text(filename: str, content: bytes):
    if filename.lower().endswith(".pdf"):
        try:
            with pdfplumber.open(io.BytesIO(content)) as pdf:
                text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        except Exception:
            raise HTTPException(400, f"Could not read {filename}. Please check the PDF.")
    elif filename.lower().endswith(".txt"):
        text = content.decode("utf-8", errors="ignore")
    else:
        raise HTTPException(415, "Only PDF and TXT files are supported.")
    if not text.strip():
        raise HTTPException(400, f"No selectable text found in {filename}. Scanned PDFs need OCR.")
    return text


def tokens(text: str):
    return [t for t in re.findall(r"(?u)\b\w\w+\b", text.lower()) if t not in STOP_WORDS]


def match_score(resume_text: str, job_text: str):
    resume_terms, job_terms = Counter(tokens(resume_text)), Counter(tokens(job_text))
    if not resume_terms or not job_terms:
        raise HTTPException(400, "No searchable text found. Check that the PDF contains selectable text.")
    common = set(resume_terms) & set(job_terms)
    vocab = set(resume_terms) | set(job_terms)
    score = round(100 * len(common) / max(1, len(set(job_terms))))
    return {
        "score": min(score, 100),
        "matched_keywords": sorted(common),
        "missing_keywords": sorted(set(job_terms) - set(resume_terms))[:40],
    }


class MatchRequest(BaseModel):
    resume_ids: list[str]
    job_description: str


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "ResumeMatch AI"}


@app.get("/api/me")
def me(user=Depends(current_user)):
    return {"id": user["id"], "email": user["email"]}


@app.get("/api/resumes")
def list_resumes(user=Depends(current_user)):
    return db_request(
        "GET", "resume_records", user,
        params={"select": "id,filename,storage_path,created_at", "user_id": f"eq.{user['id']}", "order": "created_at.desc"}
    )


@app.post("/api/resumes")
async def upload_resume(file: UploadFile = File(...), user=Depends(current_user)):
    content = await file.read()
    extracted = extract_text(file.filename or "resume.txt", content)
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", file.filename or "resume")
    path = f"{user['id']}/{uuid.uuid4()}_{safe_name}"
    url, _ = config()
    mime = "application/pdf" if safe_name.lower().endswith(".pdf") else "text/plain"
    upload_headers = {**headers(user["token"]), "Content-Type": mime, "x-upsert": "false"}
    uploaded = httpx.post(f"{url}/storage/v1/object/{BUCKET}/{path}", headers=upload_headers, content=content, timeout=60)
    if uploaded.status_code >= 400:
        raise HTTPException(uploaded.status_code, uploaded.text[:500])
    try:
        rows = db_request("POST", "resume_records", user, json={
            "user_id": user["id"], "filename": file.filename, "storage_path": path,
            "extracted_text": extracted, "session_id": str(uuid.uuid4())
        })
    except Exception:
        httpx.delete(f"{url}/storage/v1/object/{BUCKET}/{path}", headers=headers(user["token"]), timeout=30)
        raise
    return rows[0] if rows else {"filename": file.filename}


@app.delete("/api/resumes/{resume_id}")
def delete_resume(resume_id: str, user=Depends(current_user)):
    rows = db_request("GET", "resume_records", user, params={
        "select": "id,storage_path", "id": f"eq.{resume_id}", "user_id": f"eq.{user['id']}"
    })
    if not rows:
        raise HTTPException(404, "Resume not found.")
    url, _ = config()
    path = rows[0]["storage_path"]
    removed = httpx.delete(f"{url}/storage/v1/object/{BUCKET}", headers=headers(user["token"]), json={"prefixes": [path]}, timeout=30)
    if removed.status_code >= 400:
        raise HTTPException(removed.status_code, removed.text[:500])
    db_request("DELETE", "resume_records", user, params={"id": f"eq.{resume_id}", "user_id": f"eq.{user['id']}"})
    return {"deleted": True}


@app.post("/api/match")
def match_job(payload: MatchRequest, user=Depends(current_user)):
    if not payload.job_description.strip():
        raise HTTPException(400, "Paste a job description first.")
    if not payload.resume_ids:
        raise HTTPException(400, "Select at least one resume.")
    rows = db_request("GET", "resume_records", user, params={
        "select": "id,filename,extracted_text", "user_id": f"eq.{user['id']}",
        "id": f"in.({','.join(payload.resume_ids)})"
    })
    if not rows:
        raise HTTPException(404, "No selected resumes were found.")
    results = []
    for row in rows:
        analysis = match_score(row.get("extracted_text") or "", payload.job_description)
        results.append({"resume_id": row["id"], "filename": row["filename"], **analysis})
    results.sort(key=lambda item: item["score"], reverse=True)
    db_request("POST", "match_results", user, json={
        "user_id": user["id"], "session_id": str(uuid.uuid4()),
        "job_description": payload.job_description, "results": results
    })
    return {"results": results}


@app.get("/api/history")
def match_history(user=Depends(current_user)):
    return db_request("GET", "match_results", user, params={
        "select": "id,job_description,results,created_at",
        "user_id": f"eq.{user['id']}", "order": "created_at.desc"
    })


@app.post("/api/ats-check")
async def ats_check(
    file: UploadFile | None = File(default=None),
    resume_id: str | None = Form(default=None),
    user=Depends(current_user)
):
    if resume_id:
        rows = db_request("GET", "resume_records", user, params={
            "select": "id,extracted_text", "id": f"eq.{resume_id}",
            "user_id": f"eq.{user['id']}"
        })
        if not rows:
            raise HTTPException(404, "Saved resume not found.")
        text = rows[0].get("extracted_text") or ""
        if not text.strip():
            raise HTTPException(400, "No searchable text was extracted from this resume.")
    elif file:
        text = extract_text(file.filename or "resume.txt", await file.read())
    else:
        raise HTTPException(400, "Choose a saved resume or upload a PDF/TXT file.")
    checks = [
        ("Contact details", bool(re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", text)), "Add a professional email address."),
        ("Phone number", bool(re.search(r"(\+?\d[\d\s().-]{7,}\d)", text)), "Add a reachable phone number."),
        ("Experience section", bool(re.search(r"\b(experience|employment|work history)\b", text, re.I)), "Add a clearly labelled experience section."),
        ("Education section", bool(re.search(r"\b(education|academic|university|college)\b", text, re.I)), "Add an education section."),
        ("Skills section", bool(re.search(r"\b(skills|technical skills|core competencies)\b", text, re.I)), "Add a skills section relevant to the target role."),
        ("Readable length", 250 <= len(tokens(text)) <= 1200, "Aim for concise, relevant content; check whether the resume is too short or too long."),
        ("Action verbs", bool(re.search(r"\b(led|built|created|managed|developed|improved|analyzed|implemented|designed)\b", text, re.I)), "Use specific action verbs to describe your work."),
    ]
    passed = sum(1 for _, ok, _ in checks if ok)
    score = round(100 * passed / len(checks))
    check_details = [
        {"name": name, "passed": ok, "suggestion": None if ok else tip} for name, ok, tip in checks
    ]
    disclaimer = "Heuristic guidance only; ATS systems differ and this score is not a hiring prediction."
    db_request("POST", "ats_checks", user, json={
        "user_id": user["id"], "resume_id": resume_id,
        "score": score, "checks": check_details, "disclaimer": disclaimer
    })
    return {"score": score, "checks": check_details, "disclaimer": disclaimer}


@app.get("/api/ats-history")
def ats_history(user=Depends(current_user)):
    return db_request("GET", "ats_checks", user, params={
        "select": "id,resume_id,score,checks,disclaimer,created_at",
        "user_id": f"eq.{user['id']}", "order": "created_at.desc"
    })


if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
