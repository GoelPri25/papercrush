"""FastAPI application. Run: ``uvicorn papercrush.api:app``."""

import dataclasses
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from papercrush.config import Settings, get_settings
from papercrush.db import Database
from papercrush.embeddings import Embedder, OllamaEmbedder, embedder_from_settings
from papercrush.ingestion.cache import DbResponseCache
from papercrush.ingestion.openalex import (
    OpenAlexClient,
    OpenAlexError,
    OpenAlexRateLimited,
    OpenAlexUnavailable,
    client_from_settings,
)
from papercrush.ingestion.search import SearchService
from papercrush.ingestion.topics import parse_topic
from papercrush.llm.client import ChatClient, OpenAICompatClient, search_llm_from_settings
from papercrush.logging_setup import configure_logging, request_id_var
from papercrush.models import Paper, PaperProfile
from papercrush.profiles.jobs import enqueue_profiles, latest_profiles, request_facts
from papercrush.profiles.llm import provider_identity
from papercrush.recommend.service import RecommendationService
from papercrush.schemas import (
    DeckRequest,
    DeckResponse,
    ErrorResponse,
    PaperOut,
    ProfileOut,
    SearchParams,
    SearchResponse,
    TopicOut,
    TopicsResponse,
)

logger = logging.getLogger("papercrush.api")


def _error(status: int, code: str, message: str) -> JSONResponse:
    body = ErrorResponse.model_validate({"error": {"code": code, "message": message}})
    return JSONResponse(status_code=status, content=body.model_dump())


def create_app(
    settings: Settings | None = None,
    *,
    database: Database | None = None,
    openalex: OpenAlexClient | None = None,
    embedder: Embedder | None = None,
    search_llm: ChatClient | None = None,
    configure_logs: bool = True,
) -> FastAPI:
    settings = settings or get_settings()
    if configure_logs:
        configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = database or Database(settings.database_url)
        client = openalex or client_from_settings(settings, DbResponseCache(db))
        provider, model = provider_identity(settings)
        app.state.db = db
        app.state.profile_identity = (provider, model)
        app.state.search = SearchService(client, provider, model)
        app.state.openalex = client
        embed = embedder or embedder_from_settings(settings)
        llm_owned = search_llm is None
        # The search agent and judge wait out a short per-minute limit (and retry once)
        # rather than build the deck without them.
        llm: ChatClient | None = search_llm or search_llm_from_settings(
            settings, max_inline_wait_s=settings.search_llm_max_wait_s
        )
        # Same rule as the worker: fact sheets are written when a model and LLM are set.
        app.state.facts_enabled = bool(settings.profile_facts_model) and llm is not None
        app.state.recommend = RecommendationService(
            client,
            embed,
            provider,
            model,
            llm=llm,
            agent_rounds=settings.search_llm_max_rounds,
            rerank_top=settings.search_llm_rerank_top,
            judge_model=settings.search_llm_judge_model,
            judge_reasoning_effort=settings.search_llm_judge_reasoning_effort,
        )
        yield
        if llm_owned and isinstance(llm, OpenAICompatClient):
            llm.close()
        if embedder is None and isinstance(embed, OllamaEmbedder):
            embed.close()
        if openalex is None:
            client.close()
        if database is None:
            db.dispose()

    app = FastAPI(title="PaperCrush API", version="0.1.0", lifespan=lifespan)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "Accept"],
        )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        token = request_id_var.set(request_id[:64])
        started = time.monotonic()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = request_id[:64]
        # Path only: query strings may contain user research intent.
        logger.info(
            "http.request",
            extra={
                "request_id": request_id[:64],
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": round((time.monotonic() - started) * 1000),
            },
        )
        return response

    @app.exception_handler(OpenAlexRateLimited)
    async def _openalex_budget(_: Request, exc: OpenAlexRateLimited) -> JSONResponse:
        hours = max(1, round(exc.retry_after_s / 3600))
        return _error(
            503,
            "upstream_rate_limited",
            f"Today's free paper-search budget is used up. Try again in about {hours} h.",
        )

    @app.exception_handler(OpenAlexUnavailable)
    async def _openalex_down(_: Request, exc: OpenAlexUnavailable) -> JSONResponse:
        return _error(503, "upstream_unavailable", "Paper search is temporarily unavailable.")

    @app.exception_handler(OpenAlexError)
    async def _openalex_error(_: Request, exc: OpenAlexError) -> JSONResponse:
        return _error(502, "upstream_error", "Paper search failed upstream.")

    def get_session(request: Request) -> Iterator[Session]:
        db: Database = request.app.state.db
        with db.session() as session:
            yield session

    SessionDep = Annotated[Session, Depends(get_session)]

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz(session: SessionDep) -> dict[str, str]:
        session.execute(text("SELECT 1"))
        return {"status": "ready"}

    @app.get(
        "/v1/papers/search",
        response_model=SearchResponse,
        responses={502: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    )
    def search_papers(
        request: Request, session: SessionDep, params: Annotated[SearchParams, Query()]
    ) -> SearchResponse:
        service: SearchService = request.app.state.search
        return service.search(session, params)

    @app.post(
        "/v1/recommendations/deck",
        response_model=DeckResponse,
        responses={502: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    )
    def recommend_deck(request: Request, session: SessionDep, body: DeckRequest) -> DeckResponse:
        service: RecommendationService = request.app.state.recommend
        return service.deck(session, body)

    def _load(session: Session, paper_id: uuid.UUID) -> Paper:
        paper = session.scalar(select(Paper).where(Paper.id == paper_id))
        if paper is None:
            raise HTTPException(status_code=404, detail="paper not found")
        return paper

    @app.get(
        "/v1/topics",
        response_model=TopicsResponse,
        responses={502: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    )
    def search_topics(
        request: Request,
        q: Annotated[str, Query(max_length=100, description="Empty = largest topics")] = "",
        limit: Annotated[int, Query(ge=1, le=30)] = 12,
    ) -> TopicsResponse:
        """Interests come from OpenAlex's topic taxonomy, so any field can be picked."""
        client: OpenAlexClient = request.app.state.openalex
        raw = client.search_topics(q, per_page=limit)
        topics = [t for t in (parse_topic(r) for r in raw) if t]
        return TopicsResponse(
            query=q.strip(), results=[TopicOut(**dataclasses.asdict(t)) for t in topics]
        )

    def _profile_or_queue(request: Request, session: Session, paper: Paper) -> PaperProfile | None:
        # A card can outlive its profile: a deck saved on the phone, or a profile written
        # by an older generator version. Asking for it queues a fresh one (idempotent).
        found = latest_profiles(session, [paper.id]).get(paper.id)
        if found is None:
            provider, model = request.app.state.profile_identity
            if enqueue_profiles(session, [paper], provider, model):
                session.commit()
            found = latest_profiles(session, [paper.id]).get(paper.id)
        elif request.app.state.facts_enabled and request_facts(found):
            session.commit()
        return found

    @app.get("/v1/papers/{paper_id}", response_model=PaperOut)
    def get_paper(request: Request, paper_id: uuid.UUID, session: SessionDep) -> PaperOut:
        paper = _load(session, paper_id)
        return PaperOut.from_row(paper, _profile_or_queue(request, session, paper))

    @app.get("/v1/papers/{paper_id}/profile", response_model=ProfileOut)
    def get_profile(request: Request, paper_id: uuid.UUID, session: SessionDep) -> ProfileOut:
        paper = _load(session, paper_id)
        return ProfileOut.from_row(_profile_or_queue(request, session, paper))

    return app


def app_factory() -> FastAPI:
    return create_app()
