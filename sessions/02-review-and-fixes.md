# Codebase review and bug fixes (Claude Code, `claude-opus-5-6`, 28 December 2026)

Rendered from the local Claude Code session log. Messages are unedited. Tool calls are listed by their
description; their output, the model's internal reasoning and app housekeeping calls are left out.
It stops where the session moved on to checking the submission. Just after that point the last fix was confirmed
in a browser and committed. Private links are redacted and file links
are adjusted to work from this folder.


## Vishal

> hey please review the codebase

- `Bash`: List tracked files with sizes and recent history
- `Bash`: Read the core pipeline and API modules
- `Bash`: Read the extractors and dashboard page
- `Bash`: Read the docs, config and tests
- `Read`: saved tool output
- `Read`: saved tool output
- `Read`: saved tool output

**Claude:** The core is read. Next I'll run the tests against an in-memory DB, so your `paytrail.db` isn't touched, and try to reproduce the bugs I suspect.

- `Bash`: Run the test suite and a scratch script reproducing suspected bugs
- `tabs_context`: 

**Claude:** Almost everything reproduced. Two checks left: what causes the 500 during a slow upload, and whether a merchant name containing quotes can break out of the review form.

- `Bash`: Get the lock error detail and start a temporary local test server
- `Bash`: Check recent commits, LLM categorizer wiring, and history for leaked keys
- `preview_start`: http://localhost:8791/
- `javascript_tool`: javascript_exec
- `Bash`: Show the full lock error and confirm the repo is unchanged
- `Bash`: Stop my temporary test server and check the project is unchanged
- `tabs_close`: 

**Claude:** The structure is good: the pipeline stages are cleanly separated, failures are recorded, and all 86 tests pass. But the trust layer has holes, and I reproduced every bug below. I changed no project files and didn't test the live Claude, Gemini or OpenRouter APIs.

## Fix first
1. **Recent payments are rejected as "in the future".** Screenshots show Indian time, but [validate.py:29](../app/validate.py) compares them with UTC. Anything from about the last 5h25m goes to review, and saving it there fails with the same error.
2. **Correcting one Hindi merchant name can recategorize everything.** [normalize_merchant](../app/dedupe.py) strips all non-Latin letters, so the learned rule is an empty pattern that matches every merchant. After I set `रमेश चाय` to Health, Swiggy became Health too. Different Hindi-named merchants can also be merged as duplicates.
3. **Different payments can be merged, losing one.** [dedupe.py:39](../app/dedupe.py) trusts a matching reference ID regardless of its confidence or the amount. A ₹9,000 payment with 0.05 reference confidence disappeared into a ₹250 one.
4. **Pending payments count as spending.** [validate.py:59](../app/validate.py) only blocks `failed`.
5. **A merchant name can run script in the review form.** `esc()` in [index.html:114](../app/static/index.html) doesn't escape quotes, so text from a screenshot can inject code. Harmless names break too: `Cafe "Blue"` becomes `Cafe`, and saving would store that.
6. **Slow uploads lock the database.** [pipeline.py:62](../app/pipeline.py) starts a write before the model call, so dismissing a review item during a slow upload returned a 500 (`database is locked`).
7. **Some review items can't be saved.** If the status is unreadable or misread as `failed`, [Correction](../app/review.py) has no status field to fix it, leaving only Discard.

## Fix next
- **Valid model replies fail:** `"1,250.00"` as an amount or a numeric reference ID rejects the whole extraction. Normalize both before the schema check.
- **Rules match inside words:** `ola` puts "Motorola Store" and "Coca Cola Depot" under Transport.
- **`NaN` as a review amount returns a 500** instead of a 422 ([review.py:44](../app/review.py)).
- **Saving a review isn't atomic:** the transaction is committed before the item is marked resolved, so a crash in between could leave both.
- **Reviewers can't see the screenshot:** images aren't stored, yet saving raises every field to confidence 1.0. "Never lost" in the README also overstates it, since a retry needs the original file.
- **Wrong categories can't be fixed in the dashboard:** only `Uncategorized` rows get a dropdown, though the API supports any row.

## Docs and tests
- The LLM category fallback is documented, but [main.py](../app/main.py) never passes one in.
- `AI_USAGE.md` says 48 tests; there are now 86. Its TODOs and the raw session exports are still outstanding.
- Importing `app.main` in tests opens the real `paytrail.db`, because the app is created at import time.
- [test_dedupe_categorize.py:46](../tests/test_dedupe_categorize.py) expects a merge even when amounts differ, so fixing bug 3 means changing that test.

I'd fix the first seven as small commits, each with a regression test, starting with the timezone bug because it affects everyday use.


## Vishal

> Fix those seven

- `Bash`: Create a branch and commit the timezone, pending and status fixes with tests

**Claude:** The edits went in, but the tests didn't run: zsh treated my test command as a single word. I'll test each of those three commits now, before building on them.

- `Bash`: Run the test suite against each of the three commits in scratch copies

**Claude:** All three pass. Now the merchant names and reference merging.

- `Bash`: Fix merchant normalization and reference-id merging, testing before each commit

**Claude:** Now the database lock. Committing before the model call also removes the lock that kept two simultaneous uploads of the same image apart, so I'm adding a claim step to keep that idempotent.

- `Bash`: Fix the lock and escaping, update docs, run tests, and start a temporary test server
- `preview_start`: http://localhost:8791/
