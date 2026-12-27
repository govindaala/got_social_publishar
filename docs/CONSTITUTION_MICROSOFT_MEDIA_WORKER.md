# Constitution Series — Microsoft Hindi Voice + Internet Media Worker

This is a separate worker profile. It does not replace or modify the existing Chatterbox/FLUX production workflow or either legacy notebook.

## Profile intent
- Restart the Constitution series at Article 1 with a separate progress/publication namespace.
- Search broadly across public internet media, including Facebook, Instagram, X/Twitter, YouTube, news sites and ordinary websites. Use relevant public post images and videos directly when accessible. Do not generate images with FLUX or another image generator. The user accepts responsibility for copyright claims arising from selected media.
- Use Microsoft Edge Read Aloud Hindi neural voices through `edge-tts` (no API key).
- Publish only to the Facebook Page whose exact name is **न्यायिक न्यूज़**. The worker must resolve the Page ID from the connected Meta account at runtime and fail closed if there is not exactly one exact-name match.
- No Instagram cross-posting in this profile.

## Hindi pronunciation policy
Keep two separate texts:
1. `narration_original.txt`: the reviewed narration as written.
2. `narration_spoken.txt`: a speech-only rendering for TTS.

The spoken version must expand digits, Article/अनुच्छेद references, clauses/sub-clauses, amendments, dates, years, Roman numerals, abbreviations, brackets, slashes and hyphens into natural spoken Hindi. Interpret punctuation and legal citation separators contextually; never blindly replace every slash with the same word. Preserve the legal citation's meaning and keep the original alongside the spoken form. Ambiguous citations must be flagged rather than guessed.

Generate a pronunciation audit report that lists each transformed legal reference, original token, spoken rendering and any unresolved ambiguity. Do not treat an ASR similarity score alone as proof that the audio is wrong; retain WAV, transcript and reports even when a check fails.

## Microsoft Edge Hindi TTS (no API key)

Use the `edge-tts` Python package, which accesses Microsoft Edge Read Aloud neural voices. This does not require an Azure subscription, API key, or GitHub secret.

- Hindi locale: `hi-IN`
- Female voice: `hi-IN-SwaraNeural`
- Male alternative: `hi-IN-MadhurNeural`
- Install: `pip install edge-tts`
- Generate audio with `edge-tts --voice hi-IN-SwaraNeural --text-file narration_spoken.txt --write-media narration.mp3`

This is an online service, not offline TTS. It is free to use without an API key, but Microsoft does not promise unlimited availability; throttling or service changes are possible. Add bounded retries and preserve diagnostics. Do not silently switch to Azure paid API.

## Broad public social-media sourcing

- Search relevant public posts and media across Facebook, Instagram, X/Twitter and YouTube, in addition to news sites and ordinary websites.
- Use relevant post images and publicly downloadable videos as actual timeline assets, not merely as links or search screenshots.
- First try `yt-dlp` for publicly accessible social video pages supported by its extractors. If direct download fails, open the public post in a Playwright browser, attempt normal playback, record the rendered browser viewport, and save a screenshot of the video frame where available. Store the capture as an actual timeline video/image asset with provenance metadata. If the video cannot be played or rendered, continue to the next post/source.
- Do not require a social login, bypass DRM, defeat access controls, or scrape private/restricted posts. Browser recording is only of content that is publicly viewable and normally playable. If a platform blocks public access or playback, continue to other sources.
- The user accepts responsibility for copyright/platform claims; do not add a copyright-clearance gate that blocks production. Keep source page URL and media metadata for traceability.

## Media search reliability and quality

- Search once per scene with at most two focused queries instead of repeating a full provider cascade for every shot.
- Collect a small set of relevant, original image/video assets per scene; preserve source URLs and metadata.
- Keep image quality filters for dimensions, descriptive labels, topic relevance, and decorative/ad rejection.
- Do not treat search-engine UI screenshots as the actual source media when a public post's original image/video can be fetched.
- Continue after an individual scene/provider failure and write `media_search_diagnostics.json`.
- For a shot with no direct match, use a verified source-page capture or another strongly relevant episode asset. Never insert a blank dark placeholder or unrelated low-quality image. If every real-media source fails, use a clearly logged, non-AI procedural documentary illustration as a last-resort visual. It must never be represented as a real photograph, source evidence, or downloaded media. This keeps a media outage from blocking the episode without inserting a blank screen or an unrelated low-resolution asset.

## Required Meta configuration
- GitHub Actions secret: `FB_TOKEN`
- Page name: `न्यायिक न्यूज़`
- Resolve the Page by exact name through `/me/accounts`; do not silently fall back to the old production Page ID. Confirm the Page has publishing permissions before spending time on media/render work.
- Public posting remains disabled unless the run's explicit `publish` input is enabled.

## Legacy safety
The existing `notebooks/chatterbox_hindi_voice_only.ipynb`, `notebooks/flux2_klein_image_only.ipynb`, and existing production workflow are intentionally untouched.
