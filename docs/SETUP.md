# Setup and operation

## 1. GitHub Actions environment

Create an Actions environment named `META_PUBLISH`. Add the following repository/environment secrets:

| Secret | Purpose |
|---|---|
| `FB_TOKEN` | Meta user access token used to resolve the Page Access Token |
| `SUPABASE_URL` | Supabase project URL used for temporary Instagram video hosting |
| `SUPABASE_API_KEY` | Supabase key with permission to upload and delete objects |
| `META_APP_ID` | Optional; enables exact token-expiry diagnostics |
| `META_APP_SECRET` | Optional; enables exact token-expiry diagnostics |

Never put token values in workflow inputs, source files, README, or logs.

## 2. Configured social accounts

The initial target is the Facebook Page **चार्वाक** and Instagram account **@sciencewala479**. Their IDs are in `config/targets.json`. The workflow must validate the live Page-to-Instagram link rather than trusting IDs alone.

## 3. Publishing architecture

1. Supply an already-rendered MP4 and its caption.
2. Validate the file before upload.
3. Resolve the Page Access Token from `FB_TOKEN` and verify Page publishing tasks.
4. Publish the Reel to the configured Facebook Page.
5. Upload a temporary copy to private Supabase Storage and create a short-lived signed URL.
6. Create and process the Instagram Reel container, then publish it.
7. Delete the temporary Supabase object in cleanup, including after a failed Instagram attempt.

The final Instagram post is not deleted when the temporary Supabase object is removed.

## 4. Operational rules

- Start with diagnostics; do not use a real publish as a token test.
- Do not retry a publish blindly if Meta may already have accepted it. Check the platform and publication ledger first.
- If Facebook succeeds but Instagram fails, record the Facebook result and recover Instagram separately; do not repost Facebook automatically.
- Keep workflow logs and diagnostic reports, but never include access tokens or signed URL query strings.
- This repository intentionally does not trigger workflows in `got-project`.

## 5. Current status

The repository now contains a manual publish workflow and a separate read-only Meta token/account audit. The publisher has not yet been tested against a real Meta upload in this repository. Do not run a real publish until the secrets are configured and the audit has passed.
