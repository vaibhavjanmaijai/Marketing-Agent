# Multi-Tenant AI Agent Platform — Build Status

**This is a checkpoint, not the finished platform.** Below is an honest account of
what's built and verified vs. what's still pending, so this is useful to you
immediately rather than something you have to dig through to evaluate.

## ✅ Done and verified (208/208 tests passing, run inside this package)

### Domain layer (`src/domain/`)
Clean Architecture core, zero external dependencies:
- **9 entities** with real invariants and state machines: `Tenant` (billing
  plans, quotas, status lifecycle), `User` (RBAC permission table), `Agent`
  (personality/prompt/model config — this is what makes Claude/GPT/Gemini
  swappable via config only), `Conversation`/`Message`, `LongTermMemoryItem`,
  `Lead` (qualification state machine), `KnowledgeDocument` (indexing
  lifecycle), `ApiKey`, `AnalyticsEvent`/`AuditLogEntry`
- **7 repository interfaces** (ports) — every tenant-scoped one requires
  `tenant_id` as a mandatory parameter
- **2 domain services**: `PromptInjectionGuard` (heuristic injection
  detection), `SystemPromptAssembler` (deterministic, provider-agnostic
  prompt building from an Agent's config)

### Application layer (`src/application/`) — functionally complete
- **Ports**: LLM provider, vector store, cache, email/WhatsApp senders,
  clock/id-generator/password-hasher/token-service
- **Every use case from the original spec, implemented and tested**:
  - **Chat** — `ChatOrchestrationUseCase`: quota checks, RAG retrieval,
    conversation memory windowing, bounded tool-call loop, automatic
    fallback-model logic, escalation, analytics
  - **Auth** — `LoginUseCase` / `RefreshTokenUseCase` / `CreateUserUseCase`:
    JWT auth (dependency-free HS256, wire-compatible with standard JWT),
    brute-force lockout, seat quotas, cross-tenant isolation
  - **Lead/CRM** — `CaptureLeadUseCase` / `UpdateLeadStatusUseCase` /
    `ListLeadsUseCase`: duplicate-merge logic, qualification state machine, RBAC
  - **Memory** — `RememberFactUseCase` / `RecallMemoryUseCase` /
    `ForgetMemoryUseCase`: dual writes (structured + vector), key-based upsert
  - **Knowledge** — `UploadKnowledgeDocumentUseCase` /
    `DeleteKnowledgeDocumentUseCase`: full chunk → embed → index pipeline,
    quota enforcement, symmetric vector cleanup on delete
  - **Analytics** — `GetDashboardSummaryUseCase` / `GetTimeSeriesUseCase`:
    aggregated dashboard metrics, daily time-series for charts
  - **Reports** — `GenerateReportUseCase`: composes analytics + top
    qualified leads into a structured digest with a plain-language narrative
  - **Content** — `GenerateContentUseCase`: social/blog/SEO/campaign copy
    generation, reusing the agent's own persona/tone (not a generic writer)
  - **Email** — `SendFollowUpEmailUseCase`: templated transactional
    follow-ups tied to leads
  - **WhatsApp** — `SendWhatsAppFollowUpUseCase`: templated WhatsApp
    follow-ups tied to leads

### Infrastructure fakes (`src/infrastructure/fakes/`, `src/infrastructure/persistence/in_memory/`)
Real, working implementations (not stubs) backing every port above:
in-memory repositories with actual tenant-isolation logic, a genuine
cosine-similarity vector store, a scriptable LLM provider, PBKDF2 password
hashing, and a from-scratch HS256 JWT implementation — all using **only the
Python standard library**, because this build sandbox has no network access
to install pytest/FastAPI/SQLAlchemy/etc. These fakes are what the test
suite runs against, and they're also usable for local development without
Docker once the FastAPI layer exists.

### Run the tests yourself
```bash
cd ai-engine
make test          # or: python3 -m unittest discover -s tests -p "test_*.py" -v
```
No `pip install` needed — everything here runs on Python 3.12 stdlib alone.

## 🔧 In progress: Real infrastructure adapters

### PostgreSQL (`src/infrastructure/persistence/postgres/`, `alembic/`) — adapters written, NOT yet executable-tested
- SQLAlchemy 2.0 async models for all 11 tables, matching the domain
  entities field-for-field (verified by cross-checking every field name
  against the live domain dataclasses — see `tests/` for the domain
  layer those checks ran against)
- Full repository adapter implementations for all 7 repository
  interfaces (`SqlAlchemyTenantRepository`, `SqlAlchemyUserRepository`,
  `SqlAlchemyAgentRepository`, `SqlAlchemyConversationRepository`,
  `SqlAlchemyMemoryRepository`, `SqlAlchemyLeadRepository`,
  `SqlAlchemyKnowledgeDocumentRepository`, `SqlAlchemyApiKeyRepository`,
  `SqlAlchemyAnalyticsRepository`, `SqlAlchemyAuditLogRepository`)
- `SqlAlchemyUnitOfWork` for atomic multi-repository transactions per use
  case (e.g. one chat turn = message append + analytics record, committed
  together or not at all)
- Initial Alembic migration (`alembic/versions/0001_initial_schema.py`)
  implementing the RLS + partitioning design from the earlier schema
  session: range-partitioned `conversations`/`messages`/
  `analytics_events`/`audit_log_entries`, RLS policies on every
  tenant-scoped table keyed off `current_setting('app.current_tenant_id')`,
  a `super_admin_role` RLS bypass, and a narrowly-scoped `webhook_ingress`
  role

**Honest caveat**: this sandbox has no network access, so `sqlalchemy`,
`asyncpg`, and `alembic` cannot be installed here. Every file above was
written carefully against the documented APIs and double-checked by
cross-referencing every domain entity field name against the live,
tested domain layer — but it has **not been executed**. Treat it as
"ready to test," not "tested," until you run:
```bash
pip install -r requirements.txt
createdb ai_engine
alembic upgrade head
```
against a real Postgres instance in your own environment.

### Redis, Pinecone, and LLM providers — adapters written, NOT yet executable-tested
- `RedisCache` (`src/infrastructure/persistence/redis/`): full `CachePort`
  implementation over `redis.asyncio`, including atomic `INCR`+`EXPIRE`
  handling for rate-limit counters (set-once-on-creation, not reset every
  increment — this is what makes `LoginUseCase`'s brute-force lockout
  actually work) and `SET NX EX` for idempotency keys/locks
- `PineconeVectorStore` (`src/infrastructure/persistence/pinecone/`): full
  `VectorStorePort` implementation using a shared index with
  `tenant_id`/`agent_id` stored as metadata and applied as a mandatory
  query filter — the same isolation guarantee verified against
  `InMemoryVectorStore` in the chat orchestration tests, enforced here at
  the Pinecone query layer
- `ClaudeProvider`, `GptProvider`, `GeminiProvider`
  (`src/infrastructure/llm/providers/`): full `LLMProviderPort`
  implementations for all three required providers, each translating
  between `LLMRequest`/`ChatTurn`/`ToolDefinition` and that SDK's native
  shape (Anthropic's `tool_result` content blocks, OpenAI's dedicated
  `tool` role, Gemini's `function_response` parts and "model" role
  naming). `ProductionLLMProviderFactory` resolves `ModelProvider` →
  concrete adapter and is the only place in the codebase that branches on
  provider — verified by simulation that its caching has no recursion bug
  when Claude's embeddings delegate to the OpenAI adapter
- Every adapter's exception handling distinguishes retryable (5xx,
  connection errors, rate limits) from non-retryable (4xx, bad config)
  failures via `LLMProviderError.retryable`, feeding directly into
  `ChatOrchestrationUseCase`'s existing fallback-model logic with no
  changes needed there

