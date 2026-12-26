# Constitution Research & Teaching Protocol

This is the single, reusable operating standard for every provision in the Constitution of India. The engine must treat the provision number as data; never create Article-specific Python branches, prompts, or hard-coded research exceptions.

## 1. Scope and sequencing
- Process one constitutional provision at a time in the official current constitutional sequence.
- The provision registry, not arithmetic alone, determines sequence. It must represent inserted provisions (for example, 21A), omitted/repealed provisions, substituted text, Parts and Schedules, and historical numbering.
- Never infer that the next provision is simply the current number plus one.
- Do not advance until all required learning objectives, legal/source checks, episode QA, and publication-state rules are satisfied.
- Preserve Article 1's existing research, QA, episode, and publication history. Use per-provision checkpoint keys.

## 2. Research workflow
For each provision, independently research:
1. Official current text and the original text at commencement.
2. Every clause, sub-clause, explanation, proviso, and relevant definition.
3. Every amendment that directly changed the provision; separately identify consequential changes to Parts or Schedules. Record Act number, assent date, commencement date, exact old/new wording, and source.
4. Constituent Assembly debates and drafting history, only where relevant and verifiable.
5. Supreme Court and relevant High Court decisions: citation, court, date, bench where available, paragraphs, issue, holding, later treatment/overruling.
6. Related statutes, rules, notifications, and official records needed to explain present operation.
7. Practical citizen-facing examples and counterexamples.

Use Exa for discovery, not as final legal authority. Search each material issue separately. Search official primary sources first and then use secondary sources to discover leads. Search for contrary authority, later amendments, overruling, stays, and conflicting interpretations. Re-run targeted searches whenever a source is missing, stale, contradictory, secondary-only, or lacks the exact passage/locator. Gemini may synthesize only the retrieved source bundle and must never claim it browsed independently.

### Open-web discovery and browser retrieval
- Do not maintain a closed allowlist of research websites. Exa discovers candidate URLs; Gemini's independent gap review may recommend additional domains and precise site-scoped searches for each unresolved question.
- Consider legal journalism (including LiveLaw, Bar & Bench and comparable specialist portals), law firms, university law reviews, academic journals, research institutes, specialist publishers, books and reputable archives. The list is illustrative, not exhaustive.
- Gemini must return recommended website objects with domain, rationale, unresolved gap and a targeted query. Convert only syntactically valid domains into Exa site-scoped searches; never fetch a Gemini-invented URL directly.
- Open only URLs returned by Exa. Browser retrieval extracts actual HTML article text or PDF text, stores the final URL, retrieval status, source classification and extracted text, and logs failures. Unsafe/private-network URLs and unsafe redirects must be blocked.
- Browser extraction is retrieval, not legal verification. A website's domain/category is only a candidate classification; Gemini and independent QA must inspect the actual document, issuer, date, case number and primary/secondary status.
- LiveLaw, Bar & Bench and similar reporting may identify judgments, developments and useful quotations, but a news report cannot replace the original judgment, Act, Gazette or official parliamentary record for a legal holding or statutory text.
- Keep both Exa discovery text and browser-extracted text. Evidence quotes must be present in the retrieved source text. Quote matching may normalize whitespace and line breaks only; it must not rewrite words, punctuation or word order.
- On resumed runs, upgrade older Exa-only source checkpoints by browser-fetching their already-discovered URLs before legal review or evidence generation.


### Adaptive search and anti-repetition contract
- Maintain a persistent search ledger per provision containing every attempted query, cycle, status, returned result count, new-source count, and failure reason.
- Maintain a canonical source registry keyed by normalized URL; record title, issuing authority, source type, date, and the claims/passages each source supports.
- Before every Exa call, compare the proposed query with the full historical query ledger. Reject exact duplicates and near-duplicates after normalization; changing only punctuation, capitalization, word order, or superficial phrasing does not make a query new.
- Every accepted follow-up query must name the unresolved evidence gap and change a meaningful search dimension (for example: exact document title, issuing authority, date, official repository/domain, case citation, quoted phrase, archive/catalog identifier, or alternate primary record).
- Never rediscover already registered URLs as if they were new evidence. A repeat fetch is allowed only to retrieve a materially different version or missing passage, and that reason must be logged.
- After each search, calculate the genuinely new canonical source URLs. Do not count duplicate URLs, search snippets, or repeated copies as research progress.
- Persist the attempted query before network I/O and persist the result immediately afterward. A resumed workflow must continue from the ledger and must not blindly repeat an interrupted query.
- If the reviewer proposes only duplicate searches, stop early and preserve the unresolved gap. If a batch returns zero new source URLs, stop rather than spend more API calls on the same result set. Do not weaken primary-source requirements to force completion.
- The reviewer must receive the complete prior query history, known source URLs, current verified claims, and exact open gaps. It must explicitly propose a different strategy or state that no new search is justified.

