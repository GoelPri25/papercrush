import httpx
import respx

from papercrush.ingestion.openalex import OpenAlexClient
from papercrush.profiles.family_tree import OpenAlexFamilyTree

BASE = "https://openalex.test"


def client() -> OpenAlexClient:
    return OpenAlexClient(BASE, sleep=lambda _: None, max_retries=0, requests_per_second=0)


def rec(n: int, cited: int, doi: str | None = None) -> dict[str, object]:
    return {
        "id": f"https://openalex.org/W{n}",
        "display_name": f"Real-looking Title {n}",
        "publication_year": 2017,
        "doi": doi,
        "cited_by_count": cited,
    }


@respx.mock
def test_family_tree_from_openalex_references_and_citations() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        f = request.url.params["filter"]
        if f.startswith("openalex_id:"):
            assert f == "openalex_id:W2|W3"
            return httpx.Response(
                200, json={"results": [rec(2, 10), rec(3, 99, "https://doi.org/10.1/x")]}
            )
        assert f.startswith("cites:W1")
        return httpx.Response(200, json={"results": [rec(4, 50), {"id": None}]})

    respx.get(f"{BASE}/works").mock(side_effect=handler)
    tree = OpenAlexFamilyTree(client()).family_tree("W1", ["W2", "W3", "W2"])
    assert tree.status == "available"
    assert [m.openalex_id for m in tree.foundations] == ["W3", "W2"]  # most cited first
    assert tree.foundations[0].url == "https://doi.org/10.1/x"
    assert [m.openalex_id for m in tree.follow_ups] == ["W4"]


@respx.mock
def test_family_tree_degrades_when_openalex_down() -> None:
    respx.get(f"{BASE}/works").mock(side_effect=httpx.ConnectError("down"))
    assert OpenAlexFamilyTree(client()).family_tree("W1", ["W2"]).status == "unavailable"


@respx.mock
def test_family_tree_none_found() -> None:
    respx.get(f"{BASE}/works").mock(return_value=httpx.Response(200, json={"results": []}))
    tree = OpenAlexFamilyTree(client()).family_tree("W1", [])
    assert tree.status == "none_found"
