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
| Agents | LangGraph workflow, agents that check and repair each other's work, memory of corrections, a live view of the agents, searching again with a hint, questions about a filing, SEBI rules explained, and an auditor that looks for the reason when a check isn't a pass | Built |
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
- **Needs check:** the AI gave an answer, but the quote doesn't prove it, the critic doubts it, the filing gives another value somewhere else, or it can't be right together with another term. The reason is shown.
- **Not found:** the AI found nothing. No value is made up.

The list of filings can be searched and filtered, and starts with those that need a person.

A filing takes four AI calls if everything is found at once, and around ten if agents have to look again. Each check that the auditor explains takes three to six more, and most filings need none. The report takes one or two more. Replies are saved, so trying again after a failure repeats no finished call. Scanned PDFs aren't supported yet.

### How well it works

The **Accuracy** page of the site compares CAACE with reference answers for 44 real filings. The answers were read from the PDFs without CAACE. Two numbers matter:

- **The fair test: 142 of 159 terms right (89.3%).** 15 of the filings were new to CAACE when it read them once, on 30 December 2026, after the code was final.
- **All 44 today: 459 of 487 terms right (94.2%),** 27 to check, 1 missed, none wrong but Verified. The search, the prompts and the checks were adjusted on these filings, the 15 included, so this isn't a fair test.

**The fair test.** The buybacks, open offers and rights issues among them were drawn at random from SEBI's lists; the mergers and demergers were found with a web search. The result misses the target, which is at least 95% right and none wrong but Verified.

| New filings | Right | Need a check | Missed | Wrong but Verified |
|---|---|---|---|---|
| 5 buybacks | 67 of 70 | 3 | 0 | 0 |
| 3 open offers | 32 of 39 | 5 | 0 | 2 |
| 2 rights issues | 17 of 20 | 3 | 0 | 0 |
| 2 mergers | 11 of 12 | 1 | 0 | 0 |
| 3 demergers | 15 of 18 | 3 | 0 | 0 |

- **The two wrong values** are the closing date and the payment date of one open offer, Reliable Ventures. In the text of its PDF, two rows of the schedule run together, so one quote has the dates of both rows. CAACE took the later one, and the quote check let it pass.
- **Of the 15 that need a check,** 10 have the right value. Five of those are false alarms of the check for second values: it took a different date, or the price of an earlier buyback, for another value of the same term.

**What changed since then.** If rows or columns of a table run together in a quote, its date now needs a check. The check for second values no longer reports an earlier buyback, the start of a period, the date of another column, or bids that are settled just before the payment. With the same AI replies, both wrong values now need a check, the five false alarms are gone, and no other term of the 44 filings changed.

An earlier fair test, on 29 December, had 161 of 175 terms right (92%) and three wrong but Verified: the filing gave a second value somewhere else. That is why code looks for second values.

The page lists every term that wasn't right. The AI's replies are saved in `backend/accuracy/readings.json`, and the results are worked out from them by the current code. The automatic tests do the same, and also repeat the calculations and SEBI checks for all 44 filings.

To read a filing again with your own key, add its name from `filings.json`:

```bash
docker compose run --rm --no-deps -v ./backend/accuracy:/app/accuracy -v ./samples:/samples api python accuracy/measure.py bb-nava
```

**What the agents add.** Each reading saves the AI's first answers too, so the same reading can be scored twice: with the quote check only, and with the critic, the supervisor and the second look. On the 15 new filings, as measured in the fair test:

| 159 terms in 15 new filings | Right | Need a check | Missed | Wrong but Verified |
|---|---|---|---|---|
| Without the agents | 137 | 20 | 1 | 1 |
| With the agents | 142 | 15 | 0 | 2 |

The agents settled seven terms and caught a wrong company name. But they also doubted two right terms, and the two wrong dates come from their second look: before it, both were marked "Needs check". With today's quote check, those two need a check again. Together with 12 other filings, it is now 268 of 296 right without the agents and 279 with them, and none wrong but Verified with them.

**Does Ask answer correctly?** 30 everyday questions about the 15 new filings, two for each, were written with their answers before any was asked. Six of them have no answer in the filing, so CAACE should say that. Each was asked once:

| 30 questions about 15 new filings | |
|---|---|
| Right | 20 |
| Shown with a doubt of the critic | 1 |
| Not answered | 7 |
| Not the expected answer | 2 |

- **Not answered:** four failed because the AI's answer didn't have the expected format, even after another try. In the other three, about money, CAACE found something but couldn't prove it, so it showed nothing.
- **Not the expected answer:** both statements are backed by the filing but incomplete. One gives the rule for when the new shares start trading instead of the date. The other leaves out who gets preference.

