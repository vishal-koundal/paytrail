# PayTrail Architecture

## Problem
Spending is scattered across multiple UPI apps. Each app shows only its own history, so there is no single view of where money goes. Exports are limited or unavailable, but screenshots are always possible.

## Goal
Upload payment screenshots and get a single, accurate, deduplicated, categorized ledger, with clear handling of uncertain data.

## Pipeline
```
Upload -> Ingest -> Extract -> Validate -> Dedupe -> Categorize -> Store -> Dashboard
                                  |           |                       ^
                                  v           v                       |
                              Review queue <-------- user corrections (learned rules)
```

### Components
| Stage | Responsibility |
|---|---|
| Ingest | Accept images, compute content hash, reject exact re-uploads |
| Extract | Vision LLM returns structured fields (amount, date/time, merchant, status, app, reference id) with per-field confidence |
| Validate | Schema check, sanity rules (amount > 0, date not in the future in Indian time, payment succeeded), confidence threshold |
| Dedupe | Match by a confidently read reference id with the same amount, else by (amount, merchant, time window) across apps. Same reference with a different amount goes to review |
| Categorize | Rules first (merchant -> category), with an LLM fallback flagged as `source=llm`. The suggestion is read together with the screenshot and used only when no rule matches |
| Store | SQLite: transactions, uploads, review items, rules |
| Review queue | Low-confidence or conflicting items wait for a one-click human fix |
| Learning | A correction creates or updates a merchant rule |

### Data model (initial)
- `uploads(id, content_hash, filename, status, created_at)`
- `transactions(id, upload_id, amount, currency, occurred_at, merchant, category, category_source, app, reference_id, status, confidence)`
- `review_items(id, upload_id, reason, payload_json, resolved)`
- `rules(id, merchant_pattern, category, created_from_correction)`

## Key tradeoffs
| Decision | Chosen | Alternative | Why |
|---|---|---|---|
| Extraction | Vision LLM | Classic OCR + regex | App layouts vary and change; LLM is more robust, OCR is cheaper. Keep an interface to swap. |
| Categorization | Rules first, LLM fallback | LLM only | Cheaper, deterministic, explainable, and improves from corrections |
| Storage | SQLite | Postgres | Zero setup for a single-user tool; schema is portable |
| Uncertainty | Review queue | Auto-accept best guess | Wrong money data is worse than a missing row |

## Failure modes
| Failure | Behavior |
|---|---|
| Blurry or cropped screenshot | Low confidence -> review queue with the reason |
| LLM returns invalid JSON or wrong schema | Reject, store failed item, allow retry |
| Wrong amount extracted | Sanity checks plus confidence; user can correct in review |
| Same payment in two apps | Dedupe merges, keeps both source references |
| Duplicate upload | Content hash makes it idempotent |
| LLM API down or rate limited | Retry with backoff, then mark the upload `pending` |
| Unknown merchant | Category `Uncategorized`, queued for the user's one-time label |

## Out of scope (for now)
Bank account linking, multi-user auth, mobile app, non-UPI payment types.
