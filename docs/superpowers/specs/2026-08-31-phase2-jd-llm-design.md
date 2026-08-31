# AI Career Intelligence Platform — Phase 2, Spec 2: JD Input & LLMProvider Abstraction

Design spec. Status: approved by user 2026-08-31.

## 1. Scope

Phase 2 ("Resume Engine") decomposes into four specs (see Spec 1's design
doc). This spec covers #2: **two independent pieces landing together**.

**A. `LLMProvider` abstraction** — an interface (matching the
`StorageProvider` pattern from Spec 1: ABC + concrete implementation +
FastAPI dependency for testability) with one concrete `AnthropicProvider`.
Proven by a real (non-mocked) integration test that calls the actual
Anthropic API — but skips cleanly (not fails) when `ANTHROPIC_API_KEY`
isn't set, so the branch stays green without a key. No user-facing feature
calls it yet; Spec 3 (resume-JD matching + ATS scoring) will be its first
real consumer.

**B. Job Description feature** (LLM-free, plumbing only) — paste text or
give a URL; backend fetches+extracts text server-side on the URL path.
Multiple JDs per user, saved as a list (not replace-on-save like the
resume). No structured extraction — just save/list/view/delete raw text,
same ownership/CSRF/envelope conventions as every other route.

Out of scope for this spec (later specs): JD structured analysis,
resume-JD matching, ATS scoring — all deferred to Spec 3. Also out of
scope: edit-in-place for saved JDs, admin visibility into JDs,
rate-limiting the fetch endpoint beyond the existing global limits.

## 2. `LLMProvider` Abstraction

```python
# backend/app/core/llm_provider.py
class LLMProvider(ABC):
    @abstractmethod
    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        """Returns the model's text response."""
        raise NotImplementedError


class AnthropicProvider(LLMProvider):
    def __init__(self, api_key: str, model: str):
        self._client = anthropic.AsyncAnthropic(api_key=api_key)
        self._model = model

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        response = await self._client.messages.create(
            model=self._model, max_tokens=max_tokens,
            system=system, messages=[{"role": "user", "content": user}],
        )
        return response.content[0].text


def get_llm_provider() -> LLMProvider: ...  # FastAPI dependency, same pattern as get_storage
```

One method only — `complete()`. Not building JSON-mode/structured-output
helpers yet since nothing consumes them this spec; Spec 3/4 extends this
when they have a real need (YAGNI, matches how `StorageProvider` started
minimal in Spec 1).

**Config** (`app/config.py`): add `ANTHROPIC_API_KEY: str | None = None`
and `ANTHROPIC_MODEL: str = "claude-haiku-4-5-20251001"` (haiku — cheapest
tier, fine for a plumbing-proof call).

**Dependency**: `anthropic` (official SDK) added to `requirements.txt`.

**Test**: `backend/tests/test_llm_provider.py` — one test,
`@pytest.mark.skipif(not settings.ANTHROPIC_API_KEY, reason="no API key configured")`,
makes a real call with a trivial prompt, asserts a non-empty response. No
mocked-provider test double built yet — nothing consumes the interface
this spec, so a fake would be unused scaffolding.

## 3. JobDescription Model + API

```python
class JobDescription(Base):
    __tablename__ = "job_descriptions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)  # one-to-many, not unique
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False)   # "pasted" | "url"
    source_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
```

`User.job_descriptions: Mapped[list["JobDescription"]]` relationship,
`cascade="all, delete-orphan"`. Migration `0003_job_descriptions`.

**Routes** (`/api/job-descriptions`):

- `POST /` (CSRF) — body is exactly one of `text` or `url` (+ optional
  `title`). URL path: server-side fetch (`httpx`, ~10s timeout) + text
  extraction (BeautifulSoup, strip script/style/nav boilerplate), page
  `<title>` as the default label. Text path: title defaults to the first
  ~60 chars if not given. Either path: `raw_text` capped at 50,000 chars —
  reject oversized with 400 (mirrors the resume's 5MB discipline).
- `GET /` — list, ownership-filtered via `current_user.job_descriptions`,
  summary fields only (id/title/source/created_at) — not the full text,
  keeps the list payload light.
- `GET /{id}` — detail, ownership-checked (never a bare client-supplied id
  lookup), full `raw_text`.
- `DELETE /{id}` (CSRF) — ownership-checked.

No PUT/edit — re-save as a new entry or delete.

**SSRF safeguard (required, not optional)**: the URL fetch is
server-side-fetches-attacker-choosable-URL shaped. Before fetching:
- Reject non-`http(s)` schemes.
- Resolve the hostname and reject if any resolved IP is private, loopback,
  link-local, or otherwise non-public (blocks `http://localhost`,
  `http://169.254.169.254` cloud-metadata-style targets, and DNS-rebinding
  attempts where a public hostname resolves to a private IP at
  request-time — resolve-then-check, not just a hostname-string check).
- Cap redirects (e.g. max 3) and re-validate the final resolved IP after
  redirects, not just the original URL.
- Cap response size read (stop reading past ~2MB even before the 50k-char
  text cap, so a slow/huge response can't be used to hold a connection or
  exhaust memory).

## 4. Frontend

**Types** (append to `lib/types.ts`):
```typescript
export type JobDescriptionSummary = { id: string; title: string; source: "pasted" | "url"; created_at: string };
export type JobDescription = JobDescriptionSummary & { source_url: string | null; raw_text: string };
```

**Proxy routes**: `POST /api/job-descriptions` (csrf),
`GET /api/job-descriptions` (list), `GET /api/job-descriptions/[id]`
(detail), `DELETE /api/job-descriptions/[id]` (csrf) — same
`proxyToBackend`/`serverGet` patterns as the resume routes.

**Pages**:
- `/job-descriptions` — server component, lists saved JDs as cards
  (title/source/date) + a form to add one (paste-or-URL toggle, client
  component).
- `/job-descriptions/[id]` — server component, shows the full raw text +
  a delete button.

**Delete UX**: single-click delete, no two-step confirm — unlike the
resume (one precious document, load-bearing for everything downstream) a
JD list entry is closer to a bookmark; re-adding a deleted one is a
paste/fetch away.

**Sidebar**: the implementation plan verifies the current nav item shape
at task time (read the file first, same discipline as Spec 1 Task 13)
rather than assuming its shape here — either an existing disabled
placeholder gets enabled, or a new item is added, following whatever
convention the post-redesign `Sidebar.tsx` currently uses.

## 5. Testing & Out of Scope

Backend: TDD per route (ownership, CSRF, mutual-exclusivity validation,
size cap, SSRF blocklist) + the one skip-if-no-key LLM integration test.
Frontend: unit tests for any pure helpers (URL-vs-text branching logic),
no test for the LLM path (nothing frontend touches it yet).

Out of scope (Spec 3/4): structured JD analysis, resume-JD matching/ATS
scoring, edit-in-place for saved JDs, admin visibility into JDs,
rate-limiting the fetch endpoint beyond the existing global limits.
