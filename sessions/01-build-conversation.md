# Architecture and build (Claude, 17 to 28 December 2026)

Key parts of the build conversation, edited for length and clarity, so not word for word. `[...]` marks cuts inside a
message. Choosing the project idea, account and repository setup, run instructions and submission preparation are left out.

## Architecture

**Claude (17 Dec):** This has real system thinking, not just a script. There are several components: ingestion,
extraction, dedupe, categorization, storage and UI. [...] The failure modes are concrete: a blurry screenshot, a wrong
amount, the same payment appearing in two apps. [...]

"The LLM extracted an amount" is not enough. Add a trust layer:
- A confidence score for every extracted field.
- A human review queue for low confidence, where you can fix an item in one click.
- Rules learned from your corrections: mark Zomato as Food once, and it is automatic from then on.
- Dedupe logic: use the same amount, time window and merchant to detect one payment in two apps.
- Checks: validate the LLM output against a schema, and sanity-check the amount.

Rough stack: a Python (FastAPI) backend with SQLite or Postgres, a vision-capable LLM for extraction, rules-first
categorization, a simple dashboard, and tests for the dedupe and parsing logic. [...]

**Claude (17 Dec):** [...] What is set up:
- `CLAUDE.md`: project context and architecture rules, such as LLM output is untrusted, confidence on every field,
  and rules first with the LLM after.
- `docs/ARCHITECTURE.md`: pipeline, data model, tradeoffs table and failure modes. [...]

The next step is to start the build, in this order:
1. Data models and database.
2. The extractor interface with a mock, so tests can run without an API key.
3. Validation, dedupe and categorization, with tests.
4. API endpoints, review queue and dashboard.

Which vision LLM should extraction use (Claude API, Gemini or OpenAI)? [...]

**Vishal (17 Dec):** Use a real model. I will arrange the API key.

**Claude (17 Dec):** OK, we will use a real model. You have not chosen one yet, so I will use Claude (vision). It will
sit behind the `Extractor` interface, so switching to Gemini or OpenAI later is easy. The API key will come from the
`ANTHROPIC_API_KEY` environment variable, and tests will run on the mock. [...]

## Build, and flaws the tests did not catch

**Claude (18 Dec):** [...] A small cleanup: a useless `if ...: return` was left at the end of `merge_seen_in`. I will
remove it and commit, then build the pipeline. [...]

48 tests pass and the dashboard renders correctly with seeded data. But the real Claude extractor has only been
tested with a fake client, not on real screenshots.

What is built:
- **Upload:** the model extracts fields from a screenshot, each with a confidence score.
- **Validation:** cases like a negative amount, a future date or a failed payment are stopped. Low-confidence items go
  to the review queue, not the ledger.
- **Dedupe:** uploading the same image again does not call the model again. The same payment in two apps is counted once.
- **Categories:** rules first, and your correction becomes a new rule.
- **Failures:** if the API is down the upload stays `pending`; bad model output becomes `failed`; both can be retried by
  uploading again.

Two real flaws found on review, which the tests did not catch:
- A `failed` upload could never be retried. Now it can.
- The dashboard had no way to fix `Uncategorized` rows. Now there is a dropdown, and it learns the rule. [...]

## Adding a second provider

**Vishal (24 Dec):** Can this work with something free? Like if I use an OpenRouter key?

**Claude (24 Dec):** Yes, OpenRouter can work. It offers an OpenAI-style API and has some free vision models. [...]
The prompt and parsing should be shared by both providers, otherwise there will be separate copies in two places. I
will move them into `common.py` first. [...]

The real OpenRouter API has not been tested yet, only mock HTTP responses. [...]
- **Quality can vary each time.** With a random model the amount may be read correctly once and wrongly the next time.
  That is why the review queue matters more here. [...]
- **There can be rate limits.** The upload then stays `pending`. [...]
- **Privacy.** Providers of free models may log prompts or use them for training. [...]

**Vishal (24 Dec):** OK, keep both options, OpenRouter and Anthropic.

## Real failures, and the switch to Gemini

**Vishal (28 Dec):** `1 pending. OpenRouter returned HTTP 503: {"error":{"message":"Provider returned error","code":503,"metadata":{"raw":"{\"error\":{\"message\":\"content safety screening is temporarily unavailable\"}}","provider_name":"Nvidia" [...]`

**Claude (28 Dec):** This is not a mistake in your setup, and the app did what it should. OpenRouter's random free
router picked an Nvidia model this time, and its provider returned HTTP 503. [...] The app marked the upload
`pending`, so it was not lost. [...]

*The second attempt returned the same error. Claude then suggested a specific model, `google/gemma-4-31b-it:free`.*

**Vishal (28 Dec):** `1 pending. OpenRouter returned HTTP 429: {"error":{"message":"Provider returned error","code":429,"metadata":{"raw":"google/gemma-4-31b-it:free is temporarily rate-limited upstream. [...]`

**Claude (28 Dec):** This 429 means Google's free Gemma model is currently rate limited across all free users. [...] I am
adding automatic fallback and retry to the extractor: if one model fails it tries the next, and if both fail it
waits a little and tries again. [...] With a wrong key or no credits you get a clear error straight away, with no
pointless retries. [...]

**Vishal (28 Dec):** `1 pending. OpenRouter failed on every model (google/gemma-4-31b-it:free: HTTP 429 [...]; google/gemma-4-26b-a4b-it:free: HTTP 429 [...])`
Can I get an Anthropic key for free anywhere?

**Claude (28 Dec):** An Anthropic API key is not free. [...] I also have to admit that my fallback list was built with a
weakness: both Gemma models run on the same free Google AI Studio capacity. When one is rate limited, so is the
other. So the fallback did not help here. [...]

Google Gemini's own free API key (my suggestion): [...] it has vision, and runs on its own limits, separate from
OpenRouter's shared pool. [...] I can add a `GeminiExtractor` on the same interface, so the rest of the code does not
change. [...]

**Claude (28 Dec):** [...] After the refactor, OpenRouter's 17 tests pass. Now the Gemini extractor, on the same shared
logic. [...] 86 tests pass. [...] The Gemini code has so far only been tested with mock HTTP responses, not on the live
service. [...]

**Vishal (28 Dec):** Yes, it worked. [...]
