# Keeper / Docket — Shared Core (`src/core/`)

Stack-neutral contracts shared by both Keeper implementations (`src/keeper-portable` and `src/stack-azure`) per [ADR-001](../../docs/02-architecture/ADR-001-two-stack.md).

## Contents

- **`prompts/extract_commitments.v1.md`** — Versioned system prompt for commitment extraction (`INT-001`), anchored to `meeting_date`, using Docket's `Adhoc`/`Recurring` topic types and `1` (Critical)–`5` (Minimal) priority scale.
- **`prompts/extract_commitments.v1.schema.json`** — Strict JSON Schema for extracted commitments.
- **`prompts/whats_new.v1.schema.json`** — Strict JSON Schema for the deterministic "What's New" personal briefing payload (`INT-002`).
- **`evals/fixtures/`** — Labeled transcript fixtures (`bridge_meeting_1`, `bridge_meeting_2`, `date_and_role_edge_cases`).
- **`evals/run_evals.py`** — Multi-stack extraction eval runner.

## Running Evals

```bash
# Dry-run fixture check (no LLM calls)
python src/core/evals/run_evals.py --dry-run

# Portable stack (direct Anthropic Claude call via keeper-portable)
src/keeper-portable/.venv/Scripts/python.exe src/core/evals/run_evals.py --target portable

# Any stack over HTTP (e.g., stack-azure on :3002 or keeper-portable on :3000)
python src/core/evals/run_evals.py --target http --url http://localhost:3002
```
