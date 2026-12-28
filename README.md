# PayTrail

Turn UPI payment screenshots into one clean, deduplicated, categorized expense ledger.

## The problem
I spread payments across several UPI apps, and no single app shows my full spending. Exports are limited, but a
screenshot is always possible. A model can read screenshots, but it makes mistakes, and wrong money data is worse
than a missing row.

## What I built and what I left out
Upload screenshots, and a vision model reads the amount, date, merchant, status, app and reference id. Then PayTrail:
- **Checks every reading.** Each field has a confidence score. Doubtful items wait in a review queue.
- **Counts a payment once**, even when two apps show it.
- **Learns from corrections.** Fixing a category creates a rule for next time.
- **Shows failures.** An upload that fails is listed with the reason, and can be uploaded again.

**Left out:** bank linking, accounts and login, a mobile app, currencies other than INR, and non-UPI payments.

**Main tradeoff:** uncertain items go to a person instead of being guessed. That is more work, but the totals can be
trusted. More in [Architecture](docs/ARCHITECTURE.md); settings and API in [Reference](docs/REFERENCE.md).

### Run it
Needs Python 3.11+ and one API key. Gemini has a free tier: get a key at https://aistudio.google.com.
```bash
git clone https://github.com/vishal-koundal/paytrail.git && cd paytrail
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GEMINI_API_KEY=...        # or ANTHROPIC_API_KEY, or OPENROUTER_API_KEY
uvicorn app.main:app --reload    # open http://localhost:8000
```
Run the tests with `pytest -q`; they need no key.

**Privacy:** screenshots are sent to the provider you choose. Free tiers may use them to improve their products,
so crop or redact names and UPI IDs first.

## How I used AI and how I checked its work
Claude proposed the architecture and wrote the code, tests and docs. I made the product decisions and ran it on
real screenshots. Tests alone were not enough:
- **Real use** showed that both free OpenRouter models failed together, because they share one quota. Gemini was
  added as a separate provider.
- **A later AI review** reproduced seven bugs while every test passed. In one, correcting a single Hindi merchant
  name changed the category of every merchant. All seven are fixed.

Full record: [AI_USAGE.md](AI_USAGE.md). Conversations: [sessions/](sessions/README.md).

## What is broken and what I would do next
1. **"Seen in" is wrong for bank apps.** Only GPay, PhonePe and Paytm are recognized.
2. **Categories are sometimes wrong.** Rules match inside words, so `ola` matches "Motorola". The dashboard can only
   change a category that is still `Uncategorized`.
3. **Some valid readings fail,** such as an amount written `1,250.00`.
4. **Reviewers cannot see the screenshot,** because images are not stored.
5. **Accuracy is not measured.** I would build a labelled set of screenshots and tune the prompt and threshold on it.
