# Constitution Series — Microsoft Hindi Voice + Internet Media Worker

This is a separate worker profile. It does not replace or modify the existing Chatterbox/FLUX production workflow or either legacy notebook.

## Profile intent
- Restart the Constitution series at Article 1 with a separate progress/publication namespace.
- Search the internet for relevant original media and source material. Do not generate images with FLUX or another image generator.
- Use Microsoft Azure AI Speech for Hindi narration.
- Publish only to the Facebook Page whose exact name is **न्यायिक न्यूज़**. The worker must resolve the Page ID from the connected Meta account at runtime and fail closed if there is not exactly one exact-name match.
- No Instagram cross-posting in this profile.

## Hindi pronunciation policy
Keep two separate texts:
1. `narration_original.txt`: the reviewed narration as written.
2. `narration_spoken.txt`: a speech-only rendering for TTS.

The spoken version must expand digits, Article/अनुच्छेद references, clauses/sub-clauses, amendments, dates, years, Roman numerals, abbreviations, brackets, slashes and hyphens into natural spoken Hindi. Interpret punctuation and legal citation separators contextually; never blindly replace every slash with the same word. Preserve the legal citation's meaning and keep the original alongside the spoken form. Ambiguous citations must be flagged rather than guessed.

Generate a pronunciation audit report that lists each transformed legal reference, original token, spoken rendering and any unresolved ambiguity. Do not treat an ASR similarity score alone as proof that the audio is wrong; retain WAV, transcript and reports even when a check fails.

## Microsoft configuration
- Azure Speech key: GitHub Actions secret `AZURE_SPEECH_KEY`
- Azure Speech region: GitHub Actions variable or secret `AZURE_SPEECH_REGION`
- Hindi female voice default: `hi-IN-SwaraNeural`
- Hindi male alternative: `hi-IN-MadhurNeural`
- Output: 24 kHz, 16-bit, mono PCM WAV

The Azure Speech free tier is quota-limited, not unlimited. No API key or region is stored in this repository.

## Required Meta configuration
- GitHub Actions secret: `FB_TOKEN`
- Page name: `न्यायिक न्यूज़`
- Resolve the Page by exact name through `/me/accounts`; do not silently fall back to the old production Page ID. Confirm the Page has publishing permissions before spending time on media/render work.
- Public posting remains disabled unless the run's explicit `publish` input is enabled.

## Legacy safety
The existing `notebooks/chatterbox_hindi_voice_only.ipynb`, `notebooks/flux2_klein_image_only.ipynb`, and existing production workflow are intentionally untouched.
