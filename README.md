# Document Q&A

## What is this project about?

This is a small website where you can **chat with your PDF files**.

1. You upload 2–3 PDFs.
2. You type a question, like "When was Chiller 2 serviced?".
3. The app reads your PDFs and replies with an answer.

Two things make it trustworthy:
- **It only uses your PDFs.** It doesn't use general knowledge from the internet.
- **It shows where the answer came from**, for example *Source: Maintenance_Log.pdf, page 1*. It also highlights the exact sentence it used.

If the answer isn't in your PDFs, the app says **"I couldn't find this information in the uploaded documents."** It never makes up an answer.

**Technologies used:** Python (FastAPI) for the server, a simple HTML page for the chat screen, and Google's Gemini AI to write the answers.

**Simple idea of how it works:** the app cuts each PDF into small pieces and remembers which file and page each piece came from. When you ask a question, it finds the few pieces that match best and gives only those to the AI. The AI writes the answer from them, and the app shows the file and page.

## How to run

Requires Python 3.10+ and a free Gemini API key (https://aistudio.google.com/apikey).

```bash
pip install -r requirements.txt
cp .env.example .env        # then put your key in .env  (or: set GEMINI_API_KEY=...)
python -m uvicorn app.main:app --port 8000
```
Open http://localhost:8000, select 2–3 PDFs, click **Upload**, then chat. The API key is read from the environment / a git-ignored `.env`; it is never committed.

## How it works

1. **Upload** → `pypdf` extracts text page by page, splits into chunks (each tagged with file + page).
2. **Question** → BM25 keyword retrieval picks the top 6 chunks across all files.
3. **Answer** → Gemini (`gemini-3.5-flash-lite`, temperature 0) gets only those chunks with a strict prompt: answer only from the excerpts, return JSON `{found, answer, sources[{id, quote}]}`.
4. **Guardrails** – if retrieval finds nothing, or the model says `found: false`, or it cites no valid excerpt, the app returns *"I couldn't find this information in the uploaded documents."* Source file/page are taken from our own chunk metadata (not typed by the LLM), so citations can't be invented.
5. **Chat history** – kept per session on the server and shown in the sidebar (survives page refresh).

Files: `app/main.py` (API), `app/rag.py` (chunking, retrieval, LLM), `app/static/index.html` (UI).

## How I split the PDFs

- **Page first, then size.** Text is extracted one page at a time, so a chunk never crosses a page boundary. That is what lets every chunk carry an exact page number.
- **Chunk size: ~800 characters, overlap: 150 characters.** Within a page, text is split on sentence/line boundaries and sentences are packed until ~800 characters; the next chunk begins with the last ~150 characters (word-aligned) of the previous one.
- **Why:** 800 characters (~120–150 words) is big enough to keep a table row or a paragraph with its context, but small enough that retrieval is precise and only relevant text is sent to the LLM. The overlap prevents a fact that straddles a chunk boundary from being cut in half. Splitting on sentence boundaries avoids cutting numbers or sentences mid-way. Short pages (like the test PDFs) become a single chunk each.
- **Tracking file name and page:** every chunk is stored as `{file, page, text}` (page is 1-based, from the PDF's own page order). Retrieved chunks are shown to the LLM as `[n] (file: X, page Y)`, the LLM only returns the excerpt number and a verbatim quote, and the app maps the number back to the stored file/page to print `Source: <file>, page <n>`.

## Test results (both test PDFs uploaded together)

1.The building's total energy consumption in Q3 2026 was 1,248,600 kWh.
Source: Kuroshio_Test_Energy_Report_Q3_2026.pdf, page 1
“The building's total energy consumption in Q3 2026 was 1,248,600 kWh, a decrease of 6.2% compared with Q2 2026 (1,331,200 kWh).”

2. HVAC used the most energy, accounting for 58% of total consumption (724,188 kWh).
Source: Kuroshio_Test_Energy_Report_Q3_2026.pdf, page 2
“HVAC was the largest energy user in Q3 2026, accounting for 58% of total consumption (724,188 kWh), driven mainly by high outdoor temperatures in July and August.”

3.Chiller 2 was serviced on 22 August 2026.
Source: Kuroshio_Test_Maintenance_Log_2026.pdf, page 1
“22 Aug 2026 Chiller 2 Serviced: control relay replaced, refrigerant top-up”

4.I couldn't find this information in the uploaded documents.

5.I couldn't find this information in the uploaded documents.

![Q1](screenshots/q1.png)
![Q2](screenshots/q2.png)
![Q3](screenshots/q3.png)
![Q4](screenshots/q4.png)
![Q5](screenshots/q5.png)

## AI tools used

- **LLM at runtime:** Google Gemini (free tier) via the `google-genai` SDK.
- **Coding assistant:** Antigravity (an AI coding agent from Google DeepMind) helped write the code.

## Limitations

Scanned/image-only PDFs aren't supported (no OCR). Retrieval is keyword-based (BM25); sessions are stored in memory and reset when the server restarts.
