# Brewer Financial Chat

Ask questions about five big brewers and get answers with the source report and page.

It covers AB InBev, Heineken, Carlsberg, Asahi and Molson Coors, using only their full-year 2025 and third-quarter 2026 reports.

**[Open the app](https://brewer-chat.onrender.com)** · **[API docs](https://brewer-chat-api.onrender.com/docs)**

![The app answering which brewer grew revenue fastest](docs/screenshot.png)

The starter questions and brewer buttons are free for everyone. Typing your own question uses paid AI, so it needs an access code: [ask me on LinkedIn](https://www.linkedin.com/in/brunoogsilva/).

## Why it's harder than it looks

One wrong figure makes a tool like this useless, and brewers' reports are full of traps:

- **Different periods.** Asahi's main results cover nine months, while the others report the quarter.
- **Different growth rates.** The same revenue can be up 4.9% organically and 9.1% as reported.
- **Several "operating profits".** Carlsberg has three for 2025. The app gives all three, by name.
- **Four currencies.** The app never converts them or adds them up.

## How it works

```
screen (Streamlit)          access code, visit limit, saved answers
   │  HTTPS, with a private key
   ▼
API (AgentOS, FastAPI)      private key, daily limit, docs at /docs
   │
   ▼
agent (Agno + OpenAI)
   ├── get_metrics     → DuckDB → a checked table      numbers and comparisons
   └── search_reports  → Chroma → 865 report pages     reasons, outlook, commentary
```

- **Numbers come from a table, not from the model's reading.** Each of the 102 figures has its period, definition, growth basis and page. The model isn't allowed to calculate.
- **Search is for the words around the numbers.** It combines meaning (vectors) and keywords (BM25), one page at a time, so every answer can name its page.
- **Spending is limited** by the access code, a visit limit, a daily limit and prepaid credit.

## Test results

Measured on 30 December 2026 with `gpt-6.1-terra`, on 20 questions: figures, comparisons, reasons, outlook, traps and questions it should refuse.

| | Target | Result |
|---|---|---|
| Questions passed | 18 of 20 | 20 of 20 |
| Traps and refusals | 4 of 4 | 4 of 4 |
| Wrong figures | 0 | 0 found |
| Average cost per question | under $0.03 | $0.007 |
| Time to first words | under 8 s | about 2 s, slowest 4.8 s |

A script checks that every figure in an answer came from the reports. The pass marks come from reading each answer against the expected one, and that reading was done by Claude, the AI assistant used to build this. Ten more questions, not used while tuning, passed too. All answers are in [`tests/results`](tests/results). Times were measured on a laptop. On the live app, five questions took 1.4 to 6.1 s to show their first words.

## What I learned

- **A library's "hybrid search" can fail quietly.** Agno's version only keyword-matched the first word of each question and found none of the "why" pages. Ranking the results myself found all four.
- **Some figures exist only as pictures.** Asahi's third-quarter revenue is in an image on one slide, so text search can't see it. It took looking at the page to find it.
- **Cheaper isn't always enough.** I tested `gpt-6-luna` against `gpt-6.1-terra` on the same questions. Luna was faster and cost about a tenth as much, but in both final runs it left out one of Carlsberg's three operating profits. I chose Terra.
- **Check who can call your API.** AgentOS adds about 100 endpoints. This app exposes four, and only `/health` and the docs work without a key.

## Limits and next step

- **Answers only go as deep as the reports.** If a report doesn't break a number down, neither can the agent.
- **It has no long-term memory.** It follows the conversation during a visit, but there are no user accounts and no persistent database, so every visit starts from scratch. Adding one, such as Postgres, would be the next step.

## Run it yourself

You need Python 3.13, [uv](https://docs.astral.sh/uv/) and an OpenAI key.

```bash
uv sync
cp .env.example .env       # then fill in OPENAI_API_KEY, ACCESS_CODE and API_KEY (32+ characters)
```

The reports aren't in this repo because they belong to the brewers. Download them from the pages below, save them under the names in `data/documents.csv`, then build the index (about $0.05):

```bash
uv run python -m src.ingest
uv run python api.py              # the API, with docs at http://127.0.0.1:10000/docs
uv run streamlit run app.py       # the screen, in a second terminal
uv run pytest                     # offline tests
```

## Deployment

The app runs on [Render](https://render.com) as two services built from this repo and described in [`render.yaml`](render.yaml): the API and the screen. The API has a small disk for the search index, which stays out of the repo because it holds the reports' full text. The index is copied to the disk once with `scp`, and until then the API refuses questions.

## The reports

- [AB InBev](https://www.ab-inbev.com/investors/results-center)
- [Heineken](https://www.theheinekencompany.com/investors/results-reports-webcasts-presentations)
- [Carlsberg](https://www.carlsberggroup.com/investor-relations/investor-home/reports-downloads/)
- [Asahi](https://www.asahigroup-holdings.com/en/ir/library/financial_summary/)
- [Molson Coors](https://ir.molsoncoors.com/financials/quarterly-results/default.aspx)

## About

A personal project by [Bruno Silva](https://www.linkedin.com/in/brunoogsilva/), built with Claude Code. It uses public documents only, isn't affiliated with the brewers, and isn't investment advice. Logos and trademarks belong to their owners and are used only to identify each company.

Code licensed under [AGPL-3.0](LICENSE), logos excluded.
