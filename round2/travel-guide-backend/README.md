# AI Travel Guide: Backend

Upload a photo of a tourist attraction. A vision-language model guesses the place, Google Places verifies it,
and an LLM writes the guide (history, architecture, significance, visitor info, 4 to 5 facts). Users can then
chat with an AI guide that knows about that place.

Built with **FastAPI** (the API) and **Django** (models, migrations, admin panel, OTP/subscription logic).
The system design (Round 1) is in [`docs/system-design/`](docs/system-design).

## System design

| | |
|---|---|
| Backend architecture | ![architecture](docs/system-design/1_backend_architecture.png) |
| AI pipeline | ![pipeline](docs/system-design/2_ai_pipeline.png) |
| API flow + endpoints | ![api](docs/system-design/3_api_flow.png) |
| Database schema | ![schema](docs/system-design/4_database_schema.png) |

Editable sources: [`docs/system-design/source/`](docs/system-design/source) (draw.io).

## How Django and FastAPI work together

- **Django** owns the data: models, migrations, the admin panel (`/admin`, port 8001), and the OTP and billing logic.
- **FastAPI** is the public API. `api/main.py` calls `django.setup()` and uses the Django ORM directly, so there is one set of models and one database.
- Photo identification is slow, so `POST /places/identify` returns **202 + job_id** immediately and a worker does the AI work. The app polls `GET /jobs/{id}`.

```
api/            FastAPI app: routers, schemas, auth dependency
apps/           Django apps: users, places, chat, billing (models, admin, migrations)
services/       Business logic: OTP, AI client, Google Places, pipeline, storage, payments
config/         Django settings + Celery app
tests/          pytest suite
postman/        Postman collection + sample photos
docs/           System design PNGs and draw.io sources
```

## Quick start (no Docker, no API keys)

