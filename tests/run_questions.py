"""Ask the agent the test questions and save the answers next to the expected ones.

Calls the paid OpenAI API: about $0.30 for the 20 questions on gpt-6.1-terra.

uv run python -m tests.run_questions
uv run python -m tests.run_questions --model gpt-6-luna --questions extra_questions.csv
"""

import argparse
import csv
import re
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src.agent import build_agent
from src.config import load_settings
from src.metrics import Metrics
from src.search import open_search

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
# USD per 1M tokens (input, output), from the PRD. Cached input is billed for less, so the cost
# shown is an upper limit.
PRICES = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6.2-sol": (2.00, 10.00),
}
NUMBER = re.compile(r"\d+(?:[ ,\u00a0\u202f]\d{3})*(?:\.\d+)?(?!\d)")
BREWER = r"(?:AB InBev|Heineken|Carlsberg|Asahi|Molson Coors)"
CITATION = re.compile(
    rf"({BREWER} (?:Q3|FY) 20\d\d [\w -]+?), pp?\. ?(\d+(?:(?:, | and |, p\. |[-\u2013])\d+)*)"
)


def numbers(text: str) -> set[float]:
    """Figures in a text, ignoring signs, years, dates and quarter names."""
    text = re.sub(
        r"\b(?:Q[1-4]|[1-4]Q\d*|FY|9M)\s?(?:20\d\d)?|\bpp?\. ?\d+(?:(?:, |[-\u2013])\d+)*",
        " ",
        text,
    )
    found = {float(re.sub(r"[ ,\u00a0\u202f]", "", n)) for n in NUMBER.findall(text)}
    return {n for n in found if not (n.is_integer() and 2015 <= n <= 2035)}


def citations(text: str) -> set[tuple[str, int]]:
    cited = set()
    for title, pages in CITATION.findall(text):
        for first, last in re.findall(r"(\d+)(?:[-\u2013](\d+))?", pages):
            cited |= {(title, page) for page in range(int(first), int(last or first) + 1)}
    return cited


def unreadable_sources(answer: str, titles: set[str]) -> list[str]:
    """Entries on the Sources line that don't name a document the tools returned."""
    line = answer.rpartition("Sources:")[2] if "Sources:" in answer else ""
    entries = [entry.strip(" *.\n") for entry in line.split(";")]
    return [e for e in entries if e and not any(e.startswith(f"{t}, p") for t in titles)]


def looked_up(tool_results: list[str]) -> set[tuple[str, int]]:
    text = "\n".join(tool_results)
    pages = re.findall(r'"title": "([^"]+)", "file": "[^"]+", "page": "(\d+)"', text)
    pages += re.findall(r"^\[(.+), p\. (\d+)\]$", text, re.MULTILINE)
    return {(title, int(page)) for title, page in pages}


def ask(agent, question: str) -> dict:
    started = time.perf_counter()
    first_words, final = None, None
    for event in agent.run(
        question, session_id=str(uuid.uuid4()), stream=True, yield_run_output=True
    ):
        if getattr(event, "event", "") == "RunContent" and event.content and first_words is None:
            first_words = time.perf_counter() - started
        if type(event).__name__ == "RunOutput":
            final = event
    return {
        "answer": final.content or "",
        "tools": final.tools or [],
        "input_tokens": final.metrics.input_tokens,
        "output_tokens": final.metrics.output_tokens,
        "first_words_s": round(first_words or 0, 1),
        "total_s": round(time.perf_counter() - started, 1),
    }


def check(row: dict, answer: str, tool_results: list[str]) -> dict:
    expected = numbers(row["expected_answer"])
    given = numbers(answer.rpartition("Sources:")[0] or answer)
    known = numbers("\n".join(tool_results)) | numbers(row["question"])
    # AB InBev's volumes are stored in millions of hectolitres, and may be rounded in an answer.
    unsupported = {
        n for n in given if n not in known and not any(abs(n - k) < 0.051 and k > 10 for k in known)
    }
    cited, pages = citations(answer), looked_up(tool_results)
    return {
        "expected_figures_missing": sorted(expected - given),
        "figures_not_from_tools": sorted(unsupported),
        "pages_not_looked_up": sorted(cited - pages),
        "sources_not_recognised": unreadable_sources(answer, {title for title, _ in pages}),
        "has_source": bool(cited) or not given,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default=load_settings().chat_model)
    parser.add_argument("--effort", default="low")
    parser.add_argument("--questions", default="test_questions.csv")
    parser.add_argument("--ids", help="only these question ids, such as 7,9")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # the Windows console can't print every symbol

    with (HERE / args.questions).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if args.ids:
        rows = [row for row in rows if row["id"] in args.ids.split(",")]
    metrics, search = Metrics(), open_search()
    price_in, price_out = PRICES[args.model]

    def run(row: dict) -> dict:
        try:
            agent = build_agent(args.model, args.effort, metrics, search)
            result = ask(agent, row["question"])
        except Exception as error:  # noqa: BLE001 - one failure shouldn't lose the other answers
            return {**row, "answer": f"ERROR {type(error).__name__}: {error}"}
        tools = result.pop("tools")
        tokens = result["input_tokens"] * price_in + result["output_tokens"] * price_out
        return {
            **row,
            **result,
            "cost_usd": round(tokens / 1_000_000, 4),
            "tools_used": "; ".join(f"{t.tool_name}({t.tool_args})" for t in tools),
            **check(row, result["answer"], [str(t.result) for t in tools]),
        }

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(run, rows))

    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{Path(args.questions).stem}_{args.model}_{args.effort}.csv"
    if not args.ids:
        columns = list(dict.fromkeys(key for r in results for key in r))
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns)
            writer.writeheader()
            writer.writerows(results)

    for r in results:
        print(f"\n=== {r['id']} {r['category']}: {r['question']}\n{r['answer']}")
        print(f"--- expected: {r['expected_answer']}\n--- fails if: {r['fails_if']}")
        print(f"--- tools: {r.get('tools_used')}")
        for key in (
            "expected_figures_missing",
            "figures_not_from_tools",
            "pages_not_looked_up",
            "sources_not_recognised",
        ):
            if r.get(key):
                print(f"--- {key}: {r[key]}")
        if not r.get("has_source", True):
            print("--- NO SOURCE")
    done = [r for r in results if "cost_usd" in r]
    if done:
        costs, waits = [r["cost_usd"] for r in done], sorted(r["first_words_s"] for r in done)
        print(f"\n{args.model} ({args.effort}): {len(done)} of {len(results)} answered")
        print(f"cost: average ${sum(costs) / len(costs):.4f}, highest ${max(costs):.4f}")
        print(f"first words: median {waits[len(waits) // 2]}s, slowest {waits[-1]}s")


if __name__ == "__main__":
    main()
