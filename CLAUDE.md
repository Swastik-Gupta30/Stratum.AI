# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is

CAACE reads Indian corporate-action filings (buybacks, open offers, rights issues, mergers and demergers). AI extracts terms with quotes; code verifies the quotes, does the maths and checks the rules; a person approves. It is being rebuilt in 7 phases: the README lists them, and `docs/REBUILD_PLAN.md` is the source of truth for scope and order. `docs/` is git-ignored because this repository is public, so that file may be missing. `CAACE_Master_Blueprint.md` describes the old version (up to commit `104fb5a`).

## Rules that must hold

- AI never calculates, verifies or approves.
- Agents may choose searches, pages and who looks again, but only within limits set in code: one second look, `MAX_MOVES` moves. Only a person can ask for more, one term at a time, with a hint. AI can lower a term (the critic) and never raise one.
- AI never writes a number into a report. It writes codes such as `[offer_price]`.
- A failure is shown as a failure. Never substitute `"0"`, a default or a guess for a missing value.
- Money and ratios use `Decimal`, never `float`.
- A feature is done when it works in the UI and a browser test proves it.
- No accuracy or speed claims in docs unless a test in this repo measured them.

## Commands

```bash
docker compose up --build              # site :3000, API :8100 (docs at /api/docs)
docker compose run --rm --build test   # backend: ruff, format check, mypy, pytest
docker compose run --rm test pytest tests/test_ai.py -k name   # one test
docker compose exec db psql -U caace   # database shell
```

From `frontend/`: `npm run dev` (:5173, proxies `/api` to :8100), `npm run lint`, `npm run build`, `npm run test:browser`. The browser tests need the stack with the fake AI (:8101, own database):

```bash
docker compose -f docker-compose.yml -f docker-compose.browser-test.yml up -d --build --wait api worker
```

`backend/accuracy/measure.py` reads real filings with real AI in a database of its own and saves the replies in `readings.json`; `compare_search.py` measures what each part of the search adds, with the questions in `questions.json`, and saves the result in `search.json`: run it for the 29 filings in `search.json` after a change to the search. It needs over 300 Cohere calls, and the trial key allows 1,000 a month and 10 a minute, so try changes on a few filings first. `measure_ask.py` asks the questions of `ask_questions.json` about filings that `measure.py` has read, and saves the answers in `ask.json`. All three say at the top how to start them. A filing costs 4 to 17 calls and 6,000 to 37,000 tokens; the free plan allows 100 calls and 200,000 tokens a day for each model.

The backend runs in Docker only: async psycopg doesn't support the default Windows event loop.

## Layout

