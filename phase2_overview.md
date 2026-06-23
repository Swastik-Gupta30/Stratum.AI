# Phase 2 – Ingestion & Pre‑Processing Pipeline (Full Overview & All Q&A)

---
## Phase 2 Overview (complete)

**Goal** – Convert a raw BSE/NSE filing (PDF or URL) into a clean, searchable representation that downstream LangGraph agents can use.

**What is built**
1. **FastAPI ingestion endpoint** – `POST /api/v1/ingest/disclosure` validates the request, queues a Celery job, and returns a task ID.
2. **PDF‑to‑Markdown conversion** – Uses layout‑aware parsers (LlamaParse, PDFPlumber, Marker) to keep tables, headings, and lists, outputting Markdown.
3. **Chunking** – Splits the Markdown into overlapping windows (~512 tokens, 64‑token overlap) while **respecting headings and list structures** (chunks stop before a new heading or top‑level list item).
4. **Character‑offset mapping** – Records the original PDF byte offsets for each chunk so the UI can highlight the exact source text.
5. **Persistence**
   - **PostgreSQL** – Inserts a row in `corporate_action_events` and stores each chunk’s metadata.
   - **Qdrant** – Stores dense embeddings for every chunk (Cohere embedding model).
   - **Audit log** – Writes an entry to `operational_audit_logs` with the number of chunks, execution time, token usage, and any errors.
6. **Background processing** – Celery workers (driven by RabbitMQ) perform the heavy PDF parsing, chunking, and embedding.
7. **Integration tests** – Submit a real filing, then verify that the event row, Markdown file, chunks in Postgres & Qdrant, and audit log entry all exist.

**Output of Phase 2**
- A new `corporate_action_events` record.
- Cleaned Markdown file on disk (path stored in the DB).
- Chunk objects saved in Postgres (metadata) and Qdrant (vectors).
- Offset‑mapping table linking PDF offsets to Markdown offsets.
- An audit‑log row documenting the ingestion run.
- A Celery task ID that the client can poll for completion.

---
## All Questions You Asked (chronological) and Their Answers

### 1. *What is Celery and why is it used?*
Celery is a distributed task‑queue system. You enqueue a function call (a *task*) and a separate worker process picks it up and runs it. It lets us handle long‑running work (PDF parsing, embedding, chunking) asynchronously so the FastAPI request returns instantly with a task ID.

### 2. *What is a Markdown string?*
A Markdown string is plain‑text annotated with lightweight markup (`#` headings, `*` bullet points, `|` tables, etc.). It is human‑readable and can be rendered directly in browsers. After parsing a PDF we output the content as Markdown so downstream components can work with a uniform textual format.

### 3. *How do LlamaParse, PDFPlumber, Marker work?*
- **LlamaParse** – a hosted service that runs a transformer model trained to preserve visual layout; you send a PDF and receive Markdown.
- **PDFPlumber** – a pure‑Python library that extracts raw text and detects tables, which you then format yourself into Markdown tables.
- **Marker** – an open‑source OCR‑plus‑heuristic tool that detects columns, headings, and lists, also outputting Markdown.
We wrap all three behind a single `parse_to_markdown(pdf_path) -> str` function and fall back from LlamaParse to PDFPlumber if the API quota is exhausted.

### 4. *Which LLM API key will we use for chunking and embeddings?*
- **LLM generation (LangGraph agents)** – **Groq** (`GROQ_API_KEY` in `.env`).
- **Embeddings & Reranking** – **Cohere** (`COHERE_API_KEY` in `.env`).
Both keys are read by `src/config.py` at runtime.

### 5. *What does “Chunk boundaries respect Markdown headings and list structures” mean?*
When we split the document, we never cut a heading or a top‑level list item in half. The algorithm looks ahead: if the next line starts a new heading (`##`) or a new bullet (`* `, `- `, `1.`), we close the current chunk even if it is a few tokens short. This keeps each chunk logically self‑contained, which improves retrieval accuracy.

### 6. *Why write an audit‑log entry?*
Audit logs give **traceability, cost accounting, compliance, and debugging**:
- Record which node ran, when, and how long.
- Store token counts and monetary cost for LLM calls.
- Capture errors so we can pause the workflow for human review.
- Provide a provenance chain for regulators or auditors.

### 7. *What is the role of RabbitMQ?*
RabbitMQ is the **message broker** that underlies Celery. It holds pending ingestion tasks, guarantees durability, and lets us inspect the queue via its management UI. It also enables future asynchronous pipelines (e.g., a post‑processing worker).

