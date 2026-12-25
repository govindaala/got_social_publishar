# Constitution of India — Sequential Learning Video Series

This repository produces a Hindi educational video series that studies the Constitution of India in official textual order, beginning with Article 1. It replaces the former political-satire editorial workflow.

## Production workflow
1. Load the durable Constitution progress record and identify the first incomplete lesson in the current Article.
2. Use Exa repeatedly for primary constitutional text, amendment acts, Gazette notifications, court judgments, official records and real-world examples.
3. Ask Gemini to classify evidence, identify missing citations and request targeted follow-up research. Exa is called again whenever material evidence is missing or disputed.
4. Draft one coherent Hindi lesson at a time. The next Article remains locked until the current Article's full completion audit passes.
5. Search broadly for suitable authentic photographs, footage and source documents. There is no fixed source-provider whitelist. If a direct download fails, open the largest usable image/page and capture a high-resolution screenshot.
6. Generate explanatory FLUX visuals only where authentic source material cannot explain the concept. AI visuals are never evidence.
7. Generate Hindi narration with Chatterbox and render a landscape 3:2 video at 1620x1080 using FFmpeg.
8. Publishing remains opt-in and must preserve source attribution/provenance.

## Non-negotiable accuracy rules
- Distinguish a judicial finding of unconstitutionality from a pending case, allegation, official finding, reporting, opinion or hypothetical example.
- Never invent an amendment, case citation, paragraph number, date, quotation, document, statistic or government response.
- Use primary sources wherever available; retain source URLs and relevant extracts.
- Do not mark an Article complete until every amendment, relevant judgment, real example and unresolved research item has been audited.
- Do not advance to the next Article because a Reel was merely generated or rendered.

## Video format
- Master output: 3:2 landscape, 1620x1080, 30 fps.
- No 9:16 vertical Reel output.
- One main photograph or one document page per visual screen; no tiny collages.
- Fit/crop must preserve the relevant text and avoid blank top/bottom bars.
- No added titles, captions, subtitles, lower-thirds, logos or watermarks.

## Active workflow
`.github/workflows/space-reels-parallel-production.yml`

See [docs/CONSTITUTION_SERIES_SPEC.md](docs/CONSTITUTION_SERIES_SPEC.md) for the complete editorial, research, visual, progress and quality requirements.
