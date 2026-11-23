import pytest
from pydantic import ValidationError

from papercrush.schemas import DeckRequest


def test_ids_are_normalised_deduped_and_validated() -> None:
    req = DeckRequest(
        matched_ids=["https://openalex.org/W1", "W1", "W2", "junk", "W3; DROP TABLE"],
        topic_ids=["https://openalex.org/T10064", "T10064", "graph neural networks", ""],
        looking_for="   sparse    attention  ",
    )
    assert req.matched_ids == ["W1", "W2"]
    assert req.topic_ids == ["T10064"]
    assert req.looking_for == "sparse attention"
    assert DeckRequest(looking_for=" ").looking_for is None


def test_limits_enforced() -> None:
    with pytest.raises(ValidationError):
        DeckRequest(limit=100)
    with pytest.raises(ValidationError):
        DeckRequest(topic_ids=["T1"] * 6)
