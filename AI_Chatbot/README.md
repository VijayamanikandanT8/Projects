# NEXORA AI — Beyond Conversations. Into Intelligence.

**Status: Layers 1-2 of 4 (backend + web UI).** Built and tested so far: JWT auth, conversations
(CRUD, pin, archive, search), messages with SSE streaming, regenerate, feedback, provider
abstraction (Groq / any OpenAI-compatible API), context-window management with rolling summaries,
usage tracking, API rate limiting, and 24 automated tests (no live API needed).
Layer 2 adds: landing page, login/register, and the full chat UI (sidebar with search/pin/rename/archive/delete,
streaming with stop/regenerate/retry, safe Markdown + highlighted code with copy buttons, mode & model selectors,
dark/light themes, mobile drawer, toasts, modals), verified in a real headless browser.
Not built yet: documents/RAG + file upload, dashboard, settings page/API, export, edit-prompt, password reset, full landing sections, admin analytics.

Open http://127.0.0.1:8000/ after `runserver`. The UI loads marked, DOMPurify and highlight.js from cdnjs, so it needs internet access.

## Setup
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then edit .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

## Groq (free) setup
1. Create a free key at https://console.groq.com/keys (no credit card).
2. In `.env` set `AI_API_KEY=gsk_...` (keep `AI_PROVIDER=groq`).
3. Model names change over time: check https://console.groq.com/docs/models and edit
   `AI_DEFAULT_MODEL` / `AI_AVAILABLE_MODELS` if a name is rejected.
4. The free tier has per-minute and per-day limits; hitting them returns a clear 429 with `Retry-After`.

Without a key the app runs in **mock mode**: every reply is labelled `[MOCK MODE ...]`,
`/api/health/` reports `mock_mode: true`, and no usage is recorded.

## API (errors: `{"error": {"code", "message", "details"}}`)
| Method | Path |
|---|---|
| POST | /api/auth/register/ · login/ · refresh/ · logout/ ; GET me/ |
| GET/POST | /api/conversations/ (`?q=` `?archived=true` `?pinned=true`) |
| GET/PATCH/DELETE | /api/conversations/<id>/ |
| GET/POST | /api/conversations/<id>/messages/ (`{"content": "...", "stream": true}` returns SSE) |
| POST | /api/messages/<id>/regenerate/ · feedback/ |
| GET | /api/health/ · /api/models/ |

SSE events: `user_message`, `start`, `delta`, then `done` or `error`.

## Tests
`python manage.py test` uses a fake provider and never calls a paid API.
