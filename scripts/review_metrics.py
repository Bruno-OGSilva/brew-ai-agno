"""Check each drafted figure against its report page. Local use only:

uv run streamlit run scripts/review_metrics.py
"""

import csv
import os
import sys
from pathlib import Path

import pymupdf
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import METRICS_CSV
from src.metrics import growth_numbers, printed_forms, read_metrics


def save(rows: list[dict]) -> None:
    draft = METRICS_CSV.with_suffix(".tmp")
    with draft.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(draft, METRICS_CSV)


def mark(index: int, key: str) -> None:
    rows = read_metrics()  # read again, in case the file changed since the page loaded
    rows[index]["checked"] = "yes" if st.session_state[key] else "no"
    save(rows)


@st.cache_data
def page_image(file: str, page: int, numbers: tuple[str, ...]) -> bytes:
    with pymupdf.open(ROOT / file) as pdf:
        sheet = pdf[page - 1]
        for number in numbers:
            for form in printed_forms(number):
                for box in sheet.search_for(form):
                    sheet.add_highlight_annot(box)
        return sheet.get_pixmap(dpi=150).tobytes("png")


def main() -> None:
    st.set_page_config(page_title="Check the figures", layout="wide")
    rows = read_metrics()
    pages: dict[tuple[str, int], list[int]] = {}
    for i, row in enumerate(rows):
        pages.setdefault((row["file"], int(row["page"])), []).append(i)

    done = sum(row["checked"] == "yes" for row in rows)
    st.progress(done / len(rows), f"{done} of {len(rows)} figures checked")

    def label(key: tuple[str, int]) -> str:
        left = sum(rows[i]["checked"] != "yes" for i in pages[key])
        return f"{Path(key[0]).stem}, page {key[1]} ({f'{left} left' if left else 'done'})"

    key = st.selectbox("Report page", list(pages), format_func=label)
    figures, sheet = st.columns([2, 3])
    with figures:
        st.caption("Tick a figure only if everything on its line matches the page.")
        for i in pages[key]:
            row = rows[i]
            value = f"{row['value']} {row['unit']}" if row["value"] else "no amount given"
            percent = "%" if growth_numbers(row["growth_pct"]) else ""
            growth = f"{row['growth_pct']}{percent}" if row["growth_pct"] else "none given"
            basis = row["growth_basis"] or "basis not stated"
            widget = f"row-{i}"
            st.checkbox(
                f"**{row['company_term']}**: {value}",
                value=row["checked"] == "yes",
                key=widget,
                on_change=mark,
                args=(i, widget),
            )
            change = f"Growth: {growth} ({basis})" if row["growth_pct"] else "Growth: none given"
            st.markdown(f"{change}  \nPeriod: {row['period']}  \nDefinition: {row['basis']}")
    with sheet:
        numbers = {n for i in pages[key] for n in growth_numbers(rows[i]["growth_pct"])}
        numbers |= {rows[i]["value"] for i in pages[key] if rows[i]["value"]}
        # Short numbers would highlight half the page.
        shown = tuple(sorted(n for n in numbers if len(n.lstrip("-")) > 2))
        st.image(page_image(*key, shown), width="stretch")


if __name__ == "__main__":
    main()