- `backend/caace/config.py`: settings. A missing one stops startup with a readable message.
- `backend/caace/ai.py`: the only module that calls the AI providers: Groq, and Cohere for `rerank`. Failures raise `AIError` with a message for the user.
- `backend/caace/workflow.py`: the LangGraph workflow of a filing, paused at `review` until a person decides. Its saved progress holds which step is next and what the agents claim; steps work out every status again with `verify.assess` and read the rest from CAACE's tables, must be safe to repeat, and open their own database connection. Never rename `review`: paused filings wait there.
- `backend/caace/agents.py`: critic, supervisor and the specialists' second look with its tools, and the lines of the Agents tab. Each workflow step calls `start` first, which puts its agent in `filings.working` for the live view; whoever ends the work clears it. The critic's model may write only 1,000 tokens a minute on Groq's free plan, so keep its answers short.
- `backend/caace/hints.py`: "Search again": a person's hint for one term. The status is `SEARCHING` meanwhile, which closes the review; a failed search opens it again and never fails the filing.
- `backend/caace/ask.py`: questions about a filing, as a second LangGraph graph, run by its own job. First the AI rewords the question for the search. Statements are only shown after `verify.prove`. `regulations.py` uses the same checks.
- `backend/caace/auditor.py`: the auditor. It explains SEBI checks that aren't a pass (`Check.explainable`), with the graph of `ask.py` and its own prompt, and may quote the filing or `regulations.py`. `look` is the workflow step before `save`; `put` and `carry_out` are for a person who sends it later, in a job of its own. The result is final before it starts, a failure never fails the filing, and `load` returns only audits about the values as they are now (`Rule.facts`). Its statements never enter a report.
- `backend/caace/regulations.py`: SEBI's own words behind each check, and their explanation. The text must match the official PDF letter by letter, apart from amendment marks. A new rule in `rules.py` needs its text here.
- `backend/caace/memory.py`: lessons from approved corrections. A lesson must never hold a value: everything saved goes through `without_values`.
- `backend/caace/jobs.py`: Procrastinate app with three jobs: one starts a filing's workflow or carries it on, one answers a question, one sends the auditor to a check. Jobs are queued in Postgres, in the same transaction as the filing or the decision. Also starts jobs again whose worker was killed.
- `backend/caace/filings.py`: stores an upload, its pages and passages, and the terms that were read.
- `backend/caace/fields.py`: the types of filing and their terms, and how a type is recognised. Search, AI, quote check, API and site all use it. A new type is a new `Event` here, plus its calculation in `review.py`, its texts in `report.py` and `export.py`, and `eventTypes.js` in the frontend.
- `backend/caace/pdf.py`: upload checks, text with word positions, page images, passages.
- `backend/caace/search.py`: `find_passages` and `find_for_term` for terms, by key phrases, BM25 and meaning; names always bring the best passages of the cover page. `find` for questions and the agents' own words: several wordings, BM25 and meaning, then Cohere sorts the best 30. It never fails because of Cohere, and returns the `problem` to show. Meaning is compared with `pieces` of a passage (small-to-big); filings from before migration 0011 have one piece per passage.
- `backend/caace/extract.py`: the prompt of the first reading. One AI call per group of fields.
- `backend/caace/verify.py`: the quote check, and whether the values fit together. Only this module may decide that a term is Verified, or that a statement is proven (`prove`: the quote is there and has every number of the statement). `with_conflict` looks for another value of the same term anywhere in the filing, by `Field.stated`, but not of an earlier event; only a person can settle that, so no agent looks again. After a change here or to `stated`, run `measure.py --check-again` (needs the PDFs, no AI).
- `backend/caace/review.py`: corrections, notes, approve, reject and history. A corrected value lives only in `history`; `terms` keeps what was read from the PDF.
- `backend/caace/report.py`: the report's summary and its number check, with one more try for the AI. The rest of a report is fixed at approval.
- `backend/caace/export.py`: an approved report as PDF and JSON. It only repeats `reports.content`. Its number and date formats must match `value.js` and `format.js` in the frontend.
- `backend/caace/auth.py`: passwords, sessions and roles. Every route needs `Viewer`, `Analyst` or `Approver`; `tests/test_auth.py` lists the public ones.
- `backend/caace/users.py`: the command that manages accounts.
- `backend/caace/buyback.py`, `openoffer.py`, `rights.py`, `swap.py` (mergers and demergers): one calculation per type of filing. Their input and result models are the API contract. `inputs.py` has the number formats they share.
- `backend/caace/accuracy.py`: the Accuracy page. Works the results out from `backend/accuracy/readings.json` with the current quote check. `fair_test.json` keeps the last result on filings that were new then; replace it only with the next fair test. In `filings.json`, `held_back` filings are never used while changing prompts, search or checks; after a look at their results they no longer count as new, so fresh ones are needed for the next measurement. Those without a reading are set aside for that: don't read, search or open them before.
- `backend/accuracy/outcomes.json`: checks and calculations for every real filing, compared by `tests/test_real_outcomes.py`, which says how to update it.
- `backend/caace/tax.py`: tax rules by date. A change in the law is a new entry, never an edit to an old one.
- `backend/caace/rules.py`: SEBI checks: pass, fail or not checked, always with a reason. Each rule names the terms it uses and the question that the auditor asks.
- `backend/caace/workdays.py`: SEBI's own holidays. Add each new year when SEBI publishes it.
- `LEGAL_SOURCES.md`: the official text behind every rate and rule. Update it in the same commit as the code.
- `backend/caace/status.py`: database, worker and AI checks behind `/api/status`.
- `backend/caace/api.py`: FastAPI routes, all under `/api`.
- `backend/migrations/versions/`: Alembic migrations in plain SQL. There is no ORM. Never edit one that has been merged; add a new one. LangGraph's tables are here too; don't call its `setup()`.
- `backend/tests/conftest.py`: creates a temporary database per run and fakes Groq and Cohere at the HTTP level. Tests never call them.
- `backend/tests/files/*.html`: made-up filings, one per type. After changing one, run `node tests/make-letter.js` in `frontend/`, which also writes the samples that the site offers (`frontend/public/sample-*.pdf`), and update `backend/tests/fake_groq.py`.
- `frontend/src/api.js`: every API call. The frontend is plain JavaScript, so nothing checks these fields against the Pydantic models except the browser tests.
- `frontend/src/index.css`: colour tokens for light and dark, and the print styles.
- `frontend/tests/accessibility.spec.js`: checks every screen in light and dark with axe, and that the console stays empty. Add new screens there.

Compose settings come from `.env` (see `.env.example`). Only variables named in `docker-compose.yml` reach the containers.
