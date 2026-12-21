# GOT Social Publisher

A standalone repository for publishing already-created Reels to the configured Facebook Page and Instagram professional account.

## Scope

This repository handles **publishing and account diagnostics only**. It does not contain the GOT science research, Gemini scripting, FLUX image generation, Chatterbox voice generation, Kaggle notebooks, or video rendering pipeline.

## Repository layout

- `.github/workflows/` — manually triggered publishing and read-only audit workflows.
- `config/targets.json` — non-secret Meta Page and Instagram target IDs.
- `scripts/` — publishing and validation code.
- `docs/` — setup, secrets, and operating instructions.
- `data/` — publication ledger and duplicate-prevention state.

## Safety defaults

- Workflows are manual (`workflow_dispatch`); no automatic posting schedule is enabled.
- A publish action must be explicitly confirmed.
- Tokens are read only from GitHub Actions secrets and are never committed.
- The publisher verifies the configured Facebook Page and its linked Instagram account before upload.
- Temporary Supabase video objects are deleted in a cleanup step after Instagram processing.
- A successful Facebook post is not treated as proof that Instagram publishing succeeded.

See [Setup and operation](docs/SETUP.md) before running any workflow.
