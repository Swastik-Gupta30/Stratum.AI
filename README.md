# CAACE

**Corporate Action Agentic Compliance Engine**

CAACE helps an analyst check Indian corporate-action filings: buybacks, open offers, rights issues, mergers and demergers. The design:

1. **AI reads the filing** and pulls out the key terms, each with the sentence it came from.
2. **Code checks the source**: a term counts as verified only if its quote is really in the PDF. Then a second AI model looks for quotes that were misunderstood, and a supervisor sends agents back for what is missing.
3. **Code does the maths and the rules**: yields, tax and SEBI checks are plain, tested Python. AI never calculates.
4. **A person decides**: they can correct any value, and nothing is final until they approve it.

> [!IMPORTANT]
> CAACE is being rebuilt. All five types of filing work, from the PDF to the approved report, and a public demo is still to come. The table shows what exists. Nothing here is investment or tax advice.

| Phase | What it adds | State |
|---|---|---|
| 1 | App shell, database, worker, health checks, tests | Built |
| 2 | Buyback maths, tax by date, SEBI rules, calculator page | Built |
| 3 | PDF upload and extraction with verified sources | Built |
| 4 | Review, correct, approve, history, logins | Built |
| Agents | LangGraph workflow, agents that check and repair each other's work, memory of corrections, a live view of the agents, searching again with a hint, questions about a filing, and SEBI rules explained | Built |
| 5 | Finished interface: home page with a sample letter, search and filters, open terms first, keyboard shortcuts, phone layout, and the report as PDF and JSON | Built |
| 6 | Open offers, rights issues, mergers and demergers, and an Accuracy page with results on real filings | Built |
| 7 | Public demo | Planned |

The earlier version is in the git history, up to commit `104fb5a`.

## Reading a filing

Open **Filings** and upload a PDF, or choose one of the samples, which are about made-up companies. CAACE recognises the type of filing, or you choose it. It reads the filing in the background, finds the terms, and marks each one on its page of the PDF. A long letter takes a few minutes on Groq's free plan.

| Type | Terms | What CAACE works out | SEBI checks |
|---|---|---|---|
| Buyback (tender offer) | 14 | Tendering against selling, after tax | 4 |
| Open offer | 13 | Tendering against selling, after tax | 5 |
| Rights issue | 10 | Buying the new shares, selling the rights or doing nothing, before tax | 2 |
| Merger | 6 | New shares for a holding, and their value at the prices you enter | None |
| Demerger | 6 | New shares for a holding. Their value can't be known before they are listed, and CAACE says so | None |

If a demerger creates several companies, only the first one is read.

Each term has one of three states:

- **Verified:** the quote is in the PDF word for word, it says what the value is, and the value was read from the PDF's own text.
- **Needs check:** the AI gave an answer, but the quote doesn't prove it, the critic doubts it, or it can't be right together with another value. The reason is shown.
- **Not found:** the AI found nothing. No value is made up.

The list of filings can be searched and filtered, and starts with those that need a person.

A filing takes four AI calls if everything is found at once, and around ten if agents have to look again. The report takes one or two more. Replies are saved, so trying again after a failure repeats no finished call. Scanned PDFs aren't supported yet.

### How well it works

The **Accuracy** page of the site compares CAACE with reference answers for 44 real filings. The answers were read from the PDFs without CAACE, and no person has checked them yet. The filings are in three groups:

- **14 were used while building.** The search, the prompts and the checks were adjusted on them.
- **15 were new.** They weren't opened until the code was final, and their answers were saved before CAACE's AI read them. The results below are from these.
- **15 are set aside for the next measurement.** Their answers are saved, and CAACE's AI hasn't read them. The buybacks, open offers and rights issues among them were drawn at random from SEBI's lists; the mergers and demergers were found with a web search.

CAACE read all 15 new filings once, on 29 and 30 December 2026. **161 of their 175 terms are right (92%).** That misses the target, which was at least 95% right and none wrong but Verified.

| New filings | Right | Need a check | Missed | Wrong but Verified |
|---|---|---|---|---|
| 7 buybacks | 95 of 98 | 2 | 0 | 1 |
| 3 open offers | 35 of 39 | 2 | 1 | 1 |
| 2 rights issues | 19 of 20 | 1 | 0 | 0 |
| 2 mergers | 10 of 12 | 2 | 0 | 0 |
| 1 demerger | 2 of 6 | 3 | 0 | 1 |

The three wrong values that were marked Verified:

- **Zee, payment date:** the letter gives 11 December in its definitions and 14 December in its schedule. CAACE took the first, the answer is the second.
- **Hittco, price agreed with the sellers:** the letter defines it as ₹15.30, but its table of prices says ₹14.50. CAACE took the first, the answer is the second.
- **Veranda, appointed date:** the filing has one for a merger and one for the demerger, and CAACE took the merger's. The AI quota ran out during this reading, so the agents' second look is missing.