### FastAPI presentation layer — written, NOT yet executable-tested
- All 9 endpoints (`/chat`, `/lead`, `/memory`, `/knowledge`, `/analytics/*`,
  `/report`, `/content`, `/email`, `/whatsapp`) plus `/auth/*` and `/health`,
  wired through routers → use cases → real adapters
- DI container (`src/presentation/api/v1/dependencies/container.py`),
  JWT bearer auth + API-key auth (with RLS tenant-context ordering fixed
  during review — see below), a reusable `require_tenant_scoped_user`
  guard, rate-limiting/security-headers/request-logging middleware, and a
  global `DomainException` → HTTP status exception handler
- Real `AgentTool` implementations (`create_lead`, `save_memory`,
  `search_knowledge_base`, `escalate_to_human`) wrapping the tested
  Lead/Memory/Knowledge use cases — these give chat agents the actual
  tool-calling abilities the spec requires, not an empty tool registry
- **Caught and fixed during this build**: an early version of
  `get_current_user` had a circular dependency on `get_db_session` for
  setting the RLS tenant context before the session it was supposed to
  scope was opened; redesigned to use a self-contained short-lived
  lookup session instead. A test bug (invalid placeholder UUID strings in
  `ToolExecutionContext.conversation_id`) was also caught via the test
  suite and fixed.

