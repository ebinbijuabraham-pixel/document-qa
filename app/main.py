import os
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import rag

app = FastAPI(title="Document Q&A")
STATIC = Path(__file__).parent / "static"

# In-memory sessions: {session_id: {"files": [...], "chunks": [...], "history": [...]}}
SESSIONS = {}


@app.post("/api/upload")
async def upload(files: list[UploadFile] = File(...)):
    if not 1 <= len(files) <= 3:
        raise HTTPException(400, "Please upload 2-3 PDF files (max 3).")
    chunks, names = [], []
    for f in files:
        if not f.filename.lower().endswith(".pdf"):
            raise HTTPException(400, f"{f.filename} is not a PDF.")
        try:
            chunks += rag.ingest_pdf(f.filename, await f.read())
        except Exception:
            raise HTTPException(400, f"Could not read {f.filename}.")
        names.append(f.filename)
    if not chunks:
        raise HTTPException(400, "No extractable text found (scanned PDFs are not supported).")
    sid = uuid.uuid4().hex
    SESSIONS[sid] = {"files": names, "chunks": chunks, "history": []}
    return {"session_id": sid, "files": names, "chunk_count": len(chunks)}


class Ask(BaseModel):
    session_id: str
    question: str


@app.post("/api/ask")
def ask(body: Ask):
    s = SESSIONS.get(body.session_id)
    if not s:
        raise HTTPException(404, "Session not found. Upload PDFs again.")
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise HTTPException(500, "GEMINI_API_KEY is not set on the server.")
    try:
        res = rag.answer(s["chunks"], body.question, s["history"], key)
    except Exception as e:
        raise HTTPException(502, f"LLM error: {e}")
    s["history"].append({"role": "user", "text": body.question})
    s["history"].append({"role": "assistant", "text": res["answer"], "sources": res["sources"]})
    return res


@app.get("/api/history/{sid}")
def history(sid: str):
    s = SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "Session not found.")
    return {"files": s["files"], "history": s["history"]}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