## 3. Source priority and evidence
Preferred primary sources: Legislative Department Constitution editions; Gazette of India and Constitution Amendment Acts; India Code; Supreme Court and High Court official judgment repositories; Parliament and Constituent Assembly official records; official ministry/commission reports and notifications.
- Retain canonical source URLs, title, issuing authority, publication/decision date, access date, source type, and useful claim-to-source relationships. Exact quotations and page/paragraph locators are stored when available; they are not required for every explanatory sentence.
- Evidence screenshots are optional illustrative inserts, not the truth test for an episode. A missing screenshot or failed page capture is a retrieval/visual limitation, not proof that the narration is false and not a reason by itself to stop rendering.
- Never fabricate a URL, quote, page, paragraph, case number, date, amendment, or holding.
- Distinguish a provision's text from Schedule changes and distinguish assent from commencement.
- A search snippet, AI summary, blog, or news report is a lead, not proof of a legal proposition.
- Every material legal/factual claim must be checked against an appropriate source record. Operative law and court holdings require primary authority; contextual historical claims may use appropriately corroborated secondary sources. Keep source traceability in the research record. Show selected original documents when they add value, but do not require a screenshot for every claim.

## 4. Legal classification and accuracy
Classify contested public issues as: final judicial finding; interim judicial order; pending proceeding; allegation; or policy/constitutional debate. Never call an allegation a proven constitutional violation. State the court's actual holding narrowly, include relevant limits and later treatment, and distinguish binding ratio from observations where the source permits. If authority is unsettled, say so.

## 5. Teaching method
- Hindi in Devanagari, natural spoken style, with legal terms defined in plain Hindi.
- Explain step by step: text → meaning of each clause → purpose/history → amendment effect → court interpretation → real-life application → limits/counterexamples.
- One episode/Part has one clear learning objective. Split complex provisions into as many Parts as needed; no fixed episode count, no fixed Part count, word count, sentence count, or runtime. Continue an Article until its cumulative learning objectives and required coverage are complete.
- Narration should sound like an engaging, thoughtful Hindi teacher and a well-written non-fiction/history book: coherent sequence, useful context, verified anecdotes, people and decisions where relevant, clear explanations and natural transitions. Curiosity is welcome; humour is optional. Never invent an anecdote to make a story more entertaining.
- Do not pad, repeat, sensationalize, campaign, or use partisan satire. Do not compress away legally important detail.
- Maintain a cumulative coverage matrix so later episodes fill missing dimensions instead of repeating completed material.

## 6. Independent QA and completion
The independent reviewer must verify each material claim against the source bundle, every amendment finding, each case and its later treatment, each evidence passage, and the completeness matrix. It must return actionable defects and precise Exa follow-up searches. QA must fail closed for unsupported claims, missing source support for material legal/factual claims, unresolved material contradictions, or fabricated locators. Missing screenshots alone are not a QA failure.
An Article/provision is complete only when all required dimensions are covered cumulatively, all planned learning objectives/Parts are complete, each Part passes factual QA, and the publication ledger/state transition is consistent. A QA-approved Part that has not been published must be resumed, not silently skipped. A render or upload is not a publication; only a confirmed platform media ID counts as published.

## 7. Persistent state and recovery
Persist current provision, registry version, status, completed provisions, episode objectives, cumulative coverage, source register, research cycle, QA findings, publication IDs, and stage checkpoints. Resume the failed stage from its checkpoint. Detect concurrent state writes and refuse unsafe overwrites. Never silently reset or discard Article 1 state.

## 8. Model and search prompts
All prompts must inject the current provision's number, official title, current/original text, known history, and prior coverage from the registry/state. Avoid Article-specific facts or special-case URLs in shared code. Ask Exa follow-up queries in structured form for each gap; cap a single search batch only for operational control, not to declare research complete. The model cannot self-certify completion without source-backed evidence.
