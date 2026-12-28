# CAACE

**Corporate Action Agentic Compliance Engine**

CAACE helps an analyst check Indian corporate-action filings such as buybacks and open offers. The design:

1. **AI reads the filing** and pulls out the key terms, each with the sentence it came from.
2. **Code checks the source**: a term counts as verified only if its quote is really in the PDF.
3. **Code does the maths and the rules**: yields, tax and SEBI checks are plain, tested Python. AI never calculates.
4. **A person decides**: they can correct any value, and nothing is final until they approve it.

> [!IMPORTANT]
> CAACE is being rebuilt, and only the foundation and the buyback calculator work today. The table shows what exists. Nothing here is investment or tax advice.

| Phase | What it adds | State |
|---|---|---|
| 1 | App shell, database, worker, health checks, tests | Built |
| 2 | Buyback maths, tax by date, SEBI rules, calculator page | Built |
| 3 | PDF upload and extraction with verified sources | Next |
| 4 | Review, correct, approve, history, logins | Planned |
| 5 | Finished interface | Planned |
| 6 | Other event types and published accuracy results | Planned |
| 7 | Public demo | Planned |

The earlier version is in the git history, up to commit `104fb5a`.

## The buyback calculator

Open **Calculator** in the menu. It needs no upload and no AI. It compares tendering shares in a buyback with selling them in the market, after tax, under the rules in force on the payment date, and checks the offer's dates and size against SEBI's limits. It starts with the real Infosys buyback of 2025.

Every rate and rule is listed with its official source in [LEGAL_SOURCES.md](LEGAL_SOURCES.md).

## Run it

You need [Docker](https://docs.docker.com/get-started/get-docker/) and a free [Groq API key](https://console.groq.com/keys).

1. Copy `.env.example` to `.env` and paste your key after `GROQ_API_KEY=`.
2. Start everything:

   ```bash
   docker compose up --build
   ```

3. Open <http://localhost:3000>. The System status page should show three ticks.

The database is created and updated automatically. If a port is taken, change `WEB_PORT` or `API_PORT` in `.env`.

If it stops with "CAACE can't start", the lines below that message name the setting to fix.

## How it fits together

```
React app ──► FastAPI ──► Postgres (data and job queue)
                             ▲
                  Worker ────┘        Groq (AI), used through backend/caace/ai.py
```

| Folder | Contents |
|---|---|
| `backend/caace` | API, worker, settings, AI interface |
| `backend/migrations` | Database changes, applied in order at startup |
| `frontend/src` | React app |

## Develop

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

Checks: `npm run lint`, then `npm run test:browser`, which needs the Docker stack running too. Run `npx playwright install chromium` once first.

**Changing Python dependencies:** edit `requirements.in`, then regenerate the pinned files from `backend/`:

```bash
uv pip compile --python-version 3.12 --python-platform linux requirements.in -o requirements.txt
uv pip compile --python-version 3.12 --python-platform linux requirements-dev.in -o requirements-dev.txt
```

## Team

Aryan Agarwal and Swastik Gupta.