### Two production agent configs — fully built and tested (zero deps, executable now)
- `agents/apna_mestri/agent_config.py` / `agents/choose_again/agent_config.py`:
  real `Agent` domain entities built from your spec — personalities, tones,
  forbidden topics, escalation rules, domain-restricted knowledge scopes,
  Claude-primary/GPT-or-Gemini-fallback model configs
- Starter knowledge base FAQ content for both agents
  (`agents/*/knowledge_base/starter_faqs.py`)
- `scripts/seed_agents.py`: provisions both tenants, agents, and KB
  content through the real use cases (not direct SQL), plus a super admin
- 10 tests covering both configs, including a check that their knowledge
  domains never overlap — all passing today since this only depends on
  the already-tested domain layer

### Docker, AWS, CI/CD — written, NOT yet executable-tested
- `deploy/docker/Dockerfile` (multi-stage, non-root, healthcheck) and
  `docker-compose.yml` (Postgres + Redis + migration job + engine, full
  local stack)
- `deploy/aws/terraform/`: VPC (public/private subnets, NAT), RDS Postgres
  (multi-AZ, encrypted), ElastiCache Redis (encrypted in transit/at rest),
  ECS Fargate cluster + service + autoscaling, ALB with HTTPS redirect,
  Secrets Manager for every credential (DB URL, Redis URL, JWT secret,
  all LLM/Pinecone keys — never plaintext env vars)
- `.github/workflows/ci-cd.yml`: test → lint → build/push to ECR → run
  migrations → blue/green-style ECS deploy → wait for stability

## Quick start (once you have network access for pip/docker)

**Local full stack:**
```bash
cp .env.example .env   # fill in JWT_SECRET_KEY and any LLM/Pinecone keys you have
cd deploy/docker && docker compose up --build
# engine on http://localhost:8000, docs at /docs
```

**Seed the two production agents (Apna Mestri + ChooseAgain) once the stack is up:**
```bash
export DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/ai_engine
export SUPER_ADMIN_PASSWORD=choose-a-real-password
python -m scripts.seed_agents
```

**AWS deployment:**
```bash
cd deploy/aws/terraform
terraform init
terraform apply -var="container_image=<ecr-uri>:latest" -var="acm_certificate_arn=<your-cert-arn>"
# then populate the 4 empty third-party API key secrets Terraform created:
aws secretsmanager put-secret-value --secret-id ai-engine/anthropic-api-key --secret-string "sk-ant-..."
```
### Email/WhatsApp adapters and Admin Dashboard — written, NOT yet executable-tested
- `SesEmailSender` (`src/infrastructure/messaging/email/`): AWS SES v2
  adapter for `EmailSenderPort`, used by `SendFollowUpEmailUseCase`
- `MetaWhatsAppSender` (`src/infrastructure/messaging/whatsapp/`): Meta
  WhatsApp Cloud API adapter for `WhatsAppSenderPort`, correctly
  distinguishing template messages (required outside the 24h
  customer-service window) from freeform text (only valid inside it) —
  chosen over Twilio/Gupshup as the direct, lowest-cost path for
  India-based numbers; swappable behind the same interface later
- Both wired into the DI container with fail-fast config validation
  (`get_email_sender()`/`get_whatsapp_sender()` now construct real
  adapters instead of raising `NotImplementedError`)