### 8. *How are we handling the “Drawback: Retrieval failures due to multi‑column tables or jargon shift” mitigation?*
We mitigate retrieval problems with a **hybrid search + adaptive fallback** (see the simplified explanation below). The system also records each mitigation step in the `challenge_mitigations` table, and when a retry fails it prepends a *Lessons‑learned* block to the next LLM prompt.

### 9. *What are the required fields mentioned for validation?*
The Pydantic model `ExtractedVariableSchema` expects:
```python
class ExtractedVariableSchema(BaseModel):
    variable_key: str                     # e.g. "entitlement_ratio"
    extracted_value: str | int | float   # raw or numeric value
    citation_source: str                 # snippet from the filing
    char_offset_start: int               # start index in cleaned Markdown
    char_offset_end: int                 # end index in cleaned Markdown
    confidence: float = Field(..., ge=0.0, le=1.0)
    verified_by_human: bool = False
```
If any field is missing or the `extracted_value` does not match the expected pattern (e.g., a ratio not in `int:int` format), Pydantic raises a `ValidationError`. The Celery task catches this, logs the error, marks the ingestion as failed, and moves the PDF to a `failed_ingestions/` folder for manual review.

### 10. *What is BM‑25 search? What does it do?*
BM‑25 (Best‑Match 25) is a classic **probabilistic full‑text retrieval** algorithm. It scores documents based on:
- **Term frequency** – how often the query term appears.
- **Inverse document frequency** – rarer terms get higher weight.
- **Document length normalisation** – longer docs don’t get a free boost.
We store a PostgreSQL `tsvector` of the Markdown and query it with BM‑25. The resulting relevance score is blended with the dense‑vector similarity from Qdrant, giving us a **hybrid search** that works well when terminology differs.

### 11. *Explain Challenge 2 (Retrieval failures) again in simple terms*
**Problem:** The key fact (e.g., entitlement ratio) may appear only once in a huge 300‑page filing, and companies use many synonyms.
**Solution in plain language:**
1. Search both semantic vectors **and** keyword matches.
2. Ask the LLM to rewrite the question in three different ways (different synonyms).
3. Take the top results for each rewrite, feed them to Cohere’s reranker, and keep the best five.
4. If the confidence of the best result is under 0.70, automatically give more weight to keyword matching, loosen the distance threshold, and try again (up to two retries).
5. After two unsuccessful tries, log a critical error, pause the workflow, and insert a *Lessons‑learned* block so the next LLM call knows what went wrong.

---
## How All Pieces Fit Together
1. **Client** → FastAPI endpoint → **Celery** (RabbitMQ) queues a job.
2. **Worker** parses PDF → Markdown → chunks → creates offset map.
3. **Embeddings** (Cohere) → stored in **Qdrant**.
4. **Metadata & chunks** stored in **PostgreSQL**.
5. **Audit log** records every step for traceability.
6. **Hybrid retrieval** (BM‑25 + dense vectors) plus adaptive fallback ensures we reliably find rare facts.
7. **Failure handling** moves problematic PDFs to `failed_ingestions/` and alerts a human.

---
*End of combined document.*

### 12. *How will you handle parsing of multiple separate document types where the same concept can be expressed with different term names or definitions?*

**Strategy** – We treat the problem as a **semantic‑normalisation** pipeline that runs **after** the raw Markdown is produced:

1. **Document‑type detection** – The ingestion worker inspects a small set of heuristics (file name patterns, header keywords, or a lightweight LLM classifier) to assign the filing to a known type (e.g., *BSE‑Equity‑Announcement*, *NSE‑Corporate‑Action‑Notice*, *Regulatory‑Circular*). Each type can have its own custom parsing configuration.

2. **Term‑synonym dictionary** – A PostgreSQL table `term_synonyms` stores rows of the form `(canonical_name, variant, confidence)`. Example entries:
   - `entitlement_ratio` ↔ `acceptance_ratio`
   - `entitlement_ratio` ↔ `share_tender_proportion`
   - `cash_offer` ↔ `offer_price`
   The table can be auto‑populated from the *challenge_mitigations* registry or manually curated by the domain team.

3. **Normalization layer** – After the PDF‑to‑Markdown step, we run a small **Pydantic‑based enrichment function** that scans the Markdown for any variant term (using regex patterns) and replaces it with the canonical name. The function also records the original phrase in an auxiliary column `original_term` for audit purposes.

