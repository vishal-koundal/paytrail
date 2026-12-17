# PayTrail: project context for AI assistants

## What this project is
PayTrail turns UPI payment screenshots (GPay, PhonePe, Paytm) into one clean, deduplicated, categorized expense ledger. The core idea is a **trust layer**: every extracted field carries a confidence score, low-confidence items go to a human review queue, and user corrections teach the categorization rules.

## Language
- All code, comments, UI text, docs, commit messages and generated summaries are in **English only**.

## Stack
- Backend: Python 3.11+, FastAPI, SQLite (via SQLAlchemy), Pydantic for schemas.
- Extraction: vision-capable LLM behind an `Extractor` interface (swappable, mockable).
- Frontend: small web UI (served by FastAPI or a minimal React/Streamlit app).
- Tests: pytest.

## Architecture rules (do not violate)
1. **Pipeline stages are separate modules**: ingest -> extract -> validate -> dedupe -> categorize -> store. No stage reaches into another's internals.
2. **LLM output is untrusted.** Always parse into a Pydantic schema and run validation before storing. Never write raw model output to the database.
3. **Every extracted field has a confidence value.** Items below the threshold go to `needs_review`, never silently into the ledger.
4. **Rules before LLM** for categorization. The LLM is a fallback, and its results are marked as such.
5. **Idempotency.** Re-uploading the same screenshot must not create duplicate transactions (content hash + dedupe logic).
6. **Failures are explicit.** Return typed errors and store failed items with a reason; never swallow exceptions.
7. **No secrets in the repo.** API keys come from environment variables; `.env` is gitignored.

## Workflow expectations
- Small, focused commits. Do not squash or rewrite history.
- Add the AI co-author trailer to commits that were substantially AI-written.
- Write or update tests with each behavior change, especially for dedupe, validation and parsing.
- When AI output is wrong, or a decision is made, note it in `AI_USAGE.md` (keep it honest).
- Save notable prompts/sessions into `sessions/`.

## Commands
- Run API: `uvicorn app.main:app --reload`
- Run tests: `pytest -q`
