"""Candidate generation: concurrent, deterministic, and only the OpenAlex calls it needs."""

import threading
import time
from pathlib import Path
from typing import Any

from papercrush.embeddings import DisabledEmbedder
from papercrush.ingestion.openalex import OpenAlexPage, OpenAlexUnavailable
from papercrush.recommend.retrieval_eval import (
    PoolItem,
    read_labels,
    report,
    write_label_sheet,
)
from papercrush.recommend.service import RecommendationService
from papercrush.schemas import DeckRequest
from tests.factories import work

DELAY_S = 0.15


class SlowOpenAlex:
    """Every call takes DELAY_S; records the calls and the peak concurrency."""

    def __init__(self, fail_neighbors: bool = False) -> None:
        self.calls: list[str] = []
        self.active = 0
        self.peak = 0
        self.lock = threading.Lock()
        self.fail_neighbors = fail_neighbors

    def _call(self, name: str) -> None:
        with self.lock:
            self.calls.append(name)
            self.active += 1
            self.peak = max(self.peak, self.active)
        time.sleep(DELAY_S)
        with self.lock:
            self.active -= 1

    def get_topic(self, tid: str) -> dict[str, Any]:
        self._call(f"topic:{tid}")
        return {"id": f"https://openalex.org/{tid}", "display_name": f"Topic {tid}"}

    def works_in_topic(
        self, tid: str, *, from_year: int | None = None, per_page: int = 25
    ) -> OpenAlexPage:
        self._call(f"works:{tid}:{'recent' if from_year else 'all'}")
        base = int(tid[1:]) * 10 + (5 if from_year else 0)
        return OpenAlexPage(results=[work(base), work(base + 1)], total=2)

    def semantic_search_works(self, text: str, *, per_page: int = 50) -> OpenAlexPage:
        self._call("semantic")
        return OpenAlexPage(results=[work(1), work(2)], total=2)

    def search_works(
        self, text: str, *, require_abstract: bool = False, per_page: int = 25
    ) -> OpenAlexPage:
        self._call("keyword")
        return OpenAlexPage(results=[work(2), work(3)], total=2)

    def related_work_ids(self, ids: list[str]) -> dict[str, list[str]]:
        self._call("related")
        if self.fail_neighbors:
            raise OpenAlexUnavailable("down")
        return {ids[-1]: ["W1900"]}

    def get_works(self, ids: list[str], *, full: bool = False) -> list[dict[str, Any]]:
        self._call("get_works")
        return [work(900)]


def service(api: SlowOpenAlex) -> RecommendationService:
    return RecommendationService(api, DisabledEmbedder(), "test", "test")  # type: ignore[arg-type]


def test_browsing_calls_run_concurrently_in_a_fixed_order() -> None:
    api = SlowOpenAlex()
    req = DeckRequest(topic_ids=["T1", "T2", "T3"], matched_ids=["W1001"])
    t0 = time.monotonic()
    got = service(api).retrieve(req)
    elapsed = time.monotonic() - t0
    # 9 topic calls + 2 chained neighbour calls: sequential would take ~11 * DELAY_S.
    assert len(api.calls) == 11
    assert api.peak > 1
    assert elapsed < 5 * DELAY_S
    keys = [p.paper.openalex_id for p in got.pooled]
    per_topic = [f"W10{t}{k}" for t in (1, 2, 3) for k in (0, 1, 5, 6)]
    assert keys == [*per_topic, "W1900"]  # topic order, all-time then recent, then neighbours
    assert [t.id for t in got.topics] == ["T1", "T2", "T3"]
    assert {"topic:T1", "interest:T1", "interest_recent:T1", "neighbor"} <= set(got.call_ms)
    assert got.pooled[-1].neighbor_of == "W1001"
    assert service(SlowOpenAlex()).retrieve(req).pooled == got.pooled  # deterministic


def test_typed_text_skips_topic_lookups() -> None:
    api = SlowOpenAlex()
    got = service(api).retrieve(DeckRequest(looking_for="sparse attention", topic_ids=["T1"]))
    assert sorted(api.calls) == ["keyword", "semantic"]  # both on the user's own words
    assert got.topics == []
    assert [(p.paper.openalex_id, *p.sources) for p in got.pooled] == [
        ("W1001", "intent"),
        ("W1002", "intent"),
        ("W1002", "keyword"),
        ("W1003", "keyword"),
    ]


def test_neighbour_outage_never_fails_retrieval() -> None:
    api = SlowOpenAlex(fail_neighbors=True)
    got = service(api).retrieve(DeckRequest(looking_for="graphs", matched_ids=["W1001"]))
    assert [p.paper.openalex_id for p in got.pooled] == ["W1001", "W1002", "W1002", "W1003"]


def item(wid: str, sources: set[str], sim: float | None = 0.5, abstract: bool = True) -> PoolItem:
    return PoolItem(wid, f"Title {wid}", 2024, abstract, sources, sim)


def test_report_counts_unique_contribution_overlap_and_recall() -> None:
    pool = [
        item("W1", {"intent"}, 0.9),
        item("W2", {"intent", "neighbor"}, 0.7),
        item("W3", {"neighbor"}, 0.3, abstract=False),
    ]
    r = report("q", pool, 120, relevant={"W1", "W3", "W9"})
    assert r.pool_size == 3 and r.duration_ms == 120
    assert r.by_source["intent"].count == 2 and r.by_source["intent"].unique == 1
    assert r.by_source["neighbor"].abstract_rate == 0.5
    assert r.overlap == {"intent&neighbor": 1 / 3}
    assert r.recall == 2 / 3 and r.labelled == 3
    assert r.recall_by_source == {"intent": 1 / 3, "neighbor": 1 / 3}
    assert report("q", pool, 1).recall is None  # no labels, no made-up recall


def test_label_sheet_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "labels.csv"
    pools = {"q": [item("W2", {"intent"}, 0.2), item("W1", {"intent"}, 0.8)]}
    assert write_label_sheet(path, pools) == 2
    lines = path.read_text().splitlines()
    assert lines[1].startswith("q,W1,")  # most similar first, easiest to judge
    assert read_labels(path) == {}  # blank = unjudged
    path.write_text(path.read_text().replace(",\n", ",1\n", 1))
    assert read_labels(path) == {"q": {"W1"}}
