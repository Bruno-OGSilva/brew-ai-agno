# Brewer Financial Chat

Ask questions about five big brewers and get answers with the source report and page.

It covers AB InBev, Heineken, Carlsberg, Asahi and Molson Coors, using only their full-year 2025 and third-quarter 2026 reports.

**[Open the app](https://brewer-chat.onrender.com)** · **[API docs](https://brewer-chat-api.onrender.com/docs)**

![The app answering which brewer grew revenue fastest](docs/screenshot.png)

The four starter questions and five brewer buttons are free for everyone. They show answers that the agent wrote earlier and I approved, so they appear without calling the AI. Typing your own question uses paid AI, so it needs an access code: [ask me on LinkedIn](https://www.linkedin.com/in/brunoogsilva/).

## Why it's harder than it looks

One wrong figure makes a tool like this useless, and brewers' reports are full of traps. A language model that simply reads the PDFs can easily pick a real number that answers a different question.

- **Different periods.** Asahi's main results cover nine months, while the others report the quarter. Putting them side by side without saying so would be misleading. Asahi gives only revenue and core operating profit for the third quarter alone.
- **Different growth rates.** AB InBev's third-quarter revenue was up 4.9% organically and 9.1% as reported. Organic growth leaves out effects such as currency movements and acquisitions. Both numbers are correct, but one brewer's organic growth can't be ranked against another's reported growth.
- **Several "operating profits".** Carlsberg has three for 2025: DKK 13,356M before special items, DKK 13,996M (which it calls MPM) and DKK 13,686M (CPM, the base for its 2026 outlook). The app gives all three, by name.
- **Different volumes.** Total volume can include soft drinks. In the third quarter, Carlsberg's total volume rose 0.3% while its beer volume fell 3.5%.
- **Outlooks that change.** Carlsberg's annual report expected 2% to 6% profit growth for 2026. Its third-quarter statement narrowed that to 4% to 6%, so the older range is out of date.
- **Four currencies.** The brewers report in US dollars, euros, Danish kroner and Japanese yen. The app never converts them or adds them up.

## How it works

![Flow from the report PDFs to the answer. The reports are split into one chunk per page, embedded and stored in Chroma, and key figures go into a checked table. A question passes the API checks and reaches the agent, which uses both to write an answer with sources.](docs/flow.png)

The agent is a language model with two tools. For each question, it decides which to use, reads what comes back and writes a short answer that ends with its sources.

### Numbers come from a table

Text taken from a PDF often loses the layout of its tables, which makes it easy to read a figure from the wrong row or column. So the main figures are in [`data/metrics.csv`](data/metrics.csv), and the agent looks there first. Each of the 102 rows has its period, unit, definition, growth basis, source file and page.

- **The model is told never to calculate.** If a report doesn't print a growth rate, the table leaves it blank and the agent doesn't work one out.
- **Only rows marked as checked are used.** Claude drafted the table from the reports. Of the first 100 rows, I checked 10 myself, and Claude compared the other 90 with the lines they came from.
- **Warnings travel with the figures.** If a result mixes currencies, or includes Asahi's nine months in a question about the quarter, the tool adds a note telling the agent what not to compare.

### Search is for the words around the numbers

Reasons, outlook and commentary come from a search across 865 report pages.

- **One page at a time.** Each PDF page is stored separately, so every answer can name the page it used.
- **Two kinds of search.** Vector search finds pages with a similar meaning, even when the wording differs. Keyword search (BM25) finds pages with the same words and gives rare words more weight. The two rankings are merged into one.
- **Filters come first.** The search looks only at the brewer and period in question. For several brewers, it searches each one separately, so none is crowded out.
- **Results documents before annual reports.** The Heineken and Carlsberg annual reports hold about 69% of all the words. They are searched only when the shorter documents don't return enough useful pages.

### The screen and the API are separate

The screen handles the chat, the access code and the saved answers. The API runs the agent and is the only service that holds the OpenAI key. The screen calls it with a private key.

### Spending is limited

- Typed questions need the access code, with five tries per visit.
- Each visit has 15 typed questions of up to 500 characters.
- All visitors together have 100 typed questions a day, which the API checks before calling OpenAI.
- The OpenAI account uses prepaid credit without automatic top-ups, so spending stops when the credit runs out.

### Main tools

| Part | Tool |
|---|---|
| Agent | [Agno](https://docs.agno.com) with OpenAI's `gpt-6.1-terra` |
| Figures | DuckDB, loaded from a CSV file |
| Search | Chroma, OpenAI's `text-embedding-3-small` and my own ranking code |
| PDF text | PyMuPDF |
| API | AgentOS, built on FastAPI |
| Screen | Streamlit |
| Hosting | Render |

## Test results

Measured on 30 December 2026 with `gpt-6.1-terra`, on 20 questions: figures, comparisons, reasons, outlook, traps and questions it should refuse.

| | Target | Result |
|---|---|---|
| Questions passed | 18 of 20 | 20 of 20 |
| Traps and refusals | 4 of 4 | 4 of 4 |
| Wrong figures | 0 | 0 found |
| Average cost per question | under $0.03 | $0.007 |
| Time to first words | under 8 s | about 2 s, slowest 4.8 s |

**What the questions cover.** Each one has an expected answer, its source pages and a description of what counts as a failure. For example, the question about Carlsberg's 2025 operating profit fails if the answer gives one number without naming the measure. Refusals include a brewer that isn't covered (Diageo) and a request for investment advice.

**How the answers are checked.** A script flags any figure that didn't come from the agent's tools and any cited page that it didn't look up. It can't judge meaning, so the pass marks come from reading each answer against the expected one. That reading was done by Claude, the AI assistant used to build this.

**Questions it wasn't tuned on.** Ten more questions, not used while tuning, passed too. They include a request to convert euros to dollars and an attempt to make the agent ignore its instructions.

**Speed.** The times in the table were measured on a laptop. On the live app, five questions took 1.4 to 6.1 s to show their first words.

All questions and answers are in [`tests`](tests) and [`tests/results`](tests/results). These are small test sets, so they show that the approach works, not that every possible answer will be right.

## What I learned

### A library's "hybrid search" can fail without an error

Hybrid search should combine the strengths of vector and keyword search. Agno has this built in, so I tried it first. I tested it on four questions where I already knew the right page, such as "Why did Carlsberg's volume in China fall?". It found none of the four pages.

The cause was in the library's code. In the version I used (3.3.6), the keyword half considers only pages that contain the first word of the question. Here that word is "Why", which says nothing about Carlsberg, volume or China. There was no error message, and the search still returned pages. They just weren't the right ones.

I wrote my own search in [`src/search.py`](src/search.py). It filters by brewer and period, uses all the other words in the question, and gives the main results documents a small lift. The period filter mattered a lot: without it, only two of the four pages appeared in the top six results. With everything in place, it found all four.

The lesson is to test search on its own, with questions whose answers you know, before blaming the model for a poor answer.

### Some figures exist only as pictures

Asahi's revenue for the third quarter alone is in an image on one slide of its presentation. Text search can't see it, so at first it looked as if Asahi gave only nine-month figures. It took looking at the page itself to find the number, which is now in the table with its source page.

### Cheaper isn't always enough

I tested `gpt-6-luna` against `gpt-6.1-terra` on the same 30 questions. Luna was faster and cost about a tenth as much, but in both final runs it left out one of Carlsberg's three operating profits. A reader wouldn't know that anything was missing. I chose Terra, which still costs less than a cent per question on average.

### Small choices in reading PDFs matter

Agno's default PDF reader split some words, turning "no-alcohol" into "no -alcohol", which hurts keyword search. PyMuPDF kept them whole. The Molson Coors releases were saved from a web browser, so I also had to remove the menus and links that repeated across their pages.

### Check who can call your API

AgentOS adds about 100 endpoints, and most of them aren't needed here. This app exposes four and blocks the rest. Only `/health` and the docs work without a key. The API also refuses to start if its key is missing or too short, because anyone could then spend the OpenAI credit.

## Limits and next step

This is a proof of concept, and it has clear limits:

- **Answers only go as deep as the reports.** If a report doesn't break a number down, neither can the agent.
- **It covers two periods.** It knows full-year 2025 and the third quarter of 2026. Adding a new quarter means adding the reports, drafting and checking the new figures, and rebuilding the index.
- **It can't read images.** A figure that appears only in a picture has to be added to the table by hand.
- **It can still be wrong.** The tests lower the risk but don't remove it, so every answer names its source for you to check.
- **It has no long-term memory.** It uses the last three exchanges to understand follow-up questions, but there are no user accounts and no persistent database. Every visit starts from scratch, and the daily question count resets if the API restarts.

The next step would be a persistent database, such as Postgres. It would keep conversations between visits and, together with user accounts, let people return to their earlier questions.

## Run it yourself

You need Python 3.13, [uv](https://docs.astral.sh/uv/) and an OpenAI key.

```bash
uv sync
cp .env.example .env       # then fill in OPENAI_API_KEY, ACCESS_CODE and API_KEY (32+ characters)
```

The reports aren't in this repo because they belong to the brewers. Download them from the pages below, save them under the names in `data/documents.csv`, then build the index (about $0.05). Running it again only pays for pages that changed.

```bash
uv run python -m src.ingest
```

Start the API first, then the screen. The starter questions work without the API, but typed questions need it.

```bash
uv run python api.py              # the API, with docs at http://127.0.0.1:10000/docs
uv run streamlit run app.py       # the screen, in a second terminal
```

To run the tests:

```bash
uv run pytest                          # offline tests, free
uv run python -m tests.run_questions   # the 20 test questions, about $0.13
```

### Where things are

| Path | What it holds |
|---|---|
| `app.py` | The screen |
| `api.py` | The API and the checks that protect it |
| `src/agent.py` | The agent's instructions and tools |
| `src/metrics.py`, `src/search.py` | The figures lookup and the report search |
| `src/ingest.py` | Builds the search index from the PDFs |
| `data/` | The list of reports, the figures and the saved answers |
| `tests/` | Offline tests, test questions and their results |
| `docs/how-it-works.html` | Each step explained: its goal, how it works and the technical details. Download it and open it in a browser |
| `PRD.md` | The plan: scope, data rules and decisions |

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
