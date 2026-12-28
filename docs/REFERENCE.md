# Reference

## Settings
| Variable | Default | Meaning |
|---|---|---|
| `PAYTRAIL_PROVIDER` | auto | `claude`, `gemini` or `openrouter`. Auto picks the first provider with a key, in that order |
| `PAYTRAIL_MODEL` | `claude-sonnet-5-5` | Claude model |
| `PAYTRAIL_OPENROUTER_MODEL` | `google/gemma-4-31b-it:free,google/gemma-4-26b-a4b-it:free` | Comma-separated OpenRouter model ids, tried in order. A rate-limited or failing model falls through to the next; after a full failed pass it waits and tries the list once more |
| `PAYTRAIL_GEMINI_MODEL` | `gemini-3.5-flash-lite,gemini-3.1-flash-lite` | Comma-separated Gemini model ids, tried in order with the same fallback behaviour |
| `PAYTRAIL_DB` | `sqlite:///paytrail.db` | Database URL |

The provider is chosen when the app starts, so restart it after changing a key.

## API
| Method | Path | Purpose |
|---|---|---|
| POST | `/api/uploads` | Upload one or more screenshots |
| GET | `/api/transactions` | The ledger |
| PATCH | `/api/transactions/{id}/category` | Recategorize and teach a rule |
| PATCH | `/api/transactions/{id}/app` | Correct the app a payment was seen in |
| GET | `/api/review` | Items waiting for review |
| POST | `/api/review/{id}/resolve` | Fix an item and add it to the ledger |
| POST | `/api/review/{id}/dismiss` | Discard an item for good |
| GET | `/api/pending` | Uploads that are pending (API outage) or failed |
| GET | `/api/summary` | Totals by category |
