# PayTrail

Turn UPI payment screenshots into one clean, deduplicated, categorized expense ledger.

## Why
I spread payments across several UPI apps, and no single app shows my full spending. PayTrail takes
screenshots, extracts the data with confidence scores, merges duplicates, and asks me only about the
things it is unsure of.

## Key ideas
- **Trust layer:** per-field confidence, a human review queue, and validation of all LLM output.
- **Dedupe across apps:** the same payment seen in two apps is stored once.
- **Learns from corrections:** fixing a category once creates a rule for next time.
- **Fails loudly:** every upload ends as accepted, merged, needs review, pending (retry) or failed, with a reason.

Design: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). How AI was used: [AI_USAGE.md](AI_USAGE.md).

## Run
```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...      # without it, uploads stay "pending" and are never lost
uvicorn app.main:app --reload            # open http://localhost:8000
pytest -q                                # tests use a mock extractor, no API key needed
```
Optional: `PAYTRAIL_MODEL` (default `claude-sonnet-5-5`), `PAYTRAIL_DB` (default `sqlite:///paytrail.db`).

## API
| Method | Path | Purpose |
|---|---|---|
| POST | `/api/uploads` | Upload one or more screenshots |
| GET | `/api/transactions` | The ledger |
| PATCH | `/api/transactions/{id}/category` | Recategorize and teach a rule |
| GET | `/api/review` | Items waiting for review |
| POST | `/api/review/{id}/resolve` | Fix an item and add it to the ledger |
| POST | `/api/review/{id}/dismiss` | Discard an item for good |
| GET | `/api/pending` | Uploads that are pending (API outage) or failed |
| GET | `/api/summary` | Totals by category |

## Known limitations
- Extraction quality on real screenshots is not yet measured; the prompt and thresholds are untuned.
- Cross-app dedupe is a heuristic (same amount and merchant within 5 minutes, different app).
- Single user, no authentication, INR only, SQLite.
