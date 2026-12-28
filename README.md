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

# Option A: Claude (Anthropic API)
export ANTHROPIC_API_KEY=sk-ant-...
# Option B: Google Gemini (free tier available): key from https://aistudio.google.com
export GEMINI_API_KEY=...
# Option C: OpenRouter, works with free models
export OPENROUTER_API_KEY=sk-or-...

uvicorn app.main:app --reload            # open http://localhost:8000
pytest -q                                # tests use mocks, no API key needed
```
With no key set, uploads stay "pending" and are never lost; add a key and upload again to retry.

| Variable | Default | Meaning |
|---|---|---|
| `PAYTRAIL_PROVIDER` | auto | `claude`, `gemini` or `openrouter`. Auto picks the first provider with a key, in that order |
| `PAYTRAIL_MODEL` | `claude-sonnet-5-5` | Claude model |
| `PAYTRAIL_OPENROUTER_MODEL` | `google/gemma-4-31b-it:free,google/gemma-4-26b-a4b-it:free` | Comma-separated OpenRouter model ids, tried in order. A rate-limited or failing model falls through to the next; after a full failed pass it waits and tries the list once more |
| `PAYTRAIL_GEMINI_MODEL` | `gemini-3.5-flash-lite,gemini-3.1-flash-lite` | Comma-separated Gemini model ids, tried in order with the same fallback behaviour |
| `PAYTRAIL_DB` | `sqlite:///paytrail.db` | Database URL |

**Privacy note:** screenshots contain payment details. Google's Gemini free tier may use submitted content to
improve its products, and free OpenRouter models may be logged or trained on by their providers. Check the
policy first, and crop or redact UPI IDs and names before uploading real data.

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
- Free OpenRouter models are shared, rate limited (reportedly 50 requests/day without purchased credits) and can be down; expect `pending` uploads and more review items than with a strong paid model.
- Cross-app dedupe is a heuristic (same amount and merchant within 5 minutes, different app).
- Single user, no authentication, INR only, SQLite.