4. **Definition reconciliation** – Sometimes a term’s meaning differs slightly between filings (e.g., “cash‑offer” may include taxes in one document but not in another). We capture the surrounding context (the full sentence) and, if the context matches a pre‑registered **definition profile** stored in `term_definitions`, we attach a `definition_id` to the extracted variable. When the definition is ambiguous, the ingestion task raises a `ValidationError` with a specific message ("Definition ambiguity for term X"), which is logged and sent to the human‑review queue.

5. **LLM fallback** – If a variant is not found in the synonym table, we ask the LLM (via Groq) to suggest the most likely canonical term given the surrounding sentence. The suggestion is cached; if the confidence is below a threshold (0.75) we flag the extraction for manual verification.

6. **Audit & traceability** – Every normalization step writes an entry to `operational_audit_logs` that records:
   - the original term discovered
   - the canonical term used
   - the source document ID
   - whether a manual review was required

By separating **type detection**, **synonym mapping**, and **definition reconciliation**, the pipeline gracefully handles heterogeneous filings while keeping a clear provenance trail.

---

### Summary

- FastAPI ingestion endpoint queues a Celery job.
- Layout‑aware PDF → Markdown conversion retains tables and headings.
- Overlapping, heading‑aware chunking (≈512 tokens) with offset mapping.
- Data persisted to PostgreSQL (event row, chunk metadata, offset map) and Qdrant (embeddings).
- Audit‑log entry records execution time, token usage, chunk count, and any errors.
- Hybrid BM‑25 + dense‑vector retrieval with adaptive fallback ensures reliable search.
- Synonym/definition normalization handles different term names across document types.
- Failed validations move PDFs to `failed_ingestions/` for manual review.
- After the phase you can:
  * View the cleaned Markdown file.
  * Query the filing via semantic or keyword search and get precise citations.
  * Inspect audit logs for traceability and cost.
  * Retrieve chunk embeddings for downstream LangGraph agents.
  * Verify that each extracted variable has been normalized to a canonical term.

---

## STEPS PERFORMED IN THIS PHASE

> **What Phase 2 really is:** An ingestion agent that parses a raw filing, creates searchable chunks, and stores them. No reasoning, no extraction, no term normalization — just faithful document processing and storage. Normalization is deferred to Phase 3's extraction agent.

**Step 1 – Verify infrastructure health**
Run `docker compose ps` to confirm Postgres, Qdrant, Redis, and RabbitMQ are up. If anything is down, restart it. Run `python -m src.database.setup` to ensure the SQL migration and Qdrant collection exist.

**Step 2 – Install new dependencies**
Add `celery`, `pdfplumber`, `llama-parse`, `cohere`, `tiktoken` to `requirements.txt` and rebuild the backend image.

**Step 3 – Create the Celery worker configuration**
Write `src/workers/celery_app.py` that connects to RabbitMQ as the broker and defines the task queue. This is the backbone for all async processing.

**Step 4 – Build the PDF‑to‑Markdown parser**
Create `src/ingestion/pdf_parser.py` with a `parse_to_markdown(pdf_path: str) -> str` function. Tries LlamaParse first; falls back to PDFPlumber if the API quota is exhausted. Tables are preserved as `| col | col |` Markdown syntax.

**Step 5 – Build the chunking engine**
Create `src/ingestion/chunker.py` with a `chunk_markdown(markdown: str) -> list[Chunk]` function. Each chunk is ~512 tokens with 64‑token overlap. The splitter respects heading boundaries and top‑level list items — never cuts mid‑heading or mid‑bullet.

**Step 6 – Build the offset‑mapping engine**
Create `src/ingestion/offset_mapper.py` that records `(pdf_char_start, pdf_char_end, markdown_char_start, markdown_char_end)` for every chunk during the chunking step. Stored alongside chunk metadata in Postgres.

**Step 7 – Build the embedding helper**
Create `src/ingestion/embedder.py` that takes a list of chunk texts, calls Cohere `embed-english-v3.0`, and returns dense vectors. These are upserted into Qdrant with chunk metadata (event ID, chunk index).

**Step 8 – Wire everything into a Celery task**
Create `src/workers/ingest_task.py` — a single Celery task called `process_filing` that chains the previous steps in order:
1. Download or read the PDF.
2. Parse to Markdown (Step 4).
3. Chunk the Markdown (Step 5).
4. Build the offset map (Step 6).
5. Embed chunks and upsert to Qdrant (Step 7).
6. Insert the event row, chunk metadata, and offset map into Postgres.
7. Write an audit‑log entry with timing, token count, chunk count, and any errors.
8. If any step raises a `ValidationError`, mark the task as failed, move the PDF to `failed_ingestions/`, and log the error.

