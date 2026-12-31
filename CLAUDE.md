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
- `reference/` holds course examples to learn from. Don't edit them, and don't copy their choices where the PRD differs (they use AgentOS, `PDFReader`, semantic chunking and user memory, none of which belong here).

## Current state

As of 2026-12-30, M1 is in progress on branch `m1-setup`. Update this section as milestones land.

- Done: project layout, `src/config.py`, `scripts/rename_files.py`, and `app.py` as a temporary hosting check (the real screen replaces it in M5).
- The reports in `files/` have their new names.
- Waiting on Bruno: the Streamlit Community Cloud deployment.

`data/documents.csv` maps each report's `original_file` to its new `file` name; `tests/test_questions.csv` uses the new names. Both CSVs start with a UTF-8 BOM, so read them with `utf-8-sig`.

## Commands

Python 3.13, managed with uv.

```bash
uv sync                                   # install dependencies, including dev
uv run ruff check                         # lint
uv run pytest                             # all tests
uv run pytest tests/test_x.py::test_name  # a single test
```

```bash
uv run streamlit run app.py                # the app
uv run python scripts/rename_files.py     # rename dry run; add --apply to rename
```

Planned entry points, once built: `src/ingest.py` (builds the index, run by hand), `tests/run_questions.py` (runs the 20 evaluation questions and calls the paid OpenAI API).

## Architecture

```
question → agent (Agno + OpenAIResponses)
             ├── get_metrics    → DuckDB → data/metrics.csv   every number and comparison
             └── search_reports → Chroma → report pages       reasons, outlook, commentary
         → answer + table if comparing + sources (title and page)
```

**The main rule:** numbers come from `get_metrics` whenever the table has them. A figure found only through search may be used, but must carry its page, period and basis.

Decisions that span several files:

- **Checked figures only.** Claude drafts `metrics.csv` rows with `checked = no`. Only Bruno changes them to `yes`, after comparing with the page. `get_metrics` returns only `yes` rows.
- **Search priorities** come from `documents.csv`. Priorities 1 and 2 are searched first; 3 (the Heineken and Carlsberg annual reports, about 69% of all words) is added only if fewer than 3 useful passages come back; 0 (the Carlsberg workbook) never goes into search. Multi-brewer questions search each brewer separately.
- **One chunk per PDF page**, extracted with PyMuPDF because Agno's default pypdf reader breaks hyphenated words. `page` is the 1-based PDF page, not the printed number. Strip the browser clutter from the Molson Coors releases before applying the 25-word minimum. Ingesting twice must not create duplicates.
- **Ingest never runs at app start.** Streamlit reruns `app.py` on every message, so cache the agent and database connections with `st.cache_resource`.
- **Settings:** `config.py` reads Streamlit secrets first, then `.env`.
- **Cost control:** starter questions and brewer buttons read `data/saved_answers.json` and make no API calls. Typed questions need the access code (server-side, `hmac.compare_digest`), and limits are checked before calling OpenAI. Don't copy the mockup's answers (unverified) or its client-side code check.

## Data traps

- Asahi reports nine months, not a quarter: its Q3 figures have period `9m_2026`. Never rank them against quarters without saying so.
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

The code repo is public, so never commit the PDFs or the Chroma index, which contains the reports' full text. See PRD section 12.