- `src/presentation/admin/static/index.html`: a single-file admin
  dashboard (zero build step, vanilla JS, talks to the API via `fetch`) —
  tenant login, agent switcher, an "activity pulse" feed, dashboard
  stats, lead pipeline management, knowledge base upload/list/delete, and
  periodic report generation. Mounted at `/admin` in `src/presentation/api/main.py`
- Two small new routes added to close gaps the dashboard surfaced:
  `GET /agents` (tenant's agent list) and `GET /knowledge` (per-agent
  document list, backed by a new, tested `ListKnowledgeDocumentsUseCase`)
- HTML structure validated with Python's `html.parser` (balanced tags,
  no mismatches) and the embedded JS validated with `node --check`
  (genuine syntax verification, not a guess) — both pass

### LangGraph orchestration — node logic written AND tested; graph wiring NOT executable here
- `src/infrastructure/llm/orchestration/`: a genuine second orchestration
  strategy built on LangGraph's `StateGraph` API, not a stub — six nodes
  (`load_context`, `scan_and_append_message`, `retrieve_knowledge`,
  `generate`, `execute_tools`, `persist`) reimplementing
  `ChatOrchestrationUseCase`'s exact logic line-for-line against the same
  ports, wired into a graph whose topology (a conditional edge on
  `generate`'s output looping through `execute_tools` and back, bounded
  by the same `_MAX_TOOL_CALL_ROUNDS=4`) mirrors the use case's `while`
  loop exactly
- **Every node module is plain async Python with zero `langgraph`
  dependency** — only `chat_graph.py` itself (the `StateGraph` wiring)
  needs the package installed. This was a deliberate packaging choice,
  and a real bug in an earlier draft (the package `__init__.py` eagerly
  importing `chat_graph.py`, which broke importing *any* node without
  `langgraph` installed) was caught and fixed by actually trying the
  import, not just AST-checking
- `tests/unit/application/test_langgraph_chat_nodes.py`: **8/8 passing**,
  manually driving the exact node sequence the compiled graph would run
  (the same control flow, executed via a plain Python loop instead of
  LangGraph's executor) against the identical 8 scenarios
  `test_chat_orchestration.py` covers for the default use case — RAG,
  tool-call loop, escalation, fallback, no-fallback-configured, prompt
  injection, quota. This also caught a real logic bug during development:
  an earlier draft placed the loop-continuation check after
  `execute_tools` instead of after `generate`, which would have tested
  stale tool-call data; fixed before any test was written against it,
  then confirmed correct by these 8 tests passing
- Selectable via `CHAT_ORCHESTRATION_STRATEGY=langgraph` env var —
  `build_chat_orchestrator()` in `container.py` is the one place that
  branches on strategy; `chat_router.py` never knows which it got, since
  both implementations expose the identical
  `execute(ChatRequestDTO) -> ChatResponseDTO` contract
- What's NOT executable here: the actual compiled `StateGraph` (needs
  `langgraph` installed) and therefore `LangGraphChatOrchestrator` itself
  end-to-end — only the node functions it calls are verified live

CI/CD (`.github/workflows/ci-cd.yml`) handles build/push/migrate/deploy on every push to `main` once `AWS_DEPLOY_ROLE_ARN` and the subnet/security-group secrets are set in the repo.

## ⏳ Not yet built

- **CSRF middleware** — deliberately not added: this API uses bearer
  tokens and API keys exclusively (no cookie-based session auth), which
  removes CSRF's attack precondition rather than requiring a token
  workaround (see `SecurityHeadersMiddleware`'s docstring for the
  reasoning); would need to be added if a future frontend introduces
  cookie auth

## Why this shape

Per your instruction, business logic was completed against in-memory fakes
before any real infrastructure, so the application layer is provably
correct independent of Postgres/Redis/Pinecone/LangGraph being wired up.
Swapping in real adapters next means implementing the same interfaces
already defined in `src/application/interfaces/` and `src/domain/
repositories/` — the use cases above do not change.

---

## Phase 2 — Apna Mestri Business AI Agents

### 6 Production Agents Built

