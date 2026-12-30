# CAACE

**Corporate Action Agentic Compliance Engine**

[![CI](https://github.com/aryan252006-creator/Stratum.AI/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/aryan252006-creator/Stratum.AI/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-multi--agent-1C3C3C)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-20232A?logo=react)
![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white)

CAACE is a multi-agent system that reads Indian corporate-action filings and shows the proof for every number. LangGraph agents find the terms of a buyback, open offer, rights issue, merger or demerger. Plain, tested code then checks every quote against the PDF, does the maths and applies SEBI's rules. A person makes the final decision.

![The terms of a buyback next to the PDF, with the proof of the buyback price highlighted](.github/images/terms.png)

<sub>The screenshots show a sample filing about a made-up company.</sub>

## Contents

- [Why CAACE](#why-caace)
- [Features](#features)
- [Architecture](#architecture)
- [Results](#results)
- [Getting started](#getting-started)
- [Development](#development)
- [Limitations](#limitations)

## Why CAACE

A letter of offer can run to more than a hundred pages, and one wrong date or price changes what a shareholder should do. Language models read such documents well, but they can also return a wrong number that looks right. So CAACE divides the work:

| | Does | Never does |
|---|---|---|
| **AI agents** | Find terms, quote the source, doubt each other's work, explain | Calculate, mark a term as verified, approve |
| **Code** | Checks quotes and numbers, calculates, applies tax and SEBI rules | Guess a missing value |
| **People** | Correct, approve or reject | – |

## Features

- **Verified extraction.** A term is *Verified* only if its quote is in the PDF word for word and proves the value. Otherwise it is *Needs check*, with the reason, or *Not found*.
- **Agents that check each other.** A critic, which is a different AI model, looks for quotes that are real but mean something else. A supervisor decides which agent looks again, for what and where.
- **Ask the filing.** Questions in everyday words are answered in short statements, each with a quote and page that code has checked.
- **SEBI checks with sources.** Each check passes, fails or says why it can't tell, next to the regulation's own words. If one doesn't pass, an auditor agent looks for the reason in the filing.
- **What it means for a shareholder.** After-tax comparison of tendering and selling, under the tax rules in force on the payment date.
- **Human review.** Corrections need a reason, the history can't be changed, and an approved filing becomes a report as PDF and JSON.
- **Memory of corrections.** Approved corrections become lessons that tell agents where to look, never which value to find.
- **Live view of the agents,** and "Search again" with a hint from a person.

| Filing | Terms | What CAACE works out | SEBI checks |
|---|---|---|---|
| Buyback (tender offer) | 14 | Tendering against selling, after tax | 4 |
| Open offer | 13 | Tendering against selling, after tax | 5 |
| Rights issue | 10 | Buying the new shares, selling the rights or doing nothing, before tax | 2 |
| Merger | 6 | New shares for a holding, and their value at prices you enter | – |
| Demerger | 6 | New shares for a holding | – |

<table>
  <tr>
    <td width="50%"><img src=".github/images/agents.png" alt="The Agents tab, with each agent and its state"></td>
    <td width="50%"><img src=".github/images/ask.png" alt="A question answered with a quote, and a doubt raised by the critic"></td>
  </tr>
  <tr>
    <td>The agents of a filing, and what each one did</td>
    <td>An answer with its proof, and the critic's doubt about its wording</td>
  </tr>
</table>

## Architecture

```mermaid
flowchart LR
    browser[React app] --> api[FastAPI]
    api --> db[(PostgreSQL + pgvector<br>data, job queue, workflow progress)]
    worker[Worker<br>LangGraph workflows] --> db
    api --> ai
    worker --> ai[Groq: AI models<br>Cohere: reranking]
```

| Layer | Technology |
|---|---|
| Agents | LangGraph with a PostgreSQL checkpointer, `gpt-oss-120b` and `qwen3.8-27b` on Groq |
| Search | BM25, FastEmbed (`bge-small-en-v1.5`) with pgvector, Cohere `rerank-v5.0-pro` |
| Backend | Python 3.12, FastAPI, Pydantic, Procrastinate, Alembic, pdfplumber |
| Frontend | React 19, Vite, Tailwind CSS, TanStack Query |
| Quality | pytest, mypy, Ruff, Playwright, axe, GitHub Actions, Docker Compose |

### The workflow of a filing

```mermaid
flowchart TD
    parse[Read the PDF] --> agents[Price, Dates and Entitlement agents<br>in parallel]
    agents --> check[Code checks quotes and numbers]
    check --> critic[Critic]
    critic -- problems, once --> supervisor[Supervisor]
    supervisor -. chosen agents look again .-> agents
    critic --> auditor[Auditor]
    supervisor -- nothing worth a second look --> auditor
    auditor --> review{{A person reviews}}
    review -. hint .-> again[One agent searches again]
    again --> review
    review -- approved --> learn[Remember corrections]
    learn --> report[Write the report]
    review -- rejected --> done([End])
    report --> done
```

- **Limits set in code.** Agents choose their own searches and pages, but get one second look of at most four moves. The critic can lower a term's status and never raise it.
- **A pause that lasts.** LangGraph saves its progress in PostgreSQL after every step. A filing can wait for its review for weeks and through restarts, and a retry repeats only unfinished steps.
- **No numbers written by AI.** In a report's summary the AI writes codes such as `[offer_price]`, and code fills in the approved values.

### The search

People ask "When will I get the money?", while the filing says "Last date of payment of consideration". For questions, CAACE searches in four steps:

1. **Rewording:** an AI model rewrites the question as three searches in the filing's language.
2. **Hybrid search:** BM25 ranks passages by words and embeddings rank them by meaning. Reciprocal rank fusion merges the rankings.
3. **Small-to-big:** small pieces, such as a few rows of a table, are compared, but the agent gets the whole passage.
4. **Reranking:** Cohere sorts the best 30 passages. If it can't be reached, the search works without it and says so.

## Results

All results come from real filings. The reference answers, the saved AI replies and the scripts that measure are in [`backend/accuracy`](backend/accuracy). The app's **Accuracy** page lists every term and question that went wrong.

### Reading filings

On **15 filings that CAACE had never seen**, read once on 30 December 2026 after the code was final, **142 of 159 terms were right (89.3%)**:

| New filings | Right | Needs check | Missed | Wrong but Verified |
|---|---|---|---|---|
| 5 buybacks | 67 of 70 | 3 | 0 | 0 |
| 3 open offers | 32 of 39 | 5 | 0 | 2 |
| 2 rights issues | 17 of 20 | 3 | 0 | 0 |
| 2 mergers | 11 of 12 | 1 | 0 | 0 |
| 3 demergers | 15 of 18 | 3 | 0 | 0 |
| **All** | **142 of 159** | **15** | **0** | **2** |

Both wrong values came from one PDF in which two table rows run together. The quote check now catches that. On all 44 filings, the current code gets 459 of 487 terms right (94.2%), with 27 to check, 1 missed and none wrong but Verified. That isn't a test on new filings, because CAACE was improved with them.

**What the agents add.** On the same 15 filings, the first reading with the quote check alone had 137 terms right, 20 to check, 1 missed and 1 wrong. With the critic, the supervisor and the second look it was 142, 15, 0 and 2.

### Searching

How often the search finds the passage that proves a value, for everyday questions about 313 values in 29 filings. Each row adds one part to the row above:

| Search | Best passage has the proof | One of the best 5 has it |
|---|---|---|
| Keywords and meaning | 15.6% | 47.2% |
| + BM25 for the keywords | 14.3% | 47.6% |
| + small pieces for the meaning | 20.1% | 55.9% |
| + rewording by AI | 38.0% | 68.0% |
| + Cohere reranking | **54.9%** | **87.8%** |

The parts were chosen on these same filings, so expect less on others.

### Answering questions

Of 30 questions about the 15 new filings, written with their answers beforehand, 20 were answered right and 1 was shown with a doubt. 7 weren't answered, and 2 answers were backed by the filing but incomplete. No statement shown was false.

## Getting started

You need [Docker](https://docs.docker.com/get-started/get-docker/) and a free [Groq API key](https://console.groq.com/keys). A [Cohere key](https://dashboard.cohere.com/api-keys) is optional and improves the search for questions.

1. Get the code and create the settings file:

   ```bash
   git clone https://github.com/aryan252006-creator/Stratum.AI.git
   cd Stratum.AI
   cp .env.example .env
   ```

2. Paste your key after `GROQ_API_KEY=` in `.env`, then start everything:

   ```bash
   docker compose up --build
   ```

3. In a second terminal, create your account. It asks for a password:

   ```bash
   docker compose exec api python -m caace.users add yourname "Your Name" approver
   ```

4. Open <http://localhost:3000>, sign in and choose one of the sample filings.

The buyback calculator and the Accuracy page work without an account. The API documentation is at <http://localhost:8100/api/docs>.

| Role | May |
|---|---|
| Viewer | Read everything |
| Analyst | Also upload, correct, ask and write notes |
| Approver | Also approve, reject and remove lessons |

| Setting in `.env` | Purpose |
|---|---|
| `GROQ_API_KEY` | Required |
| `LLM_MODEL`, `CRITIC_MODEL` | The models on Groq. Both must support strict structured output |
| `COHERE_API_KEY`, `RERANK_MODEL` | Optional reranking. The free key isn't meant for commercial use |
| `WEB_PORT`, `API_PORT` | Change them if a port is taken |

Text from a filing is sent to Groq and, if you set a Cohere key, to Cohere.

## Development

```
backend/caace        API, worker, agents, search, quote check, calculations and rules
backend/accuracy     Reference answers, saved AI replies and measuring scripts
backend/migrations   Database changes, applied at startup
backend/tests        Backend tests
frontend/src         React app
frontend/tests       Browser and accessibility tests
```

**Backend:** lint, type check and tests, in a temporary database:

```bash
docker compose run --rm --build test
```

**Frontend:** needs Node 22.12 or newer. With the Docker stack running, this serves the app with live reload at <http://localhost:5173>:

```bash
cd frontend
npm ci
npm run dev
```

**Browser tests:** they use a second stack with its own database and a fake AI, so they need no key. Start it from the main folder:

```bash
docker compose -f docker-compose.yml -f docker-compose.browser-test.yml up -d --build --wait api worker
cd frontend
npm run lint
npx playwright install chromium
npm run test:browser
```

GitHub Actions runs all these checks on every push to `main`, and also starts the app from scratch as described above.

## Limitations

- Scanned PDFs aren't supported. A PDF can have up to 200 pages and 25 MB.
- If a demerger creates several companies, only the first one is read.
- Tax is worked out for buybacks and open offers only.
- Groq's free plan limits how many filings can be read in a day, and a long filing takes a few minutes.

Every tax rate and SEBI rule is listed with its official source in [LEGAL_SOURCES.md](LEGAL_SOURCES.md).

CAACE gives information. It isn't investment, tax or legal advice.