**Step 9 – Create the FastAPI ingestion endpoint**
Add `src/api/routes/ingestion.py` with:
- `POST /api/v1/ingest/disclosure` — accepts a file upload or a URL, validates the input, calls `process_filing.delay(...)` (async Celery dispatch), returns `{ "task_id": "..." }`.
- `GET /api/v1/ingest/status/{task_id}` — returns the current Celery task status (PENDING, STARTED, SUCCESS, FAILURE).

**Step 10 – Register the new route in the FastAPI app**
Update `src/api/main.py` to include the new ingestion router.

**Step 11 – Add the Celery worker to docker‑compose**
Add a new `worker` service in `docker-compose.yml` that runs `celery -A src.workers.celery_app worker --loglevel=info`, depends on RabbitMQ and Postgres, and shares the same `.env`.

**Step 12 – Write integration tests**
Create `tests/test_ingestion_pipeline.py` that:
1. Submits a real BSE/NSE PDF to `POST /api/v1/ingest/disclosure`.
2. Waits for the Celery task to finish.
3. Asserts that a `corporate_action_events` row exists in Postgres.
4. Asserts that the expected number of chunks are in both Postgres and Qdrant.
5. Asserts that an audit‑log entry was written.
6. Asserts that the offset map is present and the offsets are valid.

**Step 13 – Rebuild and test end‑to‑end**
Run `docker compose up --build` to rebuild all images, then execute the integration test suite (`pytest tests/test_ingestion_pipeline.py`) to verify the full pipeline works.

**Step 14 – Update documentation**
Append the results, any issues encountered, and the final file listing to this document and the walkthrough artifact.

> **Note:** Term normalization (synonym mapping, definition reconciliation, LLM fallback for unknown terms) has been intentionally deferred to **Phase 3**. During Phase 2 the source text is preserved faithfully so that offset mappings remain accurate and citations point to the exact original wording.

---

## TEST DOCUMENTS – Where to Source Filings for Testing

**BSE (Bombay Stock Exchange)**
- https://www.bseindia.com/corporates/ann.html
- Filter by category → "Corporate Action" or "Takeover / Open Offer" or "Buyback"
- Click any announcement → download the PDF attachment

**NSE (National Stock Exchange)**
- https://www.nseindia.com/companies-listing/corporate-filings-announcements
- Filter by subject → "Corporate Actions" or "Board Meeting / Buyback"
- Download PDF attachments from announcements

**SEBI (for DLOOs – Detailed Letters of Offer)**
- https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=4&ssid=72
- These are the big 200–400 page documents for open offers — the hardest stress tests

**Recommended test set:**
1. **Simple filing** (5–10 pages) — A short BSE buyback announcement. Verifies the basic PDF → Markdown → chunks pipeline works.
2. **Medium filing** (30–50 pages) — A rights‑issue or demerger circular with tables. Tests table‑preservation logic.
3. **Hard filing** (200–400 pages) — A full DLOO with dense multi‑column financial tables, entitlement ratios, and varied terminology. The real stress test.

**Current test fixtures:**
- `caace-system-core/test_fixtures/docuu.pdf` — 2‑page filing (≈828 KB), added manually. This will be used as the initial smoke‑test document for the ingestion pipeline.

> Drop any additional test PDFs into `caace-system-core/test_fixtures/`. The integration tests reference files from this folder directly, so no network access is needed during test runs.

---

## RECENT ENHANCEMENTS & BUG FIXES (Session Updates)

**1. Embedding Generation Overhaul (Moved to FastEmbed)**
- **Issue:** The original plan used Cohere (paid API) and fallback local embeddings via `sentence-transformers` (which introduced a massive PyTorch dependency, causing 20+ minute Docker builds).
- **Fix:** Completely replaced `sentence-transformers` and Cohere with **FastEmbed** (`BAAI/bge-small-en-v1.5`).
- **Result:** Embeddings are now generated 100% locally on CPU using ONNX Runtime. No API keys, ultra-fast Docker builds (no PyTorch), and vectors are highly optimized at 384 dimensions. Qdrant schemas were updated to match the 384 vector size.