| Agent | Slug | Capabilities |
|-------|------|-------------|
| Marketing AI | `apna-mestri-marketing` | Instagram, Facebook, LinkedIn, X, Google Ads, Meta Ads, Email, Blog, SEO, WhatsApp campaigns. Festival/seasonal content generation. |
| Customer Support AI | `apna-mestri-support` | Service questions, pricing, availability, FAQs, order tracking. Auto-creates support tickets. Human escalation on trigger keywords. |
| Vendor Onboarding AI | `apna-mestri-vendor-onboarding` | Registers vendors, AI-classifies category (cement/steel/tiles/paint/etc), collects 3 required docs, manages review→approval flow. |
| Labour Matching AI | `apna-mestri-matching` | Multi-factor scoring (rating 40%, distance 30%, price 20%, experience 10%). Recommends top workers per job. Creates and tracks bookings. |
| Lead Qualification AI | `apna-mestri-lead-qualification` | AI scores leads 0–1, detects spam, routes to correct team (sales/support/vendor_team/architect_team). Bulk qualify entire pipeline. |
| Analytics AI | `apna-mestri-analytics` | Full dashboard: lead funnel, workforce stats, vendor pipeline, booking volume. Revenue forecast. AI-generated narrative. |

### New Endpoints

```
POST   /api/v1/marketing/content/generate        — Generate content for one platform
POST   /api/v1/marketing/content/bulk-campaign   — Generate full campaign (all platforms)
GET    /api/v1/marketing/content/calendar        — Content calendar with filters
POST   /api/v1/marketing/content/{id}/schedule   — Schedule content for publishing
GET    /api/v1/marketing/campaign-templates      — Pre-built Apna Mestri campaign templates

POST   /api/v1/support/chat                      — Customer support conversation (auto-creates ticket)
GET    /api/v1/support/tickets                   — List support tickets
PATCH  /api/v1/support/tickets/{id}/resolve      — Resolve a ticket

POST   /api/v1/vendors                           — Register vendor (AI auto-classifies)
POST   /api/v1/vendors/{id}/documents            — Submit onboarding document
POST   /api/v1/vendors/{id}/submit-for-review    — Advance to review
POST   /api/v1/vendors/{id}/approve              — Approve & activate vendor
GET    /api/v1/vendors                           — List vendors with filters

POST   /api/v1/matching/workers                  — Register worker/contractor
POST   /api/v1/matching/match                    — Find and score best workers for a job
POST   /api/v1/matching/bookings                 — Create a job booking
PATCH  /api/v1/matching/workers/{id}/availability — Update worker availability

POST   /api/v1/qualification/leads/{id}/qualify  — AI-qualify a single lead
POST   /api/v1/qualification/leads/bulk-qualify  — Qualify all new leads in batch

GET    /api/v1/analytics-ai/dashboard            — Full dashboard with AI narrative
GET    /api/v1/analytics-ai/revenue-forecast     — Revenue forecast from active bookings
```

### Phase 2 Architecture

- **208/208 tests passing** (152 Phase 1 + 56 Phase 2)
- All agents follow identical Clean Architecture: domain entities → repositories → use cases → routers
- Zero changes to Phase 1 core engine — new agents are additive only
- New domain entities: `WorkerProfile`, `VendorProfile`, `ContentPiece`, `ServiceBooking`, `SupportTicket`
- New value objects: `WorkerCategory`, `VendorCategory`, `ContentPlatform`, `ContentType`
- New knowledge domains: `LABOUR_MATCHING`, `VENDOR_ONBOARDING`, `MARKETING_CONTENT`, `LEAD_QUALIFICATION`, `ANALYTICS_INSIGHTS`, `BOOKING_SCHEDULING`, `WORKER_PROFILES`, `MATERIAL_CATALOGUE`
- DB migration: `alembic/versions/0002_phase2_agent_tables.py` — 5 new tables with RLS policies
- Seed script: `python -m scripts.seed_phase2_agents` (run after `seed_agents.py`)

### Deploy Phase 2

```bash
# After Phase 1 deployment, apply the new migration
alembic upgrade head

# Seed the 6 Phase 2 agents
export DATABASE_URL=postgresql+asyncpg://...
python -m scripts.seed_phase2_agents
```
