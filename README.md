# GOT Science Reel — standalone production

This repository contains an independent copy of the **GOT Science Reel** production pipeline only. It does not copy unrelated GOT projects or their workflows, and it does not modify `govindaala/got-project`.

## Production stages

1. Exa discovers current science research and topics.
2. Gemini reviews the supplied research, prepares the Hindi narration/script and visual storyboard.
3. FLUX.2 Klein generates the storyboard images on Kaggle GPU.
4. Chatterbox generates Hindi narration on Kaggle GPU in a separate parallel job.
5. GitHub Actions downloads both outputs and renders the vertical Reel with FFmpeg.
6. Optional publishing sends the rendered Reel to the configured Facebook Page and then Instagram account, using temporary Supabase Storage for Instagram's video URL.

The active production workflow is **GOT Science Reel — Parallel Image + Voice + Render**:
`.github/workflows/space-reels-parallel-production.yml`

## Safety

- Production is manual only; no schedule is enabled.
- The workflow's `publish` input defaults to **false**. A normal run generates and renders a Reel without posting it.
- Set `publish=true` only when you explicitly want the finished Reel published.
- The separate manual publisher and read-only Meta token audit remain available.
- API keys belong in GitHub Environment secrets, never in repository files.

## Setup

See [docs/SETUP.md](docs/SETUP.md) for the required GitHub Environments and secrets. The copied workflow has not yet been run in this new repository; successful file copying does not prove that credentials, Kaggle resources, or Meta publishing are configured.
