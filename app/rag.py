"""PDF ingestion, chunking, retrieval and answering (Gemini)."""
import io
import json
import math
import os
import re
from collections import Counter

from pypdf import PdfReader

# Load GEMINI_API_KEY from a local, git-ignored .env file if present.
_env = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
if os.path.exists(_env):
    for _l in open(_env, encoding="utf-8"):
        if "=" in _l and not _l.strip().startswith("#"):
            _k, _v = _l.strip().split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"'))

CHUNK_SIZE = 800      # characters
CHUNK_OVERLAP = 150   # characters
TOP_K = 6
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

NOT_FOUND = "I couldn't find this information in the uploaded documents."


def split_sentences(text: str):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def chunk_page(text: str, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    """Split ONE page into overlapping chunks, preferring sentence/line boundaries."""
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return []
    sentences = split_sentences(text)
    chunks, cur = [], ""
    for s in sentences:
        if cur and len(cur) + len(s) + 1 > size:
            chunks.append(cur)
            cur = cur[-overlap:].split(" ", 1)[-1] + " " + s  # carry overlap (word aligned)
        else:
            cur = (cur + " " + s).strip()
    if cur:
        chunks.append(cur)
    return chunks


def ingest_pdf(filename: str, data: bytes):
    """Return list of chunks: {file, page, text}. Page numbers are 1-based."""
    reader = PdfReader(io.BytesIO(data))
    out = []
    for pno, page in enumerate(reader.pages, start=1):
        for c in chunk_page(page.extract_text() or ""):
            out.append({"file": filename, "page": pno, "text": c})
    return out


# ---- simple BM25 retrieval (no extra services needed) ----
def tok(t):
    return re.findall(r"[a-z0-9]+", t.lower())


def retrieve(chunks, query, k=TOP_K):
    docs = [tok(c["text"] + " " + c["file"]) for c in chunks]
    if not docs:
        return []
    N = len(docs)
    avg = sum(map(len, docs)) / N or 1
    df = Counter(w for d in docs for w in set(d))
    q = tok(query)
    scored = []
    for c, d in zip(chunks, docs):
        tf = Counter(d)
        s = 0.0
        for w in q:
            if w in tf:
                idf = math.log(1 + (N - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * tf[w] * 2.2 / (tf[w] + 1.2 * (0.25 + 0.75 * len(d) / avg))
        scored.append((s, c))
    scored.sort(key=lambda x: -x[0])
    return [c for s, c in scored[:k] if s > 0]


PROMPT = """You answer questions using ONLY the numbered excerpts below, taken from uploaded PDFs.
Rules:
- Never use outside knowledge. Never guess or infer numbers that are not stated.
- If the excerpts do not contain the answer, set "found" to false.
- If found, give a concise answer and list every excerpt you used in "sources" with the
  excerpt number and a short VERBATIM quote (the exact sentence/row supporting the answer).
Respond with JSON only: {{"found": bool, "answer": str, "sources": [{{"id": int, "quote": str}}]}}

EXCERPTS:
{ctx}

HISTORY (for resolving follow-up questions only):
{hist}

QUESTION: {q}"""


def answer(chunks, question, history, api_key):
    from google import genai
    from google.genai import types

    hits = retrieve(chunks, question)
    if not hits:
        return {"answer": NOT_FOUND, "sources": []}
    ctx = "\n\n".join(f"[{i}] (file: {h['file']}, page {h['page']})\n{h['text']}" for i, h in enumerate(hits, 1))
    hist = "\n".join(f"{m['role']}: {m['text']}" for m in history[-6:]) or "(none)"
    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=MODEL,
        contents=PROMPT.format(ctx=ctx, hist=hist, q=question),
        config=types.GenerateContentConfig(temperature=0, response_mime_type="application/json"),
    )
    try:
        data = json.loads(resp.text)
    except Exception:
        return {"answer": NOT_FOUND, "sources": []}
    if not data.get("found"):
        return {"answer": NOT_FOUND, "sources": []}
    seen, sources = set(), []
    for s in data.get("sources", []):
        try:
            h = hits[int(s["id"]) - 1]
        except Exception:
            continue
        key = (h["file"], h["page"])
        if key in seen:
            continue
        seen.add(key)
        sources.append({"file": h["file"], "page": h["page"], "quote": s.get("quote", "")})
    if not sources:
        return {"answer": NOT_FOUND, "sources": []}
    return {"answer": data["answer"], "sources": sources}
