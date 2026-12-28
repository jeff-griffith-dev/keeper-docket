# keeper-portable

Python / Flask / Slack Bolt intake and staging service for Keeper (`INT-001`, ADR-008).

## How it works
1. A transcript arrives via Slack mention/file share or `keeper-web` (`POST /proposals`).
2. Keeper extracts commitments using the shared versioned prompt (`../core/prompts/extract_commitments.v1.md`), validates JSON against the v1 schema (`src/keeper/schema.py`), and anchors relative dates to the meeting date.
3. The proposal is persisted in SQLite (`keeper-staging.db`). **Nothing is written to Docket yet.**
4. A human reviews, edits, resolves owners (`GET /users`), reconciles carried-forward Draft items, and confirms in **keeper-web** (`/app/review`).
5. On confirmation (`POST /proposals/{id}/commit`), Keeper writes to Docket through its public API only.

## Setup
```bash
cd src/keeper-portable
.venv\Scripts\activate
pip install -r requirements.txt
copy env.template .env   # fill in your values
python run.py            # http://localhost:3000
```

## Documentation
- **[SLACK.md](SLACK.md)** — `POST /slack/events` webhook setup, ngrok forwarding, required Slack scopes/events, example payloads, and troubleshooting.
- **[../../RUNNING.md](../../RUNNING.md)** — starting all three services, Scalar API docs, and `.env` setup.

## Tests & Evals
```bash
python -m unittest discover -s tests -v
python ..\core\evals\run_evals.py --dry-run
python ..\core\evals\run_evals.py --target portable   # requires ANTHROPIC_API_KEY in .env
```
