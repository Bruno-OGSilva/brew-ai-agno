"""Find the report pages that explain the numbers: reasons, outlook and commentary."""

import logging
import math
import re
import threading
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from itertools import chain, zip_longest

from openai import OpenAI

from src.config import BREWERS, CHROMA_DIR, load_settings
from src.ingest import open_collection

log = logging.getLogger("brew_ai")

MAX_PASSAGES = 8
# Add the annual reports only when fewer than this many useful pages turn up without them.
MIN_USEFUL = 3
USEFUL_SIMILARITY = 0.35
# Lift the main results documents slightly over presentations and transcripts.
PRIORITY_1_BOOST = 1.15
RRF_K = 60  # the usual constant for merging rankings

# Asahi's Q3 reports cover nine months, so either name leads to the same documents.
PERIODS = {"q3_2026": "q3_2026", "9m_2026": "q3_2026", "fy_2025": "fy_2025"}
PERIOD_WORDS = re.compile(
    r"\b(in |for )?(the )?(q3 |fy ?|9m |full[- ]year |third quarter (of )?)?(2025|2026)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Passage:
    text: str
    brewer: str
    title: str
    report_period: str
    file: str
    page: int
    similarity: float


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _keyword_scores(query: str, texts: list[str]) -> list[float]:
    """BM25: rare query words count for more, and long pages get no advantage."""
    counts = [Counter(_tokens(text)) for text in texts]
    lengths = [count.total() for count in counts]
    average = sum(lengths) / len(lengths)
    scores = [0.0] * len(texts)
    for word in set(_tokens(query)):
        found_in = sum(word in count for count in counts)
        weight = math.log(1 + (len(texts) - found_in + 0.5) / (found_in + 0.5))
        for i, count in enumerate(counts):
            if count[word]:
                length_factor = 1.2 * (0.25 + 0.75 * lengths[i] / average)
                scores[i] += weight * count[word] * 2.2 / (count[word] + length_factor)
    return scores


def _ranks(scores: list[float]) -> list[int]:
    ranks = [0] * len(scores)
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    for rank, i in enumerate(order, start=1):
        ranks[i] = rank
    return ranks


def _brewer_ids(brewer: str | list[str] | None) -> list[str]:
    if not brewer:
        return list(BREWERS)
    by_name = {name.lower(): id_ for id_, name in BREWERS.items()} | {id_: id_ for id_ in BREWERS}
    names = [brewer] if isinstance(brewer, str) else brewer
    unknown = [name for name in names if name.strip().lower() not in by_name]
    if unknown:
        raise ValueError(f"No reports for {', '.join(unknown)}. Covered: {', '.join(BREWERS)}")
    return list(dict.fromkeys(by_name[name.strip().lower()] for name in names))


class ReportSearch:
    """Meaning and keyword search over the index, one brewer at a time.

    Agno's own hybrid search isn't used: its keyword half only looks at pages containing
    the first word of the question, such as "Why".
    """

    def __init__(self, collection, embed: Callable[[str], list[float]]):
        self.collection = collection
        self.embed = embed

    def search_reports(
        self,
        query: str,
        brewer: str | list[str] | None = None,
        report_period: str | None = None,
    ) -> list[Passage]:
        """Return up to 8 pages, best first. Several brewers take turns, so none is crowded out."""
        brewer_ids = _brewer_ids(brewer)
        if report_period and report_period not in PERIODS:
            raise ValueError(f"No reports for {report_period}. Covered: {', '.join(PERIODS)}")
        period = PERIODS[report_period] if report_period else None

        # Words the filters already cover match every page, which drowns out the real topic.
        topic = query
        for name in (BREWERS[id_] for id_ in brewer_ids):
            topic = re.sub(rf"\b{re.escape(name)}(['’]s?)?", " ", topic, flags=re.IGNORECASE)
        if period:
            topic = PERIOD_WORDS.sub(" ", topic)
        topic = " ".join(topic.split())
        if not re.search(r"\w", topic):
            topic = query

        vector = self.embed(topic)
        per_brewer = [self._search_brewer(topic, vector, id_, period) for id_ in brewer_ids]
        in_turn = chain.from_iterable(zip_longest(*per_brewer))
        return [passage for passage in in_turn if passage][:MAX_PASSAGES]

    def _search_brewer(self, topic, vector, brewer_id, period) -> list[Passage]:
        found = self._rank(topic, vector, brewer_id, period, [1, 2])
        if sum(p.similarity >= USEFUL_SIMILARITY for p in found) < MIN_USEFUL:
            found = self._rank(topic, vector, brewer_id, period, [1, 2, 3])
        return found

    def _rank(self, topic, vector, brewer_id, period, priorities) -> list[Passage]:
        conditions = [{"brewer_id": brewer_id}, {"priority": {"$in": priorities}}]
        if period:
            conditions.append({"report_period": period})
        result = self.collection.query(
            query_embeddings=[vector],
            n_results=self.collection.count(),  # every page that passes the filter
            where={"$and": conditions},
            include=["documents", "metadatas", "distances"],
        )
        texts, metas = result["documents"][0], result["metadatas"][0]
        if not texts:
            return []
        similarity = [1 - distance for distance in result["distances"][0]]
        by_meaning, by_keyword = _ranks(similarity), _ranks(_keyword_scores(topic, texts))
        scores = [
            (1 / (RRF_K + by_meaning[i]) + 1 / (RRF_K + by_keyword[i]))
            * (PRIORITY_1_BOOST if metas[i]["priority"] == 1 else 1)
            for i in range(len(texts))
        ]
        best = sorted(range(len(texts)), key=lambda i: -scores[i])[:MAX_PASSAGES]
        return [
            Passage(
                text=texts[i],
                similarity=similarity[i],
                **{k: metas[i][k] for k in ("brewer", "title", "report_period", "file", "page")},
            )
            for i in best
        ]


class SearchWhenReady:
    """Opens the index at the first question, so the API can start before the index is copied."""

    def __init__(self):
        self._search = None
        self._lock = threading.Lock()

    def ready(self) -> bool:
        # Look for the file first: opening a missing index would create an empty one.
        if self._search is None and not (CHROMA_DIR / "chroma.sqlite3").exists():
            return False
        try:
            self._open()
        except Exception as error:  # noqa: BLE001 - half copied or damaged: not ready either way
            log.error("The search index can't be opened: %r", error)
            return False
        return True

    def _open(self) -> ReportSearch:
        with self._lock:
            if self._search is None:
                self._search = open_search()
            return self._search

    def search_reports(self, *args, **kwargs):
        return self._open().search_reports(*args, **kwargs)


def open_search() -> ReportSearch:
    settings = load_settings()
    collection = open_collection(embed_model=settings.embed_model)
    if not collection.count():
        raise RuntimeError("The search index is empty. Run: uv run python -m src.ingest")
    client = OpenAI(api_key=settings.openai_api_key)

    def embed(text: str) -> list[float]:
        response = client.embeddings.create(input=text, model=settings.embed_model)
        return response.data[0].embedding

    return ReportSearch(collection, embed)
