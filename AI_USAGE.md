# AI Usage Log

> This file is a living record. Update it as the build progresses. Entries must reflect what actually happened.

## Tools and models
| Tool / model | Used for |
|---|---|
| Claude (Sonnet 5.5) via claude.ai | Ideation, project selection, scaffolding, architecture drafting |
| _add more as used_ | |

## Workflow
1. Chose the problem and scope with AI help (options compared; UPI expense tracker with a trust layer selected).
2. Wrote `CLAUDE.md` and the architecture doc first, so later AI output follows fixed rules.
3. Built in small commits, one pipeline stage at a time, with tests alongside.
4. Reviewed every AI-generated change before committing.

## AI-generated vs hand-written
| Area | AI-generated | Hand-written / edited |
|---|---|---|
| Repo scaffold, CLAUDE.md, initial docs | Drafted by AI | Reviewed and edited by me |
| _fill in per component_ | | |

## Where AI helped
- _fill in with concrete examples_

## Where AI needed correcting
- _fill in with concrete examples (wrong output, hallucinated APIs, flawed logic) and what I changed_

## How I verified output
- Unit tests for parsing, validation and dedupe.
- Manual runs against real screenshots.
- Review of diffs before each commit.
- _add specifics as they happen_

## Key sessions
See `sessions/` for exported prompt and session history on the main decisions and bugs.
