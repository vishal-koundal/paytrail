# Session history

The challenge requires prompt/session history for the key parts of the build, exported from the AI tool.

## Notes on key decisions (summaries written during the build)

### 1. Choosing the problem
Five ideas were compared (UPI screenshot expense tracker, government-form navigator, study-notes
retention agent, job-application tracker, group-chat digest). The UPI tracker was chosen because it
is a problem I have personally, demos well, and has concrete failure modes. The "trust layer"
(per-field confidence, review queue, learning from corrections) was added so it is a reliable
system rather than a thin wrapper around an LLM.

### 2. Architecture rules
LLM output is untrusted and must be schema-parsed and validated; low-confidence data never enters
the ledger silently; rules run before the LLM for categorization; uploads are idempotent on a content hash.
See `docs/ARCHITECTURE.md` and `CLAUDE.md`.

### 3. A bug found by review, not by tests
All tests passed on the first run, so the design was re-reviewed. A `failed` upload could never be
retried because its hash blocked re-processing. Fixed by making `failed` retryable and adding a final
`dismissed` status.

## Raw exports (TODO: add before submitting)
Add the exported conversation(s) here, for example `01-problem-selection.md`,
`02-pipeline-build.md`, `03-retry-bug.md`. These summaries do not replace the raw export.
