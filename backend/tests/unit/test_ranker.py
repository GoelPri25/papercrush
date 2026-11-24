from papercrush.recommend.ranker import WEIGHTS, Candidate, RankContext, Seed, rank


def cand(key: str, emb: list[float] | None, **kw: object) -> Candidate:
    data: dict[str, object] = {
        "title": f"Paper {key}",
        "abstract": "An abstract.",
        "topics": [],
        "publication_year": 2022,
        "cited_by_count": 10,
        "source_rank": 0.5,
    }
    data.update(kw)
    return Candidate(key=key, embedding=emb, **data)  # type: ignore[arg-type]


def ctx(
    intent: list[float] | None = None,
    seeds: list[Seed] | None = None,
    passed: list[Seed] | None = None,
) -> RankContext:
    return RankContext(
        intent_text="sparse attention",
        intent_is_user_text=True,
        intent_embedding=intent,
        seeds=seeds or [],
        passed=passed or [],
        this_year=2026,
    )


def test_weights_are_documented_and_bounded() -> None:
    assert set(WEIGHTS) == {"intent", "seed", "source", "abstract", "impact", "recency", "passed"}
    assert WEIGHTS["passed"] < 0 < WEIGHTS["intent"]
    assert abs(WEIGHTS["passed"]) < WEIGHTS["seed"]  # a pass is a skip, not a strong negative


def test_semantic_similarity_to_intent_drives_order() -> None:
    near = cand("W1", [1.0, 0.0, 0.0])
    far = cand("W2", [0.0, 1.0, 0.0])
    out = rank([far, near], ctx([1.0, 0.0, 0.0]), limit=2)
    assert [r.candidate.key for r in out] == ["W1", "W2"]
    assert out[0].reason.kind == "looking_for"
    assert out[0].features["intent"] == 1.0 and out[1].features["intent"] == 0.0


def test_lexical_fallback_without_embeddings() -> None:
    hit = cand("W1", None, title="Sparse attention for documents")
    miss = cand("W2", None, title="Protein folding")
    out = rank([miss, hit], ctx(None), limit=2)
    assert out[0].candidate.key == "W1"


def test_matched_papers_pull_similar_candidates_up_and_explain_why() -> None:
    seed = Seed("W9", "Graph Attention Networks", [], [0.0, 0.0, 1.0])
    like_seed = cand("W1", [0.0, 0.2, 0.98], neighbor_of="W9", sources={"neighbor"})
    plain = cand("W2", [0.0, 1.0, 0.0])
    out = rank([plain, like_seed], ctx([0.0, 0.6, 0.6], seeds=[seed]), limit=2)
    assert out[0].candidate.key == "W1"
    assert out[0].reason.kind == "similar_to_match"
    assert out[0].reason.related_key == "W9"
    assert "OpenAlex lists me as related" in out[0].reason.text


def test_passed_papers_only_break_near_ties() -> None:
    passed = Seed("W8", "Skipped", [], [1.0, 0.0])
    a = cand("W1", [0.99, 0.14], source_rank=0.55)  # looks like the skipped paper
    b = cand("W2", [0.7, 0.71], source_rank=0.5)
    assert rank([a, b], ctx(None), limit=2)[0].candidate.key == "W1"
    after = rank([a, b], ctx(None, passed=[passed]), limit=2)
    assert [r.candidate.key for r in after] == ["W2", "W1"]  # demoted, not banned
    # ...but a clearly better match for the user's intent still wins despite the pass.
    strong = rank([a, b], ctx([0.95, 0.31], passed=[passed]), limit=2)
    assert strong[0].candidate.key == "W1"


def test_mmr_avoids_serving_near_duplicates_back_to_back() -> None:
    dup1 = cand("W1", [0.9, 0.436, 0.0], source_rank=1.0)
    dup2 = cand("W2", [0.9, 0.43, 0.07], source_rank=0.99)
    other = cand("W3", [0.88, 0.0, 0.475], source_rank=0.9)
    off_topic = cand("W4", [0.0, 0.0, 1.0], source_rank=0.1)
    out = rank([dup1, dup2, other, off_topic], ctx([1.0, 0.0, 0.0]), limit=3)
    assert [r.candidate.key for r in out] == ["W1", "W3", "W2"]


def test_abstract_and_limits() -> None:
    no_abs = cand("W1", None, abstract=None, title="sparse attention")
    with_abs = cand("W2", None, title="sparse attention")
    out = rank([no_abs, with_abs], ctx(None), limit=1)
    assert len(out) == 1 and out[0].candidate.key == "W2"
    assert rank([], ctx(None), limit=5) == []


