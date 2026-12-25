# Constitution Learning Series — Production Specification

## Editorial mission
Replace political satire/news commentary with a sequential, evidence-led Hindi learning series on the Constitution of India. Teach the constitutional text and its legal operation; do not campaign for or against a party, government, politician, institution, or ideology.

## Canonical order and completion gate
- Begin with Article 1. Move forward in the Constitution's official textual order.
- Treat each numbered Article as a chapter. Do not start the next Article until the current Article's complete coverage checklist is marked complete.
- Include inserted lettered Articles (for example, 21A) at their actual textual position; include repealed/omitted Articles as historical notes where relevant. Do not invent or renumber provisions.
- Include Schedules, Parts, Preambles, transitional provisions and appendices as a separately tracked syllabus so they are not silently omitted.
- A chapter can require multiple posts/videos. One post covers one coherent lesson, not necessarily the entire Article.
- Before each run, load durable progress and resume the first incomplete lesson. Never infer completion from a generated script or a successful render.

## Required coverage for each Article
1. Exact current constitutional text, including clauses, sub-clauses, provisos and explanations.
2. Plain-language Hindi explanation, key terms, scope and limits.
3. Original Constitution context and commencement/history where relevant.
4. Every amendment that changed, inserted, substituted, omitted or otherwise affected the Article: Amendment Act number/name, year, exact change, commencement date, current legal status, and official source.
5. Relevant Supreme Court and High Court judgments: case name, citation/case number where available, date, holding, relevant paragraphs and later treatment/overruling status.
6. Real-world examples, official records, public data and primary documents.
7. Compliance/violation analysis with legal status explicitly classified as: court-held unconstitutional/invalid; court-held constitutional/valid; pending litigation; official finding; documented event with no judicial ruling; allegation/opinion; or hypothetical teaching example.
8. A recap and a completion audit before the next Article is unlocked.

## Evidence and legal accuracy
- Prefer official Legislative Department / India Code Constitution text, Gazette of India, Amendment Acts, Supreme Court and High Court judgments, Parliament records, government orders and official datasets.
- Search beyond any preferred domain list. No image or research provider is a whitelist.
- Never call an act a constitutional violation merely because it appears inconsistent. Identify the exact provision, legal test, evidence, court and procedural status. Distinguish a court holding from a pending case, allegation, report or interpretation.
- Never invent quotations, case citations, paragraph numbers, dates, amendments, statistics, documents, people, events or government responses.
- Preserve source title, publisher/court, URL, date, relevant extract and the claim supported. A single press report is not independent corroboration of itself or syndicated copies.
- If primary evidence is unavailable, label the gap and continue searching; do not fill it from model memory.
- Use the Constitution text applicable to the relevant date. Explain historical versions when an amendment changed the text.

## Exa and Gemini division of work
Exa is a repeatable research/search tool, not a one-time opening stage.
- Run an initial Exa search for the exact Article's official text, amendment history and primary sources.
- After Gemini identifies missing clauses, amendment records, case law, citations, dates, conflicting claims or weak evidence, run targeted Exa searches for those gaps.
- Search again when a source points to a cited judgment, amendment act, Gazette notification, parliamentary debate or related Article.
- Run separate searches for current text, amendment history, judicial interpretation, real-world examples and counter-evidence where needed.
- Deduplicate by normalized URL, case citation, amendment number and substantive issue; retain distinct primary sources.
- Gemini organizes, compares, explains and drafts only from retrieved evidence. It must request more research rather than invent missing details.
- Repeat Exa → evidence review → targeted Exa until all material claims have traceable support or are explicitly marked unresolved. Save each search batch and its query.

## Script and post/video structure
- Natural, clear spoken Hindi for a general citizen; explain legal terms in plain language.
- Opening must be specific and accurate, not a generic “क्या आप जानते हैं”.
- Explain one coherent concept per post/video. Do not cram the whole Article into one short script.
- Show the exact clause/official document when relevant; explain what viewers should notice.
- Clearly separate constitutional text, interpretation, facts, legal conclusion and opinion.
- Close with a concise recap and identify the next lesson in the same Article, if any.
- No partisan satire, propaganda, personal attacks or invented dramatic scenes.

## Visual research and image policy
- No fixed provider whitelist and no arbitrary small cap on useful image searches or screenshots.
- Search the open web broadly for the most suitable authentic image, original photograph, footage, court/building exterior, archival record, Gazette page, official PDF or article page.
- Prefer primary-source documents and context-matched real photographs. Keep source URL and provenance with every asset.
- If direct image download fails, open the actual result/page, inspect the largest usable image and capture a high-resolution screenshot. Do not use tiny thumbnails as final visuals.
- A screenshot is not a copyright licence. Preserve attribution/licensing metadata and use media only where publication rights/terms permit.
- One main image or one document/page per visual screen. Do not create tiny multi-image collages.
- Keep document text readable. Crop/fit without cutting the relevant paragraph, heading, seal, date or case citation.
- AI-generated visuals are explanatory illustrations only. Never fabricate a real judge, litigant, leader, hearing, court order, Gazette, article, quote, document or historical event. Never use AI art as evidence.
- No baked-in captions, subtitles, labels, logos, watermarks or text on generated images. Any necessary document text must come from the authentic source itself.

## Video format and rendering
- Master frame: landscape 3:2, 1620x1080, 30 fps.
- Do not render 9:16 vertical Reel format.
- Fill the frame naturally; avoid blank bars and excessive unused top/bottom space. Use crop/cover only when it does not cut meaningful document content; otherwise use a clean fit with a subtle neutral background derived from the source.
- One screenshot/document page should occupy one screen. Avoid collages.
- Use restrained documentary camera motion and purposeful transitions; keep source text stable/readable (do not apply aggressive zoom or motion to dense documents).
- No added subtitles, captions, titles or lower-thirds. Original source-page text may remain visible.
- Validate final output is exactly 1620x1080 before publishing.

## Persistent progress and duplicate prevention
Track each Article and its lessons in a durable JSON progress record:
- current Article and current lesson ID;
- Article's clause coverage;
- amendments discovered and individually completed;
- judgments/cases discovered and individually completed;
- real examples discovered and individually completed;
- unresolved research questions;
- generated, rendered and published post IDs;
- source URLs and normalized source/case identifiers;
- chapter completion audit and timestamp.
Do not mark a lesson complete merely because a script was drafted or a render succeeded. Completion requires evidence review, script QA, render QA and durable progress write.
Reject duplicate lessons and substantially repeated examples, even if titles or wording change.
Only advance the Article cursor when all required coverage categories are complete and the final chapter audit passes.
