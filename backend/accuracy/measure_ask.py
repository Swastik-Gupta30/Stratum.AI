"""Ask the questions of ask_questions.json with the real AI, and save what it says in ask.json.

    docker compose run --rm --no-deps -v ./backend/accuracy:/app/accuracy -v ./samples:/samples \
        api python accuracy/measure_ask.py [name of a filing ...]

The questions and their answers were written from the PDFs before any of them was asked. `has` are
patterns that have to be in what CAACE shows. A question without an answer isn't answered by the
filing, so nothing should be shown.

It uses the filings that `measure.py` has read, in the same database, and asks each question once.
A question takes 3 to 8 calls. With WAIT=1 it waits for more quota instead of stopping.
"""

import asyncio
import json
import sys
from datetime import date
from typing import Any

from measure import FILES, WAIT, prepare_database

from caace import ai, ask, filings
from caace.config import get_settings
from caace.db import connect
from caace.review import event_of

SAVED = FILES / "ask.json"


async def answer(name: str, question: str) -> dict[str, Any]:
    async with await connect() as connection:
        cursor = await connection.execute(
            """SELECT id FROM filings WHERE filename = %s
               AND EXISTS (SELECT 1 FROM terms WHERE filing_id = filings.id)
               ORDER BY created_at DESC LIMIT 1""",
            [name],
        )
        filing = await cursor.fetchone()
        if not filing:
            sys.exit(f"{name} hasn't been read yet. Run measure.py first.")
        filing_id = str(filing["id"])
        steps: list[str] = []

        async def tell(text: str) -> None:
            steps.append(text)

        event = await event_of(connection, filing_id)
        pages = await filings.load_pages(connection, filing_id)
        done = await ask.run(ask.Context(connection, filing_id, event, question, pages, tell))
        return {
            "question": question,
            "points": [point.model_dump(exclude={"quote_boxes"}) for point in done["points"]],
            "left_out": done["left_out"],
            "steps": steps,
        }


async def main() -> None:
    questions = json.loads((FILES / "ask_questions.json").read_text(encoding="utf-8"))
    settings = get_settings()
    saved = json.loads(SAVED.read_text(encoding="utf-8")) if SAVED.exists() else {}
    saved = saved or {
        "model": settings.llm_model,
        "critic": settings.critic_model,
        "measured_on": None,
        "filings": {},
    }
    for name in sys.argv[1:] or questions:
        said = saved["filings"].setdefault(name, [])
        for asked in questions[name][len(said) :]:
            while True:
                try:
                    said.append(await answer(name, asked["question"]))
                    break
                except ai.AIError as error:
                    if "usage limit" not in str(error):
                        said.append({"question": asked["question"], "error": str(error)})
                        break
                    if not WAIT:
                        sys.exit(f"{name}: {error}")
                    print(f"{name}: waiting for the quota", flush=True)
                    await asyncio.sleep(10 * 60)
            saved["measured_on"] = date.today().isoformat()
            text = json.dumps(saved, ensure_ascii=False, indent=1)
            SAVED.write_text(text + "\n", encoding="utf-8", newline="\n")
            print(f"{name}: {json.dumps(said[-1], ensure_ascii=False)}", flush=True)


if __name__ == "__main__":
    prepare_database()
    asyncio.run(main())