So Ask fails by saying too little: no statement that it showed was false. Since then, an unusable reply gets a second try, and if the critic's reply can't be used, the answer is still shown, with a doubt. The four failed questions worked when they were asked again, but that isn't a fair test. The script is `backend/accuracy/measure_ask.py`, and the Accuracy page lists every question.

**Does the search find the right place?** The AI only reads the passages that the search picks. `backend/accuracy/compare_search.py` counts how often those hold the proof of a value, for the 313 values in the 29 filings that were known at the time. For each value there is an everyday question, such as “When will I get the money?”, written before any search was tried on it. Each row adds one thing to the row above:

| Search for a question | Best passage has the proof | One of the best 5 has it |
|---|---|---|
| Keywords and meaning, close to the search before | 15.6% | 47.2% |
| + BM25 for the keywords | 14.3% | 47.6% |
| + small pieces for the meaning | 20.1% | 55.9% |
| + other wordings by AI | 38% | 68% |
| + Cohere sorts the best 30, as CAACE does | 54.9% | 87.8% |

So Cohere and the other wordings help most, and BM25 alone changes almost nothing. The agent gets the best 5 and can search again or open pages, so a miss isn't yet a wrong answer.

For the first reading, which knows the usual words for each term, there was little left to gain: the passages for the AI hold 312 of the 313 values. Without small pieces it is 309, and without BM25 310. The parts of the search were chosen on these same 29 filings, so expect less on others.

## Reviewing a filing

A filing that was read has six tabs next to its PDF:

- **Terms:** all terms, starting with those a person has to check. **Edit** corrects one and shows at once what that changes. Every correction needs a reason.
- **Outcome:** what the filing means for an investor you can change. Only values with proof in the PDF, or set by a person, enter the maths.
- **Checks:** the SEBI rules, each with its result, reason and source. If one isn't a pass, the auditor's explanation is there too.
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
- **The auditor:** code decides every check, and most pass. If one fails, or its facts don't settle it, the auditor searches the filing for the reason, and may quote SEBI's text too. Its statements pass the same checks as an answer. It can't change a result, and it says so if the filing explains nothing. It runs before the review opens, for up to three checks. After a correction an analyst can send it again, because what it found was about the old values. Its statements aren't part of the report.

**How the search works.** People ask “When will I get the money?”, and the filing says “Last date of payment of consideration”. So the search has four parts:

1. **Other wordings:** a small AI model rewrites the question as three short searches in the filing's own language.
2. **BM25 and meaning:** for each wording, BM25 ranks the passages by their words, and an embedding model that runs in CAACE ranks them by meaning. The rankings are merged by reciprocal rank fusion.
3. **Small-to-big:** the meaning is compared with small pieces of a passage, such as a few rows of a table, because a small piece is about one thing. The agent still gets the whole passage.
4. **Reranking:** Cohere's `rerank-v5.0-pro` reads the best 30 passages and sorts them. If it can't be reached or its limit is used up, the search works without it, and “How the agent got there” says so.

The agents use the same search when they look again in their own words. For the first reading, CAACE knows how filings usually word each term. There it searches by key phrases, BM25 and small pieces, without rewording or Cohere.

The checks prove where a statement comes from and that its numbers are right. Whether it says exactly what the quote means is judged by an AI, which can miss something. So the quote is always shown. A question takes three to seven AI calls, and a rule is explained once and then saved.

```mermaid
flowchart LR
    question([Question]) --> reword[AI rewords the question]
    reword --> search[Search the filing]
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
| Auditor | Looks for what explains a SEBI check that isn't a pass, in the filing and in SEBI's text. It works like the agent behind Ask, at most four moves a check |
| Report writer | Words the summary, without numbers |

Between them stands code that no agent can overrule. It checks every quote against the PDF, looks for places where the filing gives another value, checks that price times shares gives the total and that the dates are in a possible order, allows one second look, and never swaps a proven answer for a worse one. A broken SEBI rule isn't a reading problem, so no agent is asked to fix it. The auditor only looks for the reason.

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
    critic --> auditor[Auditor explains checks that aren't a pass]
    supervisor -- nothing worth a second look --> auditor
    auditor --> review{{Pause: a person reviews}}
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

1. Copy `.env.example` to `.env` and paste your key after `GROQ_API_KEY=`. A free [Cohere key](https://dashboard.cohere.com/api-keys) after `COHERE_API_KEY=` is optional: it makes the search for questions better. The free one isn't meant for commercial use, and the searched passages are sent to Cohere.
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
                  Worker ────┘        Groq (AI) and Cohere (reranking), used
             (LangGraph workflow)     through backend/caace/ai.py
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
