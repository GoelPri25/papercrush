"""Postgres-backed cache of OpenAlex responses (shared by the API and the worker).

OpenAlex meters requests (the anonymous budget is shared per IP and small), so repeated
searches, related-works lookups and family-tree fetches are served from here for a day.
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from papercrush.db import Database
from papercrush.models import OpenAlexCache

logger = logging.getLogger(__name__)


class DbResponseCache:
    def __init__(self, database: Database) -> None:
        self._db = database

    def get(self, key: str) -> dict[str, Any] | None:
        with self._db.session() as s:
            row = s.scalar(
                select(OpenAlexCache).where(
                    OpenAlexCache.key == key, OpenAlexCache.expires_at > datetime.now(UTC)
                )
            )
            return dict(row.payload) if row else None

    def put(self, key: str, path: str, payload: dict[str, Any], ttl_s: int) -> None:
        expires = datetime.now(UTC) + timedelta(seconds=ttl_s)
        stmt = insert(OpenAlexCache).values(key=key, path=path, payload=payload, expires_at=expires)
        stmt = stmt.on_conflict_do_update(
            index_elements=[OpenAlexCache.key],
            set_={"payload": payload, "expires_at": expires, "path": path},
        )
        try:
            with self._db.session() as s:
                s.execute(stmt)
                s.commit()
        except Exception:  # a cache write must never fail a user request
            logger.warning("openalex.cache.write_failed", exc_info=True)

    def purge_expired(self) -> int:
        with self._db.session() as s:
            result = s.execute(
                delete(OpenAlexCache).where(OpenAlexCache.expires_at <= datetime.now(UTC))
            )
            s.commit()
            return int(getattr(result, "rowcount", 0) or 0)
