import pytest

from papercrush.db import Database
from papercrush.ingestion.cache import DbResponseCache

pytestmark = pytest.mark.db


def test_db_cache_round_trip_expiry_and_upsert(database: Database) -> None:
    cache = DbResponseCache(database)
    assert cache.get("k") is None
    cache.put("k", "/works", {"results": [1]}, ttl_s=60)
    assert cache.get("k") == {"results": [1]}
    cache.put("k", "/works", {"results": [2]}, ttl_s=60)
    assert cache.get("k") == {"results": [2]}
    cache.put("old", "/works", {"results": []}, ttl_s=-1)
    assert cache.get("old") is None
    assert cache.purge_expired() == 1
