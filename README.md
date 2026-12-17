# PayTrail

Turn UPI payment screenshots into one clean, deduplicated, categorized expense ledger.

## Why
I spread payments across several UPI apps, and no single app shows my full spending. PayTrail takes screenshots, extracts the data with confidence scores, merges duplicates, and asks me only about the things it is unsure of.

## Key ideas
- **Trust layer:** per-field confidence, a human review queue, and validation of all LLM output.
- **Dedupe across apps:** the same payment seen in two apps is stored once.
- **Learns from corrections:** fixing a category once creates a rule for next time.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design and [AI_USAGE.md](AI_USAGE.md) for how AI was used.

## Status
Scaffolding. Implementation in progress.

## Run
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
pytest -q
```
