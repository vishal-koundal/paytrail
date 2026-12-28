# Session history

| File | What it covers |
|---|---|
| [01-build-conversation.md](01-build-conversation.md) | The architecture, the build, and the provider failures that led to Gemini (edited key parts) |
| [02-review-and-fixes.md](02-review-and-fixes.md) | A review of the whole codebase and the seven bugs fixed after it |

Each file starts with how it was made and what was left out.

## Where to look
- **Architecture decision:** `01`, "Architecture". The pipeline stages, and the trust layer around the model.
- **A bug found by review, not by tests:** `01`, "Build". A `failed` upload could never be retried.
- **A wrong AI assumption, found by real use:** `01`, "Real failures". Both fallback models shared one free quota, so
  they failed together.
- **A refactor:** `01`, "Adding a second provider". The prompt and parser moved into one shared module.
- **Tricky bugs:** `02`, for example one Hindi merchant correction changing the category of every merchant.