So a real quote can still be the wrong one, above all if a filing contradicts itself. The other 14 readings took 43 to 160 seconds, 4 to 9 AI calls and 17,600 tokens on average. Of the 14 filings used while building, 9 have been read with this version: 79 of 84 terms are right, 4 need a check and 1 is wrong but Verified, because the company's former name was taken as a part of its name.

The page lists every term that wasn't right, and the filings that haven't been read yet. The AI's replies are saved in `backend/accuracy/readings.json`, and the results are worked out from them by the current code. The automatic tests do the same, and also repeat the calculations and SEBI checks for all 44 filings.

To read the filings that are still open with your own key, apart from those set aside:

```bash
docker compose run --rm --no-deps -v ./backend/accuracy:/app/accuracy -v ./samples:/samples api python accuracy/measure.py
```

**What the agents add.** Each reading saves the AI's first answers too, so the same reading can be scored twice: with the quote check only, and with the critic, the supervisor and the second look. So far this is known for 7 filings, all of them used while building:

| 68 terms in 7 filings | Right | Need a check | Missed | Wrong but Verified |
|---|---|---|---|---|
| Without the agents | 61 | 4 | 2 | 1 |
| With the agents | 64 | 3 | 0 | 1 |

The agents repaired four terms and made one worse: a merger's effective date that was rightly "Not found" became "Needs check". Seven filings are few, so this isn't proof yet.

**Does the search find the right place?** The AI only reads the passages that the search picks. `backend/accuracy/compare_search.py` counts how often those hold the proof of a value, for the 313 values in the 29 filings that aren't set aside. It needs no AI quota.

| Search by | All 29 filings | The 15 new ones |
|---|---|---|
| Keywords and meaning, as CAACE does | 306 of 313 | 164 of 170 |
| Only keywords | 304 of 313 | 166 of 170 |
| Only meaning | 275 of 313 | 144 of 170 |

So both together are barely better than keywords alone, and on the new filings slightly worse. Technojet's company name, the one term missed there, is an example: keywords alone bring up its passage, both together don't.

## Reviewing a filing

A filing that was read has six tabs next to its PDF:

- **Terms:** all terms, starting with those a person has to check. **Edit** corrects one and shows at once what that changes. Every correction needs a reason.
- **Outcome:** what the filing means for an investor you can change. Only values with proof in the PDF, or set by a person, enter the maths.
- **Checks:** the SEBI rules, each with its result, reason and source.
- **Ask:** questions about the filing, answered with quotes and pages. See below.
- **Agents:** who does what, and what each agent did: its searches, the doubts, and the supervisor's instructions. While a filing is being read, the page shows this live.
- **History:** who did what, when and why. The database refuses to change or delete these lines.

On a laptop, single keys move through the terms: `J` and `K` for the next and the previous one, `N` for the next one to check, `E` to edit and `?` for the list. They can be turned off there. On a phone, a switch shows either the details or the PDF.

**Search again:** on the Terms tab, if a value is missing or looks wrong, an analyst can give the agent a hint, such as “Look at the table on page 12”. The filing can't be changed or approved while the agent searches. What it finds has to pass the same quote check and the critic, and never replaces a better answer or a value that a person set. The hint and the result are in the history.

An approver then approves or rejects the filing. Approving needs every "Needs check" term to be settled first. It fixes the values, and CAACE writes the report. One more AI call words the summary, but the AI never writes a number: it writes codes such as `[offer_price]`, and code puts the approved values there. If the AI adds a number of its own, it is told so and tries once more. If that fails too, or the AI can't be reached, a summary put together by code is used, and the report says so.

The report can be printed, or downloaded as a **PDF** to pass on and as **JSON** for other programs. Both only repeat what was fixed at approval, and name the SHA-256 fingerprint of the filing they are about.

If two people work on the same filing, nobody can overwrite or approve something they haven't seen. If the worker is killed, the filing's workflow starts again by itself and carries on where it stopped.

## Questions and rules

- **Ask:** an analyst can ask about a filing in their own words. An agent searches the filing, opens pages, and answers in short statements, each with its own quote and page. Code shows a statement only if its quote is in the PDF word for word and contains every number and date of the statement. Then the critic says whether the quote really means that, and a doubt is shown beside the statement. If nothing can be proven, the page says so.
- **Explain this rule:** each SEBI check shows the exact words of the regulation, and an explanation in plain words that passes the same checks. The official text is there even if the AI fails.

