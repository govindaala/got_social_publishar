# Setup and operation

## 1. Production environment

Create a GitHub Actions Environment named `YT_TOKEN_ID`. Add these Environment secrets:

| Secret | Required | Used for |
|---|---:|---|
| `EXA_AI` | Yes | Foreign media research about BJP-led governments; opposition parties/leaders excluded |
| `GEMINI_API_KEY` | Yes | Evidence review, Hindi political satire script and storyboard |
| `KAGGLE_USERNAME` | Yes | Kaggle account |
| `KAGGLE_KEY1` | Yes | Kaggle API key or access token |
| `FB_TOKEN` | Only when publishing | Meta user token used to resolve the Page token |
| `SUPABASE_URL` | Only when publishing | Supabase project URL for temporary Instagram video hosting |
| `SUPABASE_API_KEY` | Only when publishing | Supabase key with permission to upload and delete temporary video objects |

The copied production workflow currently uses Exa and Gemini. It does **not** call an NVIDIA API, so an NVIDIA API key is not required by this workflow. FLUX.2 Klein and Chatterbox run through Kaggle notebooks; they are not API-key credentials in this workflow.

Do not paste secrets into chat, workflow inputs, source files, or logs.

## 2. Publishing environment

The standalone publisher and Meta token audit use a separate GitHub Environment named `META_PUBLISH`. Add `FB_TOKEN`, `SUPABASE_URL`, and `SUPABASE_API_KEY` there as well. `META_APP_ID` and `META_APP_SECRET` are optional and are used for additional token-expiry diagnostics.

## 3. Run production safely

Open **Actions → Political Satire Reel — Parallel Image + Voice + Render → Run workflow**.

- Keep `publish=false` for the first validation run. This generates the script, images, voice and final MP4 but does not post it.
- Only set `publish=true` when you explicitly authorize publication. The workflow then publishes to the configured Facebook Page and, after Facebook succeeds, to the linked Instagram account.
- The workflow uses Kaggle GPU for FLUX.2 Klein and Chatterbox. Do not start it merely to test Meta credentials.

## 4. Configured social accounts

The copied production workflow currently targets Facebook Page ID `116287034717040` and Instagram account `sciencewala479` (ID `17841440365887391`). The standalone publisher also validates the live Page-to-Instagram link before upload.

## 5. Important operational notes

- Production is manually triggered; no automatic schedule is enabled.
- The first run should be checked for narration quality, visual relevance and final MP4 integrity.
- Add 4–5 clean MP3 voice samples as `assets/voice_samples/voice_01.mp3` through `voice_05.mp3` (at least 12 seconds each). The workflow randomly selects one, avoids the previous run's selection using `data/voice_rotation.json` on the `political-topic-history` branch, and converts its first 12 seconds to mono 24 kHz WAV. Until samples are added, it falls back to the existing `aavaj.mp3`.
- Political topic history is stored separately in `data/published_political_topics.json` on the `political-topic-history` branch; it does not reuse the science topic history.
- Instagram publishing uploads a temporary MP4 to Supabase Storage and deletes that temporary object after the Instagram processing attempt.
- The production workflow has not yet been executed in this new repository. Do not assume the secrets or GitHub Environments have been copied; GitHub does not copy secret values when files are copied.
- A failed Facebook or Instagram publish should be checked before retrying, to avoid duplicate posts.