def test_each_interest_is_judged_against_its_own_query() -> None:
    # "protein" papers sit closer to their query than "graph" papers do to theirs;
    # a blended score would fill the deck with protein papers only.
    ctx_ = RankContext(
        intent_text="graph protein",
        intent_is_user_text=False,
        query_embeddings={"graph": [1.0, 0.0, 0.0], "protein": [0.0, 1.0, 0.0]},
        this_year=2026,
    )
    protein = [cand(f"P{i}", [0.0, 0.99 - i * 0.01, 0.1], query="protein") for i in range(3)]
    graph = [cand(f"G{i}", [0.7 - i * 0.05, 0.0, 0.7], query="graph") for i in range(3)]
    out = rank(protein + graph, ctx_, limit=2)
    assert {r.candidate.key for r in out} == {"P0", "G0"}
    assert all(r.reason.kind == "interest" for r in out)


def test_interest_reason_names_the_openalex_topic() -> None:
    ctx_ = RankContext(
        intent_text="Graph Neural Networks", intent_is_user_text=False, this_year=2026
    )
    c = cand(
        "W1",
        None,
        title="Graph neural networks at scale",
        query="Graph Neural Networks",
        query_label="Graph Neural Networks",
    )
    assert rank([c], ctx_, limit=1)[0].reason.text == (
        "A standout in Graph Neural Networks, one of your interests."
    )


def test_old_match_neighbours_must_fit_what_the_user_typed_now() -> None:
    # The user matched RL papers before, now types something unrelated.
    seed = Seed("W9", "RL for LLMs", [], [0.0, 1.0, 0.0])
    hits = [cand(f"S{i}", [1.0, 0.1 * i, 0.0], sources={"intent"}) for i in range(3)]
    off = [
        cand(f"N{i}", [0.1, 1.0, 0.0], sources={"neighbor"}, neighbor_of="W9", source_rank=1.0)
        for i in range(3)
    ]
    on = cand("N9", [1.0, 0.05, 0.0], sources={"neighbor"}, neighbor_of="W9", source_rank=0.4)
    out = rank(hits + off + [on], ctx([1.0, 0.0, 0.0], seeds=[seed]), limit=10)
    keys = [r.candidate.key for r in out]
    assert not any(k.startswith("N") and k != "N9" for k in keys)  # off-topic neighbours gone
    assert "N9" in keys  # an on-topic neighbour of an old match is still welcome
    assert len(out) == 4  # a shorter honest deck beats padding


def test_browsing_neighbours_are_judged_on_their_closest_interests_scale() -> None:
    ctx_ = RankContext(
        intent_text="graph protein",
        intent_is_user_text=False,
        query_embeddings={"graph": [1.0, 0.0, 0.0], "protein": [0.0, 1.0, 0.0]},
        this_year=2026,
    )
    graph = [cand(f"G{i}", [0.9 - 0.1 * i, 0.0, 0.3], query="graph") for i in range(3)]
    # Loosely related neighbour: alone in its own group it would be scaled to intent=1.0.
    loose = cand("N1", [0.3, 0.0, 0.95], sources={"neighbor"})
    out = {r.candidate.key: r for r in rank([*graph, loose], ctx_, limit=4)}
    assert out["N1"].features["intent"] == 0.0
    assert out["G0"].features["intent"] == 1.0


def test_a_new_query_ignores_unrelated_old_matches_but_keeps_related_ones() -> None:
    rl = Seed("W8", "RL for LLMs", [], [0.0, 1.0, 0.0])  # matched for an earlier query
    related = Seed("W9", "Weight editing", [], [1.0, 0.0, 0.1])
    hits = [cand(f"S{i}", [1.0, 0.1 * i, 0.2], sources={"intent"}) for i in range(4)]
    rl_like = cand("S9", [0.7, 0.7, 0.0], sources={"intent"})
    out = rank([*hits, rl_like], ctx([1.0, 0.0, 0.0], seeds=[rl]), limit=5)
    assert all(r.features["seed"] == 0.0 for r in out)  # the RL match no longer pulls
    assert all(r.reason.kind != "similar_to_match" for r in out)
    out = rank([*hits, rl_like], ctx([1.0, 0.0, 0.0], seeds=[rl, related]), limit=5)
    assert max(r.features["seed"] for r in out) == 1.0  # a related match still helps