The checks prove where a statement comes from and that its numbers are right. Whether it says exactly what the quote means is judged by an AI, which can miss something. So the quote is always shown. A question takes two to six AI calls, and a rule is explained once and then saved.

```mermaid
flowchart LR
    question([Question]) --> search[Search the filing]
    search --> agent[Agent chooses a move]
    agent -- search or open a page --> tools[Tools]
    tools --> agent
    agent -- answer --> check[Code checks quotes and numbers]
    check -- not proven, moves left --> agent
    check --> critic[Critic] --> answer([Answer with pages])
```

## The agents

| Agent | What it does |
|---|---|
| Price, Dates and Entitlement agents | Their names fit buybacks; in an open offer, for example, the third is the Acquirer agent. Each finds its own terms, with quotes. When sent back, it searches in its own words and opens pages, at most four moves |
| Critic | A second AI model. It looks for quotes that are real but say something else, such as the wrong date of a table. It can only raise a doubt, never mark anything Verified |
| Supervisor | Sees every open problem together, and decides who looks again, for what and where |
| Report writer | Words the summary, without numbers |

Between them stands code that no agent can overrule. It checks every quote against the PDF, checks that price times shares gives the total and that the dates are in a possible order, allows one second look, and never swaps a proven answer for a worse one. A broken SEBI rule isn't a reading problem, so agents are never asked to fix it.

**Memory of corrections:** when a filing is approved, every correction in it becomes a lesson: what went wrong, the person's reason, and how the filing worded it. Before a lesson is saved, numbers, months and company names are taken out, so it says where to look and never what to find. The agents get the lessons that fit best with their next question. The **Lessons** page lists them, and an approver can remove one.

## The workflow

Every filing goes through one [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) workflow:

```mermaid
flowchart LR
    parse[Read the PDF] --> price[Price agent]
    parse --> dates[Dates agent]
    parse --> entitlement[Entitlement agent]
    price & dates & entitlement --> check[Code checks quotes and numbers]
    check --> critic[Critic]
    critic -- problems, once --> supervisor[Supervisor]
    supervisor -. chosen agents look again .-> price & dates & entitlement
    critic --> review{{Pause: a person reviews}}
    supervisor -- nothing worth a second look --> review
    review -. a person's hint .-> again[One agent searches again, the critic checks]
    again --> review
    review -- approved --> learn[Remember corrections]
    learn --> report[Write the report]
    review -- rejected --> done([End])
    report --> done
```

LangGraph saves its progress in Postgres after every step. So a filing can wait for its review for weeks and through restarts, and a retry repeats only the steps that hadn't finished. The saved progress holds what comes next and what the agents claim so far. The proven terms, corrections and decisions live in CAACE's own tables.

## Accounts

There is no sign-up page. Create accounts in a terminal, in the main folder:

```bash
docker compose exec api python -m caace.users add priya "Priya Shah" approver
```

It asks for a password. The other commands are `password`, `role`, `disable` and `enable`.

| Role | May |
|---|---|
| Viewer | Read everything |
| Analyst | Also upload, correct and write notes |
| Approver | Also approve, reject and remove lessons |

The home page, the calculator, the accuracy page and the status page need no account.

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

3. Create your account, in a second terminal. It asks for a password:

   ```bash
   docker compose exec api python -m caace.users add yourname "Your Name" approver
   ```

4. Open <http://localhost:3000> and sign in. The Status page should show three ticks.

The database is created and updated automatically. If a port is taken, change `WEB_PORT` or `API_PORT` in `.env`.

If it stops with "CAACE can't start", the lines below that message name the setting to fix.

## How it fits together

```
React app ──► FastAPI ──► Postgres (data, job queue and workflow progress)
                             ▲
                  Worker ────┘        Groq (AI), used through backend/caace/ai.py
             (LangGraph workflow)
```

| Folder | Contents |
|---|---|
| `backend/caace` | API, worker, workflow, agents, memory, PDF reading, search, AI interface, quote check, maths, rules, review and accounts |
| `backend/accuracy` | Reference answers for real filings, saved AI replies, and the scripts that measure |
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

Checks: `npm run lint`, then `npm run test:browser`. Run `npx playwright install chromium` once first. The browser tests use a second Docker stack with its own empty database and a fake AI, so they never touch your filings or your Groq limit. Start it from the main folder:

```bash
docker compose -f docker-compose.yml -f docker-compose.browser-test.yml up -d --build --wait api worker
```

**Changing Python dependencies:** edit `requirements.in`, then regenerate the pinned files from `backend/`:

```bash
uv pip compile --python-version 3.12 --python-platform linux requirements.in -o requirements.txt
uv pip compile --python-version 3.12 --python-platform linux requirements-dev.in -o requirements-dev.txt
```

## Team

Aryan Agarwal and Swastik Gupta.
