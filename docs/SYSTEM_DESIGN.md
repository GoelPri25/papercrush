# PaperCrush system design (diagrams)

These diagrams show the system as it exists today: paper ingestion and grounded profile
generation. Parts that are only planned are drawn with dashed lines and labelled
*planned*. Explanations are in [`BACKEND_ARCHITECTURE.md`](BACKEND_ARCHITECTURE.md).
The diagrams use Mermaid, which GitHub renders inline.

- [Simple overview: input → output](#simple-overview-input--output)
0. [Big picture (built + planned)](#0-big-picture-built--planned)
1. [System context](#1-system-context)
2. [Containers and deployment](#2-containers-and-deployment-docker-compose)
3. [Backend components](#3-backend-components)
4. [Search request sequence](#4-search-request-sequence)
5. [Profile generation sequence](#5-profile-generation-sequence-worker)
6. [Profile job lifecycle](#6-profile-job-lifecycle-state-machine)
7. [Grounding pipeline](#7-grounding-pipeline)
8. [Normalization and deduplication](#8-normalization-and-deduplication)
9. [Data model](#9-data-model-er-diagram)
10. [Failure handling](#10-failure-handling-and-degradation)
11. [Roadmap view](#11-roadmap-view)

---

## Simple overview: input → output

```mermaid
flowchart LR
    IN["🔎 INPUT<br/>Research question<br/>e.g. 'sparse attention'"]
    S1["1 · Find papers<br/>OpenAlex"]
    S2["2 · Clean up<br/>remove duplicates"]
    S3[("3 · Save<br/>database")]
    OUT1["📄 OUTPUT 1 (instant)<br/>List of real papers<br/>title · authors · year · link"]
    S4["4 · Write profile card<br/>in the background"]
    OUT2["💘 OUTPUT 2 (seconds later)<br/>Paper profile card<br/>backed by quotes from the abstract"]

    IN --> S1 --> S2 --> S3 --> OUT1
    S3 --> S4 --> OUT2

    classDef io fill:#3a2f5b,stroke:#b39ddb,color:#f3eaff;
    classDef step fill:#0b3a66,stroke:#5aa9ff,color:#e8f2ff;
    class IN,OUT1,OUT2 io;
    class S1,S2,S3,S4 step;
```

| | What goes in | What comes out |
|---|---|---|
| **Search** | A research question (plus optional year range, newest-first, open-access only) | Up to 20 real papers, immediately |
| **Profile card** | One saved paper and its abstract | A short card (about me, contribution, method, best result, limitations), every claim backed by a quote. A paper with no abstract gets a basic card built from its details only. |

For more detail, see the diagrams below.

---

## 0. Big picture (built + planned)

Solid blue boxes are built. Grey dashed boxes are planned (M1 to M3). Solid arrows are
data flows that run today; dotted arrows are planned flows.

```mermaid
flowchart TB
    app["📱 Android App<br/>React Native + Expo"]

    subgraph BACKEND["FastAPI backend"]
        direction TB
        api["FastAPI API<br/>/v1/papers/*"]
        auth["Auth + Research Profiles"]
        swipes["Swipe Feedback<br/>Match / Pass / Undo"]
        search["Search Service<br/>fetch → normalize → dedupe → save"]
        disc["Discovery Service<br/>decks of 20"]
    end

    subgraph SOURCES["Paper sources"]
        openalex["OpenAlex API"]
        s2["Semantic Scholar API"]
    end

    subgraph AI["Profile pipeline (async)"]
        direction TB
        queue["Job Queue<br/>paper_profiles table<br/>dedup key: paper + version + input hash"]
        worker["Profile Worker<br/>SKIP LOCKED · retries"]
        gen["LLM Profile Generator<br/>structured JSON<br/>extractive default · Anthropic opt-in"]
        val["Schema + Evidence Validation<br/>verbatim quotes · numbers · injection filter"]
        meta["Metadata-only card<br/>no abstract → no LLM call"]
    end

    subgraph REC["Recommendations"]
        emb["Embedding Model"]
        rec["Recommendation Engine<br/>relevance + novelty"]
    end

    pg[("PostgreSQL<br/>papers · profiles · search logs<br/>(users, swipes: planned)")]
    vec[("pgvector<br/>paper embeddings")]

    app -- "search" --> api
    api -- "paper cards + profile status" --> app
    app -. "swipe, save, undo" .-> api

    api --> search
    search -- "query + filters" --> openalex
    search -. "later" .-> s2
    search -- "upsert papers" --> pg
    search -- "enqueue (never waits)" --> queue

    queue --> worker
    worker -- "has abstract" --> gen --> val -- "grounded card" --> pg
    worker -- "no abstract" --> meta --> pg

    api -.-> auth -.-> pg
    api -.-> swipes -.-> pg
    api -.-> disc
    disc -. "get candidates" .-> rec
    pg -. "user preferences" .-> rec
    worker -. "embed new papers" .-> emb -.-> vec -.-> rec
    rec -. "20 ranked papers" .-> disc

    classDef built fill:#0b3a66,stroke:#5aa9ff,color:#e8f2ff;
    classDef planned fill:#2b2b2b,stroke:#9e9e9e,color:#d0d0d0,stroke-dasharray: 5 4;
    classDef store fill:#1f2d3d,stroke:#5aa9ff,color:#e8f2ff;
    classDef plannedStore fill:#2b2b2b,stroke:#9e9e9e,color:#d0d0d0,stroke-dasharray: 5 4;
    classDef client fill:#3a2f5b,stroke:#b39ddb,color:#f3eaff;

    class api,search,openalex,queue,worker,gen,val,meta built;
    class auth,swipes,disc,s2,emb,rec planned;
    class pg store;
    class vec plannedStore;
    class app client;
```

How this differs from a common first sketch: normalization and deduplication happen
**inside the search request**, not in a queued worker, so papers come back immediately.
Only profile generation is queued, and the app polls each paper's profile status.

---

## 1. System context

```mermaid
flowchart LR
    user(["Researcher / student"])
    app["PaperCrush Android app<br/>(Expo, React Native)"]
    api["PaperCrush backend<br/>(FastAPI + worker)"]
    openalex[("OpenAlex API<br/>scholarly metadata")]
    llm[("Anthropic API<br/>optional, paid")]

    user -- "swipe, match, pass, read" --> app
    app -. "HTTPS JSON (planned client)" .-> api
    api -- "search /works" --> openalex
    api -. "structured profile generation<br/>(opt-in)" .-> llm
```

## 2. Containers and deployment (Docker Compose)

```mermaid
flowchart TB
    subgraph host["Developer machine: docker compose"]
        direction TB
        db[("db<br/>postgres:16-alpine<br/>:5433 → 5432<br/>volume: pgdata")]
        migrate["migrate<br/>alembic upgrade head<br/>(one-shot)"]
        api["api<br/>uvicorn papercrush.api<br/>:8000"]
        worker["worker<br/>python -m papercrush.worker"]
    end

    client(["Mobile app / curl / Swagger UI"]) -- ":8000" --> api
    migrate -- "1 · waits for healthy db" --> db
    api -- "2 · starts after migrate succeeds" --> db
    worker -- "2 · starts after migrate succeeds" --> db
    api -- "HTTPS" --> openalex[("OpenAlex")]
    worker -. "HTTPS (only if provider=anthropic)" .-> llm[("Anthropic API")]
```

| Service | Scaling | State |
|---|---|---|
| `api` | Stateless, so it can scale horizontally | None (only in-process clients) |
| `worker` | Several copies can run safely (`FOR UPDATE SKIP LOCKED`) | None |
| `db` | One primary | Everything: papers, profiles, the job queue, search logs |

## 3. Backend components

```mermaid
flowchart LR
    subgraph API["papercrush.api (FastAPI)"]
        mw["Request middleware<br/>request id · access log"]
        routes["Routes<br/>/v1/papers/search<br/>/v1/papers/{id}<br/>/v1/papers/{id}/profile<br/>/healthz /readyz"]
        errs["Error handlers<br/>503 upstream_unavailable<br/>502 upstream_error"]
    end

    subgraph ING["papercrush.ingestion"]
        search["SearchService<br/>(orchestration)"]
        oa["OpenAlexClient<br/>timeouts · retries · backoff<br/>rate limiter"]
        norm["normalize_work()<br/>→ NormalizedPaper"]
        dedupe["dedupe_papers()"]
        repo["repository.upsert_papers()"]
    end

    subgraph PROF["papercrush.profiles"]
        jobs["jobs<br/>enqueue · claim · complete · fail"]
        gen["ProfileGenerator<br/>(versioned)"]
        llmc["LLM clients<br/>Extractive (default)<br/>Anthropic (opt-in)"]
        ground["grounding<br/>verbatim quotes · numbers<br/>limitation cues · injection filter"]
        prompt["prompt<br/>untrusted-data delimiting"]
    end

    worker["papercrush.worker<br/>poll loop"]
    db[("PostgreSQL")]

    mw --> routes --> search
    routes --> errs
    search --> oa
    search --> norm --> dedupe --> repo --> db
    search --> jobs
    worker --> jobs --> db
    worker --> gen
    gen --> llmc
    llmc --> prompt
    gen --> ground
```

## 4. Search request sequence

The response never waits on profile generation.

```mermaid
sequenceDiagram
    autonumber
    actor App as Mobile app
    participant API as FastAPI
    participant SVC as SearchService
    participant OA as OpenAlex
    participant DB as PostgreSQL

    App->>API: GET /v1/papers/search?q=…&limit=20
    API->>API: validate params (422 on bad input)
    API->>SVC: search(params)
    SVC->>OA: GET /works?search=…&filter=…&per-page=40
    alt timeout / 429 / 5xx
        OA-->>SVC: error
        SVC->>OA: retry with backoff (honours Retry-After)
    end
    OA-->>SVC: results[] + meta.count
    SVC->>SVC: normalize → drop untitled/retracted → dedupe → top N
    SVC->>DB: upsert papers (match on openalex_id, DOI, title key)
    SVC->>DB: INSERT paper_profiles … ON CONFLICT DO NOTHING
    SVC->>DB: read latest profile status per paper
    SVC->>DB: INSERT search_logs (algorithm_version, served ids)
    SVC-->>API: SearchResponse
    API-->>App: 200 results[] with profile.status = pending / ready / …
    loop until status is terminal
        App->>API: GET /v1/papers/{id}/profile
        API->>DB: latest profile (current generator_version)
        API-->>App: status + card (when ready)
    end
```

## 5. Profile generation sequence (worker)

No database lock is held while the generator runs, because LLM calls can be slow.

```mermaid
sequenceDiagram
    autonumber
    participant W as Worker
    participant DB as PostgreSQL
    participant G as ProfileGenerator
    participant L as LLM client
    participant GR as Grounding

    loop every poll interval
        W->>DB: requeue stale RUNNING jobs
        W->>DB: SELECT pending … FOR UPDATE SKIP LOCKED LIMIT n
        W->>DB: mark RUNNING, attempts += 1 (commit)
        W->>DB: load paper, recompute input_hash
        alt hash differs from job
            W->>DB: mark SUPERSEDED
        else abstract missing or < 30 words
            W->>G: generate(snapshot)
            G-->>W: metadata-only card (no LLM call)
            W->>DB: status INSUFFICIENT_SOURCE
        else usable abstract
            W->>G: generate(snapshot)
            G->>G: strip instruction-like sentences
            G->>L: generate_profile(sanitised abstract)
            L-->>G: LLMProfileOutput (structured JSON)
            G->>GR: ground_output(output, abstract)
            GR-->>G: kept claims + grounding_report
            G-->>W: card (source_basis = abstract_only)
            W->>DB: status READY, content, provider, model, prompt_version
        end
        opt LLMError
            W->>DB: PENDING with backoff (retryable) or FAILED
        end
    end
```

## 6. Profile job lifecycle (state machine)

```mermaid
stateDiagram-v2
    [*] --> pending: search enqueues<br/>(unique paper, version, input_hash)
    pending --> running: worker claims<br/>(SKIP LOCKED)
    running --> ready: abstract-based card grounded
    running --> insufficient_source: no usable abstract<br/>(metadata-only card)
    running --> superseded: inputs changed since enqueue
    running --> pending: retryable error<br/>(backoff, attempts < max)
    running --> failed: non-retryable error<br/>or attempts exhausted
    running --> pending: stale lock timeout<br/>(worker crashed)
    ready --> [*]
    insufficient_source --> [*]
    superseded --> [*]
    failed --> [*]
```

A finished row is never regenerated. A new `generator_version`, a different model or
provider, or changed paper text gives a new `input_hash`, which means a **new row**.

## 7. Grounding pipeline

```mermaid
flowchart TD
    A["Abstract from OpenAlex<br/>(untrusted)"] --> B["Strip instruction-like sentences<br/>(prompt-injection filter)"]
    B --> C{"≥ 30 words?"}
    C -- no --> M["Metadata-only card<br/>evidence = metadata fields<br/>status insufficient_source"]
    C -- yes --> D["LLM / extractive generator<br/>structured output schema"]
    D --> E["For each claim"]
    E --> F{"Quotes verbatim in abstract?<br/>(≥ 3 words, case/space tolerant)"}
    F -- none --> X["Drop claim<br/>reason: no_verbatim_evidence"]
    F -- some --> G{"Every number in claim<br/>appears in its quotes?"}
    G -- no --> Y["Drop claim<br/>reason: unsupported_number"]
    G -- yes --> H{"Red flag?"}
    H -- yes --> I{"Quote contains<br/>limitation language?"}
    I -- no --> Z["Drop claim<br/>reason: evidence_not_a_limitation"]
    I -- yes --> K["Keep claim + verified quotes"]
    H -- no --> K
    K --> L{"about_me kept?"}
    X --> L
    Y --> L
    Z --> L
    L -- no --> N["Fallback: first abstract sentence"]
    L -- yes --> O["PaperProfileCard<br/>source_basis = abstract_only<br/>+ disclaimer + grounding_report"]
    N --> O
```

## 8. Normalization and deduplication

```mermaid
flowchart LR
    R["Raw OpenAlex work"] --> V{"id and title?"}
    V -- no --> D1["Discard"]
    V -- yes --> N["Normalize<br/>· DOI → lowercase, no prefix<br/>· abstract ← inverted index<br/>· strip HTML, unescape<br/>· year sanity check<br/>· source_url: DOI › landing › OpenAlex"]
    N --> RT{"retracted?"}
    RT -- yes --> D2["Discard"]
    RT -- no --> K["Dedupe keys<br/>oa:W… · doi:10.… · title:normalised"]
    K --> M{"Matches earlier result?<br/>(same DOI, same id, or same long title<br/>with years ≤ 2 apart and no conflicting DOIs)"}
    M -- no --> A["Append (keeps rank)"]
    M -- yes --> Q{"Better quality?<br/>DOI › abstract › non-preprint › citations"}
    Q -- yes --> S["Replace in place"]
    Q -- no --> SK["Skip"]
    A --> U["Upsert to DB<br/>(same match rules across searches;<br/>never overwrite an abstract with null)"]
    S --> U
```

## 9. Data model (ER diagram)

```mermaid
erDiagram
    PAPERS ||--o{ PAPER_PROFILES : "has versions"
    SEARCH_LOGS }o..o{ PAPERS : "served_paper_ids (JSON)"

    PAPERS {
        uuid id PK
        string openalex_id UK
        string doi UK "nullable, partial unique"
        text title
        string title_key "dedupe index"
        jsonb authors
        int publication_year
        date publication_date
        text venue
        text abstract "nullable"
        jsonb topics
        text source_url
        text open_access_url
        bool is_open_access
        int cited_by_count
        string work_type
        bool is_retracted
        string metadata_source
        timestamptz retrieved_at
    }

    PAPER_PROFILES {
        uuid id PK
        uuid paper_id FK
        string generator_version "UK part"
        string input_hash "UK part"
        string status "pending|running|ready|insufficient_source|failed|superseded"
        string source_basis "abstract_only|metadata_only"
        string provider
        string model
        string prompt_version
        jsonb content "PaperProfileCard"
        jsonb grounding_report
        text error
        int attempts
        timestamptz next_attempt_at
        timestamptz locked_at
        timestamptz completed_at
    }

    SEARCH_LOGS {
        uuid id PK
        text query
        jsonb params
        string algorithm_version
        jsonb served_paper_ids
        int source_total
        timestamptz created_at
    }
```

## 10. Failure handling and degradation

```mermaid
flowchart TD
    subgraph Search path
        S1["OpenAlex timeout / 429 / 5xx"] --> S2["Retry ×3, exponential backoff + jitter"]
        S2 -- still failing --> S3["503 upstream_unavailable"]
        S4["OpenAlex 4xx / malformed JSON"] --> S5["502 upstream_error (no retry)"]
        S6["Fewer than limit / zero results"] --> S7["200 with what exists"]
        S8["Missing abstract / authors / year / DOI"] --> S9["Field stays null; paper still served"]
    end
    subgraph Profile path
        P1["LLM 429 / 5xx / connection / bad JSON"] --> P2["Job back to pending, backoff 30s·2^n"]
        P2 -- attempts exhausted --> P3["failed: paper still served with real metadata"]
        P4["Refusal / 4xx"] --> P3
        P5["Worker crash mid-job"] --> P6["Stale-lock requeue after 10 min"]
    end
```

## 11. Roadmap view

```mermaid
flowchart LR
    M0["M0 · Mobile UI<br/>mock deck"] --> M1["M1 · Real discovery<br/>OpenAlex ingestion ✅<br/>sessions / swipes API"]
    M1 --> M2["M2 · AI profiles<br/>grounded, cached, versioned ✅<br/>eval fixtures"]
    M2 --> M3["M3 · Recommendations<br/>embeddings + pgvector"]
    M3 --> M4["M4 · Chat with papers<br/>full-text RAG + citations"]
    M4 --> M5["M5 · Arena / Factory"]

    classDef done fill:#d4f7dc,stroke:#2e7d32,color:#1b5e20;
    classDef todo fill:#f5f5f5,stroke:#9e9e9e,color:#424242,stroke-dasharray: 4 3;
    class M1,M2 done;
    class M0,M3,M4,M5 todo;
```

✅ marks parts that are implemented. M1 still needs the sessions, swipes and matches
endpoints and the mobile API client. M2 still needs the evaluation fixtures.
