"""Checked figures from the reports: every number and comparison comes from here."""

import csv
import re
from pathlib import Path

import duckdb

from src.config import BREWERS, DOCUMENTS_CSV, METRICS_CSV

PERIODS = ("q3_2026", "9m_2026", "fy_2025")
RESULT_COLUMNS = (
    "brewer, period, measure, company_term, value, unit, basis, growth_pct, growth_basis, "
    "title, file, page"
)


def read_metrics(path: Path = METRICS_CSV) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def printed_forms(number: str) -> list[str]:
    """The ways a report may print a stored number: 16512 as 16 512, -1.6 as (1.6)."""
    digits = number.lstrip("-")
    whole, _, decimals = digits.partition(".")
    tail = f".{decimals}" if decimals else ""
    forms = [digits, f"{int(whole):,}{tail}"]
    if not decimals:
        forms.append(f"{int(whole):,}".replace(",", " "))
    elif len(decimals) == 3:  # million hl, printed by AB InBev in thousands
        forms.append(f"{int(whole)} {decimals}")
    return list(dict.fromkeys(forms))


def growth_numbers(growth: str) -> list[str]:
    return re.findall(r"-?\d+(?:\.\d+)?", growth)


class Metrics:
    def __init__(self, metrics_csv: Path = METRICS_CSV, documents_csv: Path = DOCUMENTS_CSV):
        self.db = duckdb.connect()
        # Everything stays text, so a figure reaches the answer exactly as Bruno checked it.
        for table, path in (("figures", metrics_csv), ("documents", documents_csv)):
            self.db.execute(
                f"CREATE TABLE {table} AS "
                "SELECT * FROM read_csv(?, header = true, all_varchar = true)",
                [str(path)],
            )
        self.db.execute("CREATE TABLE names (brewer_id VARCHAR, brewer VARCHAR)")
        self.db.executemany("INSERT INTO names VALUES (?, ?)", list(BREWERS.items()))
        self.db.execute(
            f"""
            CREATE VIEW checked AS
            SELECT f.brewer_id, {
                RESULT_COLUMNS.replace("brewer,", "n.brewer,", 1)
                .replace("file,", "f.file,")
                .replace("title,", "d.title,")
            }
            FROM figures f
            JOIN names n USING (brewer_id)
            LEFT JOIN documents d ON d.file = f.file
            WHERE lower(trim(f.checked)) = 'yes'
            """
        )

    def _query(self, sql: str, params: list) -> list[dict]:
        cursor = self.db.cursor().execute(sql, params)
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

    def get_metrics(
        self, brewers: str | list[str] | None, measure: str, period: str
    ) -> dict[str, list | str]:
        """Return the checked figures, plus notes on anything that limits a comparison."""
        by_name = {name.lower(): id_ for id_, name in BREWERS.items()}
        wanted = [brewers] if isinstance(brewers, str) else (brewers or list(BREWERS))
        ids = [by_name.get(b.strip().lower(), b.strip().lower()) for b in wanted]
        unknown = [b for b, id_ in zip(wanted, ids, strict=True) if id_ not in BREWERS]
        ids = [id_ for id_ in ids if id_ in BREWERS]
        measure = re.sub(r"[\s-]+", "_", measure.strip().lower())
        period = period.strip().lower()
        # Asahi gives only revenue and core operating profit for the quarter on its own. For
        # anything else, offer its nine months, clearly labelled.
        periods = ["q3_2026", "9m_2026"] if period == "q3_2026" else [period]

        rows = self._query(
            f"SELECT {RESULT_COLUMNS} FROM checked WHERE list_contains(?, brewer_id) "
            "AND measure = ? AND list_contains(?, period) "
            "AND (period = ? OR brewer_id = 'asahi') ORDER BY brewer, company_term, growth_basis",
            [ids, measure, periods, period],
        )

        in_quarter = any(r["brewer"] == "Asahi" and r["period"] == "q3_2026" for r in rows)
        if in_quarter:
            rows = [r for r in rows if r["period"] != "9m_2026"]

        notes = []
        if unknown:
            covered = ", ".join(BREWERS.values())
            notes.append(f"Not covered: {', '.join(unknown)}. The brewers covered are {covered}.")
        missing = [BREWERS[id_] for id_ in ids if BREWERS[id_] not in {r["brewer"] for r in rows}]
        if missing:
            available = self._query(
                "SELECT DISTINCT brewer, period, measure FROM checked "
                "WHERE list_contains(?, brewer_id) ORDER BY ALL",
                [ids],
            )
            listed = "; ".join(
                f"{r['brewer']} {r['period']} {r['measure']}"
                for r in available
                if r["brewer"] in missing
            )
            notes.append(
                f"No {measure} for {period} from {', '.join(missing)}. "
                f"Available: {listed or 'nothing yet'}."
            )
        if period == "q3_2026" and any(r["period"] == "9m_2026" for r in rows):
            notes.append(
                "These Asahi figures cover nine months (January to September 2026), not the third "
                "quarter. Say so, and don't rank them against a quarter."
            )
        currencies = {r["unit"].split()[0] for r in rows if r["unit"]} & {
            "USD",
            "EUR",
            "DKK",
            "JPY",
        }
        if len(currencies) > 1:
            notes.append("These are in different currencies. Don't convert, add or rank amounts.")
        return {"rows": rows, "notes": notes}