**2. Visual Debug Endpoint**
- **Feature:** Added a new route `GET /api/v1/debug/event/{event_id}` in `src/api/routes/debug.py`.
- **Purpose:** Allows developers to easily verify chunk generation and audit logging directly in the browser by returning the event metadata, all chunks (with their full text and character offsets), and the operational audit log.

**3. Audit Log Latency Tracking**
- **Issue:** Ingestion was failing due to a `NotNullViolationError` because `node_execution_latency_ms` was required in the `operational_audit_logs` table but wasn't being passed.
- **Fix:** Added precise execution timing (using `time.time()`) directly into the `ingest_task.py` worker and passed the elapsed milliseconds to the database insert.

**4. Event Status Logic Bug**
- **Issue:** The worker was updating `processing_status = 'PROCESSING'` at the *very end* of the task, causing the API to show the document as stuck in processing even though it was fully ingested.
- **Fix:** Updated the worker to correctly set `processing_status = 'INGESTED'` upon successful completion of the chunking and embedding pipeline.

---

## The Restaurant Analogy (How FastAPI, RabbitMQ, and Celery work together)

When dealing with large PDFs (e.g., 500 pages), parsing and embedding can take minutes. If the user had to wait for this to finish, their browser would freeze and the connection would drop. To solve this, we use an asynchronous architecture.

Think of the application as a busy restaurant:

*   **FastAPI is the Waiter:** When a user uploads a PDF, FastAPI takes their order. But the Waiter doesn’t go to the kitchen to cook a massive 500-page meal while the customer stares at them. Instead, the Waiter writes down the order, gives the customer a receipt (the `task_id`), and immediately goes back to serving other customers. The browser doesn't freeze.
*   **RabbitMQ is the Ticket Rail in the kitchen:** The Waiter pins the order ticket to the metal rail in the kitchen. RabbitMQ's only job is to hold tickets safely in a line. If 1,000 users upload PDFs at the exact same second, RabbitMQ holds all 1,000 tickets securely so nothing crashes and no orders are lost.
*   **Celery is the Chef:** Celery lives in the kitchen. It looks at the RabbitMQ ticket rail, grabs the first ticket, and starts doing the heavy lifting (parsing, chunking, FastEmbed). When it finishes a PDF, it marks the order as "Done" in PostgreSQL, and grabs the next ticket from RabbitMQ.

**The superpower of this setup:** If the app becomes incredibly popular and thousands of PDFs are uploading every minute, the RabbitMQ line will get very long. To fix it, you don't need to rewrite any code — you just hire more Chefs! You can spin up 10, 20, or 100 Celery worker containers, and they will all grab tickets from the exact same RabbitMQ rail simultaneously.

---

## Developer Access Guide (For Teammates)

If you need to visually verify the data, monitor the queues, or query the databases while the Docker containers are running, you can use the following local dashboards. 

*(Note: These links assume you are running the project locally. If hosted on a server, replace `localhost` with the server's IP address).*

### 1. RabbitMQ (The Message Queue)
- **URL:** [http://localhost:15672](http://localhost:15672)
- **Username:** `guest`
- **Password:** `guest`
- **What to do here:** Click on the **"Queues"** tab to see if there are any PDF tasks waiting to be processed. Click on **"Connections"** to see your active Celery workers.

### 2. Qdrant (The Vector Database)
- **URL:** [http://localhost:6333/dashboard](http://localhost:6333/dashboard)
- **Credentials:** None (Open access locally)
- **What to do here:** This is a beautiful visual dashboard provided by Qdrant. Click on the `document_chunks` collection to visually inspect the 384-dimensional arrays (vectors) and the metadata payload attached to them.

### 3. PostgreSQL (The Relational Database)
PostgreSQL does not have a web UI built into the docker container, but you can access it in two ways:
- **CLI Method:** Run this command in your terminal to open the SQL shell:
  ```bash
  docker exec -it caace_postgres psql -U caace_user -d caace_db
  ```
- **GUI App Method (DBeaver, pgAdmin, TablePlus):**
  - **Host:** `localhost`
  - **Port:** `5432`
  - **User:** `caace_user`
  - **Password:** `caace_password`
  - **Database:** `caace_db`
- **What to do here:** Run `SELECT * FROM corporate_action_events;` to see the status of all uploaded PDFs, or check the `operational_audit_logs` table for latency metrics.

### 4. FastAPI Swagger UI (The API Tester)
- **URL:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **What to do here:** This is an interactive API documentation page. You can click "Try it out" on the `/api/v1/ingest/disclosure` endpoint and upload a PDF directly from your browser without needing to use cURL or Postman!


