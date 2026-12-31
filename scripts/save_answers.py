"""Write the free answers behind the starter questions and brewer buttons.

Calls the paid OpenAI API (about $0.10). Bruno reads the new answers before they go live.

uv run python -m scripts.save_answers
uv run python -m scripts.save_answers --only why,asahi
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor

from src.agent import build_agent
from src.config import SAVED_ANSWERS_JSON
from src.metrics import Metrics
from src.search import open_search
from tests.run_questions import ask, check

BREWER_PROMPT = (
    "How was {name}'s third quarter of 2026? Cover revenue, volume and profit where the reports "
    "give them, and the main reason behind the result."
)
# key: (the question on screen, what the agent is asked)
QUESTIONS = {
    "growth": ("Who grew revenue fastest in Q3 2026?", None),
    "outlook": (
        "What is each brewer’s outlook for 2026?",
        "What is each of the five brewers' outlook for 2026? Say who changed theirs in Q3 2026.",
    ),
    "why": ("Why did Molson Coors’ net sales fall in Q3 2026?", None),
    "noalc": ("How is no-alcohol beer doing in Q3 2026?", None),
    "abi": ("How was AB InBev’s Q3?", BREWER_PROMPT.format(name="AB InBev")),
    "heineken": ("How was Heineken’s Q3?", BREWER_PROMPT.format(name="Heineken")),
    "carlsberg": ("How was Carlsberg’s Q3?", BREWER_PROMPT.format(name="Carlsberg")),
    "asahi": ("How was Asahi’s Q3?", BREWER_PROMPT.format(name="Asahi")),
    "molson_coors": ("How was Molson Coors’ Q3?", BREWER_PROMPT.format(name="Molson Coors")),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="only these keys, such as why,asahi")
    only = parser.parse_args().only
    keys = only.split(",") if only else list(QUESTIONS)
    sys.stdout.reconfigure(encoding="utf-8")
    metrics, search = Metrics(), open_search()

    def answer(key: str) -> tuple[str, dict, list[str]]:
        question, prompt = QUESTIONS[key]
        result = ask(build_agent(metrics=metrics, search=search), prompt or question)
        tool_results = [str(tool.result) for tool in result["tools"]]
        row = {"question": prompt or question, "expected_answer": ""}
        problems = check(row, result["answer"], tool_results)
        flags = [name for name, found in problems.items() if found and name != "has_source"]
        flags += [] if problems["has_source"] else ["no source"]
        return key, {"question": question, "answer": result["answer"]}, flags

    saved = {}
    if SAVED_ANSWERS_JSON.exists():
        saved = json.loads(SAVED_ANSWERS_JSON.read_text(encoding="utf-8"))
    with ThreadPoolExecutor(4) as pool:
        for key, entry, flags in pool.map(answer, keys):
            saved[key] = entry
            print(f"\n=== {key}: {entry['question']}\n{entry['answer']}")
            if flags:
                print(f"--- CHECK: {', '.join(flags)}")
    ordered = {key: saved[key] for key in QUESTIONS if key in saved}
    SAVED_ANSWERS_JSON.write_text(
        json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
