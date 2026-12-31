# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Brewer Financial Chat: a public, English-only Streamlit portfolio app that answers questions about five brewers (AB InBev, Heineken, Carlsberg, Asahi, Molson Coors) using only their FY 2025 and Q3 2026 reports. **One wrong figure fails the build**, however many test questions pass.

`PRD.md` is the source of truth for scope, data model, agent instructions, UI copy and milestones. Read the relevant section before starting work; this file only summarises it.

## Working agreement (from the PRD)

- Work through milestones M1–M6 (PRD section 11) in order. At the end of each, show results against its "Done when" list and wait for Bruno's go-ahead.
- Ask before adding a dependency, changing the data model or going beyond the PRD's scope (section 3).
- Check the installed version's signatures or current docs before using an Agno, Chroma or Streamlit API.
- Never print, log or commit the contents of `.env` or `.streamlit/secrets.toml`.
- `reference/` holds course examples to learn from. Don't edit them, and don't copy their choices where the PRD differs (they use `PDFReader`, semantic chunking, user memory and an API without a key, none of which belong here).

## Current state

As of 2026-12-31, M1 to M4 are done, with `gpt-6.1-terra` at low effort as the chosen model. M5 (the screen) is built and Bruno has approved the nine saved answers. At his request, the agent now runs behind its own API (branch `m5-api`). M6 is done: the app is live at https://brewer-chat.onrender.com and the API at https://brewer-chat-api.onrender.com (docs at `/docs`). Pushing to `main` may redeploy both. Update this section as milestones land.

`data/documents.csv` maps each report's `original_file` to its new `file` name; `tests/test_questions.csv` uses the new names. Both CSVs start with a UTF-8 BOM, so read them with `utf-8-sig`.

## Commands

Python 3.13, managed with uv.

```bash
uv sync                                   # install dependencies, including dev
uv run ruff check                         # lint
uv run pytest                             # offline tests
uv run pytest -m live                     # search checks: needs the index, calls OpenAI (under a cent)
uv run pytest tests/test_x.py::test_name  # a single test
```

```bash
uv run python api.py                      # the API, first; docs at http://127.0.0.1:10000/docs
uv run streamlit run app.py               # the screen, in a second terminal; needs the API for typed questions
uv run python -m src.ingest               # build or update the index; only pays for changed pages
uv run streamlit run scripts/review_metrics.py  # Bruno's page for checking metrics.csv against the reports
uv run python scripts/rename_files.py     # rename dry run; add --apply to rename
```

```bash
uv run python -m tests.run_questions                                  # 20 test questions, about $0.13 on Terra
uv run python -m tests.run_questions --questions extra_questions.csv  # 10 questions the agent wasn't tuned on
uv run python -m tests.run_questions --ids 7,9                        # only these; nothing is saved
```

```bash
uv run python -m scripts.save_answers              # rewrite the nine free answers, about $0.10; Bruno approves them
uv run python -m scripts.save_answers --only asahi  # just this one
```

After changing the agent's instructions, tools or data, rerun both question sets and read the answers. The runner flags figures that no tool returned, pages that weren't looked up and unknown source titles, but it can't judge meaning. Results are saved in `tests/results/`. Luna is about 10 times cheaper but dropped one of Carlsberg's three operating profits in repeated runs.

## Architecture

```
screen (app.py, Streamlit) → API (api.py, AgentOS) → agent

question → agent (Agno + OpenAIResponses)
             ├── get_metrics    → DuckDB → data/metrics.csv   every number and comparison
             └── search_reports → Chroma → report pages       reasons, outlook, commentary
         → answer + table if comparing + sources (title and page)
```

**The main rule:** numbers come from `get_metrics` whenever the table has them. A figure found only through search may be used, but must carry its page, period and basis.

Decisions that span several files:

- **Checked figures only.** Claude drafts `metrics.csv` rows with `checked = no`, and they become `yes` only after a check against the page. For the first 100 rows, Bruno checked 10 and had Claude compare the other 90 with their source lines, so don't claim they were all checked by hand. Ask Bruno before marking new rows `yes`. `get_metrics` returns only `yes` rows.
- **`metrics.csv` conventions.** Everything is stored and returned as text. Growth can be a range (`4 to 6`) or words (`double-digit`). A blank `growth_basis` means the report doesn't state one. A figure with both organic and reported growth has two rows. Regions use the measure `volume_by_region`, so they never mix with group totals. AB InBev volumes are in million hl, though it prints thousands. Never fill in a growth rate the report doesn't print.
- **Asking for `q3_2026` returns Asahi's `9m_2026` rows when it has no Q3 row for that measure**, with a note not to rank them against a quarter.
- **Search priorities** come from `documents.csv`. Priorities 1 and 2 are searched first; 3 (the Heineken and Carlsberg annual reports, about 69% of all words) is added only if fewer than 3 useful passages come back; 0 (the Carlsberg workbook) never goes into search. Multi-brewer questions search each brewer separately.
- **Hybrid search is our own, not Agno's.** Agno's `SearchType.hybrid` (3.3.6) only keyword-matches pages containing the query's first word, and found none of the "why" pages. `src/search.py` queries Chroma directly, merges vector and BM25 rankings, and lifts priority 1 documents.
- **Always pass `report_period` when the question implies one.** Search strips the brewer and period words that its filters cover. Without the period filter, only 2 of the 4 "why" questions found their page in the top 6.
- **One chunk per PDF page**, extracted with PyMuPDF because Agno's default pypdf reader breaks hyphenated words. `page` is the 1-based PDF page, not the printed number. Strip the browser clutter from the Molson Coors releases before applying the 25-word minimum. Ingesting twice must not create duplicates.
- **Ingest never runs at app start.** The API loads the agent, index and metrics once.
- **Settings:** environment variables win over `.env`. `src/client.py` is the only code that calls the API.
- **The gate in `api.py` protects the money.** It hides all but four of AgentOS's roughly 100 endpoints, checks `API_KEY` itself (AgentOS accepts the key in other forms, which would skip the daily limit), then checks size and the daily limit. Add an endpoint to `ENDPOINTS` to expose it.
- **Use `127.0.0.1`, not `localhost`,** in `API_URL`: on Windows, `localhost` adds about 2 seconds per call.
- **Agno reports API failures as `RunError` events, not exceptions**, and their text holds the raw API error. `app.py` turns them into the PRD's plain messages.
- **`app.py` calls `st.rerun()` after each answer.** Without it, a grey copy of the last answer shows while the next one loads. `tests/test_app.py` uses a fake agent and can't see this, so check screen changes in a real browser, at phone width too.
- **Fonts are in `static/fonts/`** because Streamlit only serves files from `static/`.
- **Cost control:** starter questions and brewer buttons read `data/saved_answers.json` and make no API calls. Typed questions need the access code (checked on the screen's server with `hmac.compare_digest`). The screen checks the visit limit and the API checks the daily one, before calling OpenAI. Don't copy the mockup's answers (unverified) or its client-side code check.

## Data traps

- Asahi's main results cover nine months, so its figures have period `9m_2026`. Never rank them against quarters without saying so. Only revenue and core operating profit are given for Q3 alone (Q3 2026 presentation, PDF page 15, an image that search can't read).
- Carlsberg has three 2025 operating profits: DKK 13,356M before special items, 13,996M (MPM) and 13,686M (CPM). Always name the measure.
- Carlsberg's 2026 outlook is 4% to 6% (Q3 statement). The annual report's 2% to 6% is out of date.
- Heineken's lead revenue figure is net revenue (beia), not revenue.
- AB InBev writes thousands with a space (16 512).
- Four currencies (USD, EUR, DKK, JPY): never convert or add across brewers.
- Total volume isn't beer volume, and Molson Coors' financial volume isn't its brand volume.
- Always label growth as organic, constant currency or reported.

## Design

The UI follows `design/brewer-financial-chat-mockup.zip`: HTML pages, screenshots, `assets/` (already extracted to the repo's `assets/`) and `Colour palette.docx`, which includes the Streamlit theme. Match its colours and layout, not every pixel, and don't build custom components. Exact error messages are in PRD section 9.

## Publishing

The code repo is public, so never commit the PDFs or the Chroma index, which contains the reports' full text. See PRD section 12. Render builds both services from the public repo. The index is on the API's disk (`CHROMA_DIR=/var/data/chroma`), copied by `scp`; until it's there, the API answers questions with 503. Restart the API after replacing it. Never `git add -f tmp/`.
