# Resume Changer backend

The API and background worker. The contract with the frontend is in [docs/project-guide.md](../docs/project-guide.md).

## Start it

You need [uv](https://docs.astral.sh/uv/), Python 3.12, an installed PostgreSQL 15 or newer, and LaTeX (MiKTeX or TeX Live) for PDFs.

```bash
cd backend
uv sync
uv run python -m scripts.dev_db start        # a private PostgreSQL on port 55440
uv run alembic upgrade head                  # create or update the tables
uv run uvicorn app.main:build --factory --port 8000
```

Then open <http://localhost:8000/docs>. No settings are needed. To change some, copy `.env.example` to `.env`.

Without a key, the app uses a stand-in AI made of simple rules. It is enough to build the UI against. For real results set `RC_AI_PROVIDER=anthropic` and `RC_ANTHROPIC_API_KEY`.

Sign-up mails are printed in the log, with their links.

| Optional program | What it adds |
|---|---|
| LibreOffice | PDFs that keep the user's own Word design, PDF views of uploaded Word files, and old `.doc` uploads. Without it, those PDFs use a template and say so |
| LaTeX | PDFs from templates. Without it, only Word downloads are offered |

## For the frontend

```bash
uv run python -m scripts.create_test_user tester@example.com   # an account that can sign in at once
uv run python -m scripts.export_openapi                        # save the API description after changing an endpoint
```

Test accounts cannot be made in production. The API description is saved in `docs/openapi.json`, and a test fails if it is out of date.

## Tests

```bash
uv run python -m scripts.dev_db start
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

The tests use a real database (`resume_changer_test`, which they empty), real LaTeX, real Word files, and the real Anthropic SDK against a local stand-in server. Set `TEST_DATABASE_URL` to use another database. Run one test session at a time, because they share it.

## Where things are

| Folder or file | What is there |
|---|---|
| `app/api/` | Endpoints, one file per area |
| `app/models.py` | Database tables |
| `app/content/` | The resume data shape and its inline marks |
| `app/accounts.py` | Sign-up, sign-in, sessions, monthly limits |
| `app/resumes.py` | Working copy and versions |
| `app/importing.py` | Checking what the AI read from an upload |
| `app/tailoring.py` | Checking and applying suggestions |
| `app/facts.py` | Rules that spot facts the user never wrote |
| `app/making.py` | Making PDF and Word files, once per distinct content |
| `app/documents/` | Reading and editing Word, reading PDF and LaTeX, upload safety |
| `app/latex/` | Escaping, templates and running LaTeX |
| `app/ai/` | The AI interface, the Claude client, prompts, and the stand-in |
| `app/tasks/` | The job queue, the worker, and what each job does |
| `app/builtin_templates/` | One folder per template |

## Adding a template

1. Make a folder in `app/builtin_templates/` with `meta.json` and `template.tex`. Check the license first and record it in `meta.json`.
2. Run `uv run python -m scripts.build_template_previews`.
3. Run `uv run pytest tests/test_latex.py`. Every template goes through the same checks.

## Changing the database

```bash
uv run alembic revision --autogenerate -m "what changed"
uv run alembic upgrade head
```

Read the generated file before you run it.

## Before real users

- Run the worker by itself: set `RC_RUN_WORKER_IN_API=false` and start `python -m app.tasks.worker`.
- Run LibreOffice where it has no network and no secrets, then set `RC_CONVERTER_IS_ISOLATED=true`. It opens files that strangers upload, so production leaves it off until you do.
- Set `RC_ENV=production`. The app then refuses to start with the stand-in AI, without https, or without real mail.
- Behind a proxy, start uvicorn with `--proxy-headers --forwarded-allow-ips <proxy address>`. Otherwise everyone shares one address and one login limit.
- `RC_STORAGE_DIR` must be on a disk that is backed up and shared by the API and the worker.
