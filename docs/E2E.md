# End-to-end tests (Playwright)

The suite runs against **its own database and its own backend**, so every run starts from the same fresh demo
data and your development database is never reset.

| | Development | e2e suite |
| --- | --- | --- |
| Database | `talentpath` (`DATABASE_URL` in `backend\.env`) | `talentpath_e2e` (`E2E_DATABASE_URL`) |
| Backend | you start it on :8000 | started by the suite on :8001 |
| Frontend | `npm run dev` on :5173 | started by the suite on :5174, proxying to :8001 |
| Email | as configured in `.env` | always `console` (outbox only), whatever `.env` says |

## What happens on `npm run e2e`

`e2e/global-setup.ts`, before any test:

1. `backend\e2e_database.py` drops and re-creates the e2e database (empty). It refuses any database whose name
   does not end in `_e2e`, so it cannot touch `talentpath`.
2. `python manage.py migrate` and `python manage.py seed --reset` against it. (Your development database is
   filled separately with `python manage.py seed_demo`; see `docs/DEMO_GUIDE.md`.)
3. Starts `python manage.py runserver 127.0.0.1:8001 --noreload` with `DATABASE_URL` set to the e2e database
   (real environment variables win over `backend\.env`, so the rest of `.env` still applies: keys, DEMO_MODE).
   Login, HIRA and contact throttles are raised for the suite. The server stops when the suite ends.

`playwright.config.ts` then starts Vite on :5174 with `VITE_API_PROXY=http://localhost:8001` (never reusing
a server that might proxy to :8000) and runs the tests with **one worker** in file order. Many tests change
data (move a card, complete onboarding, approve leave or an offer), and one worker means no test races
another for the same record. Data-changing tests run once (desktop project) inside `test.describe.serial`
blocks or are guarded with a skip that only triggers on reused data; on a fresh database they all run.

## One-time setup (cmd.exe)

The e2e database lives on the same Docker Postgres as development; the suite creates it itself. You only
need Docker running and the backend's Python environment available to the frontend folder.

```bat
cd C:\Users\akhim\Downloads\talentpath
docker compose up -d db
cd frontend
npx playwright install chromium
```

The suite uses `backend\.venv\Scripts\python.exe` when it exists (it has the backend requirements), else
`python` on the PATH. To use another interpreter, set `E2E_PYTHON` to its full path.

Optional: create the database by hand to check the connection (the suite does this on every run anyway):

```bat
cd C:\Users\akhim\Downloads\talentpath\backend
python e2e_database.py postgres://talentpath:talentpath@127.0.0.1:55432/talentpath_e2e
```

## Running

```bat
cd C:\Users\akhim\Downloads\talentpath\frontend
npm run e2e
npm run e2e
```

You do not need to stop your development servers: the suite uses ports 8001 and 5174.

## Settings (all optional)

| Variable | Default | Meaning |
| --- | --- | --- |
| `E2E_DATABASE_URL` | `postgres://talentpath:talentpath@127.0.0.1:55432/talentpath_e2e` | e2e database; the name must end in `_e2e` |
| `E2E_PYTHON` | `backend\.venv\Scripts\python.exe` if present, else `python` | interpreter with the backend requirements |
| `E2E_API_PORT` | `8001` | port of the test backend |
| `E2E_WEB_PORT` | `5174` | port of the test frontend |
| `E2E_WORKERS` | `1` | more workers are faster but data-changing tests may then race |
| `E2E_BASE_URL` | `http://localhost:5174` | point the tests at another frontend (setup still runs) |

## Troubleshooting

- `recreating the empty e2e database failed`: Docker is not running (`docker compose up -d db`), or
  `E2E_DATABASE_URL` points at another Postgres.
- `No module named pypdf` (or `django`, `psycopg`): the Python used has no backend requirements. Create the venv (`python -m venv .venv` then `.venv\Scripts\pip install -r requirements.txt` in `backend`) or set `E2E_PYTHON`.
- `Port 5174 is already in use`: a previous run did not stop; close that window or `netstat -ano | findstr :5174`.