Needs Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # optional, defaults work
python manage.py migrate
uvicorn api.main:app --reload                          # API  -> http://localhost:8000/docs
```

Optional Django admin (separate terminal): `python manage.py createsuperuser`, then
`python manage.py runserver 8001` and open http://localhost:8001/admin.

By default the app runs in **mock mode**: a fake AI model and fake Google Places, login codes printed to the console,
photos stored on local disk, and jobs run in a FastAPI background task. The whole flow works with zero setup.

## Run the full stack with Docker

Starts PostgreSQL, Redis, the API, a **Celery worker**, and the Django admin, matching the system design.

```bash
cp .env.example .env
docker compose up --build
```

API on http://localhost:8000/docs, admin on http://localhost:8001/admin.

## Postman

Import `postman/AI_Travel_Guide.postman_collection.json`. Run the folders top to bottom: **Auth, Places, Chat, User, Billing**.

- Scripts pass `token`, `job_id`, `place_id` and `provider_ref` between requests for you.
- With `DEBUG_RETURN_OTP=true` (in `.env.example`) the OTP is returned by *Send OTP* and filled in automatically.
- *Identify place* uses `postman/sample-photo.jpg`. If Postman cannot find it, pick the file again in the request body (form-data, key `file`).
- Use `postman/low-confidence-sample.png` to see the low-confidence flow, then run *Confirm candidate*.
- *Payment webhook* signs its body with HMAC-SHA256 (`webhook_secret` variable) automatically.

The collection passes end to end against a running server (15 requests, 18 assertions).

## Endpoints

| Area | Endpoint | Notes |
|---|---|---|
| Auth | `POST /auth/send-otp` | Emails a 6-digit code; works for login and signup |
| | `POST /auth/verify-otp` | Returns a JWT; creates the user on first login |
| Places | `POST /places/identify` | Multipart `file` (+ optional `lat`, `lng`). Returns **202** + `job_id` |
| | `GET /jobs/{job_id}` | Poll: `pending`, `processing`, `needs_confirmation`, `completed`, `failed` |
| | `POST /jobs/{job_id}/confirm` | Low-confidence fallback: pick one of the top 3 candidates |
| | `GET /places/history` | The user's identified places (`limit`, `offset`) |
| | `GET /places/{id}` | Full guide for a place the user identified |
| Chat | `POST /chat/{place_id}/message` | Answer uses the place details + recent messages as context |
| | `GET /chat/{place_id}/history` | Previous messages for that place |
| User | `GET /user/profile`, `PUT /user/profile` | |
| Billing | `POST /subscription/checkout` | Plans: `pro_monthly`, `pro_yearly` |
| | `GET /subscription` | Current plan and available plans |
| | `POST /webhooks/payment` | Signed (`X-Signature`) provider webhook; activates the subscription |
| Other | `GET /health` | |

Interactive docs: `/docs`. Everything except `/auth/*`, `/webhooks/payment` and `/health` needs `Authorization: Bearer <token>`.

## The identification pipeline

1. Photo is validated (type, size, real image) and saved to storage (local disk or S3). GPS is read from EXIF, or taken from `lat`/`lng`.
2. The VLM returns up to 3 candidate names with confidence.
3. Google Places verifies each candidate (`place_id`, coordinates, address).
4. If the best match is below `CONFIDENCE_THRESHOLD` (0.6), the job becomes `needs_confirmation` and the user picks from the candidates.
5. Guide content is generated by the LLM, **unless the place is already cached** by `google_place_id`. Popular landmarks are generated once.
6. The result is saved and the job is `completed`.

Free users get `FREE_DAILY_IDENTIFICATIONS` (5) photos a day; an active subscription removes the limit.

## Using a real AI model and Google Places

**VLM / LLM**: any OpenAI-compatible server works, including vLLM, Ollama and LM Studio serving a 3B/7B vision model.

```env
AI_PROVIDER=openai
AI_BASE_URL=http://localhost:11434/v1     # Ollama example
AI_VLM_MODEL=qwen2.5vl:7b
AI_LLM_MODEL=qwen2.5vl:7b                 # can be a different text model
AI_API_KEY=                               # only if your server needs one
```

**Google Places**: set `PLACES_PROVIDER=google` and `GOOGLE_PLACES_API_KEY=...` (Places API (New), Text Search).

**Email**: set `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` and the `EMAIL_HOST*` variables.
**S3**: set `STORAGE_BACKEND=s3`, `S3_BUCKET`, and standard AWS credentials.
**Celery**: `USE_CELERY=true` and run `celery -A config worker -l info` (Docker Compose does this for you).

Mock mode details: the mock AI picks a landmark from the image bytes, so the same photo always gives the same place.
Images under 5 KB count as an unclear photo and trigger the low-confidence flow.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

20 tests cover OTP login (including lockout), the full identify, poll, details, history and chat flow, the low-confidence
fallback, per-user data isolation, upload validation, AI failure handling, the daily limit, and signed payment
webhooks. The OpenAI-compatible and Google Places clients are tested with faked HTTP responses.

## Differences from the Round 1 diagrams

Small additions made while building:

- **`otp_codes`** is keyed by `email` (not `user_id`) so signup works before a user exists. Only a hash of the code is stored, with attempt counting.
- **`identifications`** doubles as the job record (`job_id` = its id). It adds `status`, `candidates`, `selected_index`, `error`, GPS fields, and stores `image_key` (storage key) instead of a URL.
- **`places`** has separate `architecture`, `significance` and `visitor_info` columns next to `description`, `history` and `facts`.
- Extra endpoints: `POST /jobs/{id}/confirm` (the diagram's "user picks top 3" step) and `GET /subscription`.
- Payments use a **mock provider** with a Stripe-style flow (checkout, then a signed webhook). Swapping in Stripe means changing `services/payments.py`.

## Notes

- Auth is a single JWT access token (7 days, `JWT_EXPIRE_HOURS`). A refresh-token flow would be the next step.
- Set a long random `SECRET_KEY` and turn off `DEBUG` and `DEBUG_RETURN_OTP` before any real deployment.
- Django's ORM is synchronous, so FastAPI endpoints are plain `def` functions (run in a thread pool). `api/db.py` closes each thread's DB connections after a request.
