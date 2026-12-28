#!/usr/bin/env python3
"""Evidence-first, sequential Constitution of India learning-series research and script stages."""
from __future__ import annotations
import base64, json, os, time, re, hashlib, unicodedata
from difflib import SequenceMatcher
from datetime import datetime, timezone
from pathlib import Path
import requests
import z_image_base_pipeline as base
import series_publication as publication
from research_sources import extract_source_texts

ROOT = Path(__file__).resolve().parent
STATE_PATH = ROOT / "space_reels_output" / "constitution_progress.json"
STATE_FILE = "data/constitution_progress.json"
DEFAULT_FACEBOOK_PAGE_ID = "116287034717040"

def state_file_for_page(page_id=None):
    # A dedicated worker may opt into a completely separate progress file.
    # Never fall back to the legacy page-scoped progress file when this is set.
    isolated_path = str(os.getenv("CONSTITUTION_STATE_FILE") or "").strip()
    if isolated_path:
        candidate = Path(isolated_path)
        if candidate.is_absolute() or ".." in candidate.parts or not isolated_path.endswith(".json"):
            raise ValueError("CONSTITUTION_STATE_FILE must be a safe repository-relative JSON path.")
        return isolated_path
    page = str(page_id or os.getenv("FB_PAGE_ID") or DEFAULT_FACEBOOK_PAGE_ID).strip()
    if not page or page == DEFAULT_FACEBOOK_PAGE_ID:
        return STATE_FILE
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", page).strip("_")
    if not safe:
        raise ValueError("Facebook Page ID cannot be converted into a safe series key.")
    return f"data/pages/{safe}/constitution_progress.json"

STATE_BRANCH = os.getenv("GITHUB_PROGRESS_BRANCH", "constitution-series-progress")
EXA_URL = "https://api.exa.ai/search"

def _headers():
    token = (os.getenv("GH_HISTORY_TOKEN") or os.getenv("GITHUB_TOKEN") or "").strip()
    if not token:
        raise RuntimeError("GitHub token missing: constitutional progress cannot be persisted safely.")
    return {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}

def load_state():
    repo = os.getenv("GITHUB_REPOSITORY", "govindaala/got_social_publishar")
    state_file = state_file_for_page()
    url = f"https://api.github.com/repos/{repo}/contents/{state_file}"
    response = requests.get(url, headers=_headers(), params={"ref": STATE_BRANCH}, timeout=30)
    if response.status_code == 404:
        page_id = str(os.getenv("FB_PAGE_ID") or DEFAULT_FACEBOOK_PAGE_ID).strip()
        state = {"series": "Bharatiya Samvidhan", "facebook_page_id": page_id,
                 "current_article": "1", "article_status": "in_progress",
                 "completed_articles": [], "episodes": [], "article_coverage": [],
                 "article_coverage_by_provision": {}, "research_cycles": 0,
                 "draft_episode": None, "last_updated": None}
        print("CONSTITUTION_NEW_PAGE_SERIES_INITIALIZED:", page_id, "state_file=", state_file, flush=True)
        return state, None
    response.raise_for_status()
    item = response.json()
    encoded = str(item.get("content") or "").strip()
    if not encoded:
        # GitHub Contents API omits the content body for files larger than 1 MiB.
        # Fetch the same blob through the Git Blobs API instead of decoding an empty string.
        blob_url = item.get("git_url")
        if not blob_url:
            raise RuntimeError(
                "GitHub returned an empty progress-file body without a git_url; "
                "cannot safely load Constitution progress."
            )
        blob_response = requests.get(blob_url, headers=_headers(), timeout=60)
        blob_response.raise_for_status()
        blob_item = blob_response.json()
        if blob_item.get("encoding") != "base64" or not blob_item.get("content"):
            raise RuntimeError(
                "GitHub Git Blobs API did not return base64 progress content; "
                "refusing to initialize over existing state."
            )
        encoded = str(blob_item["content"]).strip()
        print("CONSTITUTION_PROGRESS_LOADED_VIA_GIT_BLOB_API:",
              "bytes=", blob_item.get("size", "unknown"), flush=True)
    try:
        raw_state = base64.b64decode(encoded, validate=False).decode("utf-8")
        state = json.loads(raw_state)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            "Constitution progress file is not valid JSON after GitHub content retrieval; "
            "existing progress was preserved."
        ) from exc
    if not isinstance(state, dict):
        raise RuntimeError("Constitution progress root must be a JSON object; existing progress was preserved.")
    return state, item.get("sha")

def save_state(state, sha):
    repo = os.getenv("GITHUB_REPOSITORY", "govindaala/got_social_publishar")
    state_file = state_file_for_page()
    state["facebook_page_id"] = str(os.getenv("FB_PAGE_ID") or DEFAULT_FACEBOOK_PAGE_ID).strip()
    url = f"https://api.github.com/repos/{repo}/contents/{state_file}"
    state["last_updated"] = datetime.now(timezone.utc).isoformat()
    body = {"message": "Persist Constitution series Article progress",
            "content": base64.b64encode(json.dumps(state, ensure_ascii=False, indent=2).encode()).decode(),
            "branch": STATE_BRANCH}
    if sha: body["sha"] = sha
    response = requests.put(url, headers=_headers(), json=body, timeout=30)
    if response.status_code in (409, 422):
        raise RuntimeError("Constitution progress write conflict; refusing to overwrite another run.")
    response.raise_for_status()
    new_sha = (response.json().get("content") or {}).get("sha")
    print("CONSTITUTION_PROGRESS_PERSISTED:", state_file, "branch=", STATE_BRANCH, flush=True)
    return new_sha

def record_rendered_episode(script):
    """Persist a successful local render independently of social publication."""
    article = str(script.get("article_number") or script.get("article") or "").strip()
    episode_id = str(script.get("episode_id") or "").strip()
    if not article or not episode_id:
        raise RuntimeError("Cannot record a rendered episode without Article and episode IDs.")
    state, sha = load_state()
    rendered = state.get("rendered_episodes") if isinstance(state.get("rendered_episodes"), list) else []
    rendered = [item for item in rendered if not (
        isinstance(item, dict) and str(item.get("episode_id")) == episode_id
    )]
    rendered.append({
        "article": article, "episode_id": episode_id,
        "part_number": int(script.get("part_number") or 1),
        "article_complete": script.get("article_complete") is True,
        "rendered_at": datetime.now(timezone.utc).isoformat()
    })
    state["rendered_episodes"] = rendered[-500:]
    save_state(state, sha)
    print("CONSTITUTION_RENDER_PROGRESS_RECORDED:", article, episode_id, flush=True)

def exa_search(query, cycle):
    key = os.getenv("EXA_AI", "").strip()
    if not key:
        raise RuntimeError("EXA_AI secret missing; constitutional research cannot continue.")
    payload = {"query": query, "type": "auto", "numResults": 10,
               "contents": {"text": {"maxCharacters": 3500}}}
    last = None
    for attempt in range(1, 4):
        try:
            r = requests.post(EXA_URL, json=payload,
                headers={"x-api-key": key, "Content-Type": "application/json"}, timeout=75)
            r.raise_for_status()
            results = r.json().get("results", [])
            if not results:
                raise RuntimeError("Exa returned no results for: " + query[:180])
            normalized = [{"title":x.get("title",""), "url":x.get("url",""),
                "published_date":x.get("publishedDate"), "text":(x.get("text") or "")[:3500]}
                for x in results]
            print("CONSTITUTION_EXA_SEARCH_OK: cycle", cycle, "query", query[:160],
                  "results", len(normalized), flush=True)
            return normalized
        except Exception as exc:
            last = exc
            print("CONSTITUTION_EXA_RETRY:", cycle, attempt, type(exc).__name__, str(exc)[:180], flush=True)
            if attempt < 3: time.sleep(10)
    raise RuntimeError("Exa failed after three attempts for query: " + query[:180]) from last

def _normalized_quote_text(value):
    """Normalize extraction artifacts without changing words, punctuation or order."""
    text = unicodedata.normalize("NFC", str(value or ""))
    text = text.replace("\u00a0", " ").replace("\u00ad", "")
    text = re.sub(r"[\u200b-\u200f\ufeff]", "", text)
    # PDF extractors sometimes break a hyphenated word across printed lines.
    text = re.sub(r"(?<=[A-Za-z])[-‐]\s*\n\s*(?=[A-Za-z])", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _source_text_candidates(item):
    """Return each independently retrieved text version; browser extraction may be partial."""
    candidates = []
    for key in ("browser_text", "text"):
        value = str(item.get(key) or "")
        if value and all(value != existing[1] for existing in candidates):
            candidates.append((key, value))
    return candidates


def _quote_match_diagnostics(item, quote):
    normalized_quote = _normalized_quote_text(quote)
    candidates = _source_text_candidates(item)
    if len(normalized_quote) < 35:
        return {"matched": False, "reason": "quote_too_short", "source_versions": []}
    versions = []
    best_ratio = 0.0
    matched_field = None
    for key, source in candidates:
        normalized_source = _normalized_quote_text(source)
        matched = normalized_quote in normalized_source
        longest = SequenceMatcher(None, normalized_quote, normalized_source, autojunk=False).find_longest_match() if normalized_source else None
        ratio = (longest.size / len(normalized_quote)) if longest and normalized_quote else 0.0
        best_ratio = max(best_ratio, ratio)
        versions.append({"field": key, "characters": len(source), "matched": matched})
        if matched:
            matched_field = key
    return {"matched": matched_field is not None, "matched_field": matched_field,
            "best_similarity": round(best_ratio, 3), "source_versions": versions,
            "reason": "exact_after_extraction_normalization" if matched_field else "not_found_in_retrieved_text"}


def _quote_matches_source(item, quote):
    return _quote_match_diagnostics(item, quote)["matched"]


def _log_draft_evidence_diagnostics(draft, research, stage):
    records = {x.get("url"): x for x in research.get("results", []) if isinstance(x, dict)}
    passages = draft.get("evidence_passages", []) if isinstance(draft, dict) else []
    for index, passage in enumerate(passages if isinstance(passages, list) else [], 1):
        if not isinstance(passage, dict):
            continue
        url = passage.get("source_url", "")
        record = records.get(url, {})
        diagnostic = _quote_match_diagnostics(record, passage.get("exact_quote", ""))
        print("CONSTITUTION_QUOTE_DIAGNOSTIC:", json.dumps({
            "stage": stage, "passage_index": index, "source_title": passage.get("source_title", ""),
            "source_url": url, "exact_quote": passage.get("exact_quote", ""),
            "locator_type": passage.get("locator_type", ""), "locator": passage.get("locator", ""),
            "retrieval_status": record.get("browser_status", "unknown"),
            "diagnostic": diagnostic
        }, ensure_ascii=False), flush=True)


def _content_hash(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _record_validation_warning(code, message, details=None):
    """Write non-blocking validator diagnostics to the retained run pack, never to narration."""
    record = {"code": str(code), "message": str(message),
              "details": details if isinstance(details, dict) else {}}
    try:
        output_dir = ROOT / "space_reels_output"
        output_dir.mkdir(parents=True, exist_ok=True)
        with (output_dir / "constitution_validation_warnings.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as exc:
        # A diagnostics-file failure must not become a content/pipeline blocker.
        print("CONSTITUTION_WARNING_LOG_WRITE_FAILED:", str(exc), flush=True)
    print("CONSTITUTION_VALIDATION_WARNING:", json.dumps(record, ensure_ascii=False), flush=True)


def _validate_episode_draft(draft, research, strict_quotes=True):
    required = ("topic", "title", "narration", "caption", "learning_objective")
    if not isinstance(draft, dict):
        _record_validation_warning("episode_draft_schema", "Writer response was not a JSON object; retained an empty draft shell for recovery.", {"received_type": type(draft).__name__})
        draft = {}
    article = str(draft.get("article_number") or research.get("article") or "1")
    defaults = {
        "topic": "भारतीय संविधान",
        "title": f"भारतीय संविधान — अनुच्छेद {article}",
        "caption": f"भारतीय संविधान — अनुच्छेद {article}",
        "learning_objective": "अनुच्छेद के पाठ, अर्थ और नागरिक जीवन पर प्रभाव को समझना",
        "narration": ""
    }
    for key in required:
        if not str(draft.get(key, "")).strip():
            _record_validation_warning("missing_episode_field", "A required presentation field was not found; a safe placeholder was added where possible.", {"field": key})
            if key != "narration":
                draft[key] = defaults[key]
    valid_urls = {x.get("url") for x in research.get("results", []) if isinstance(x, dict)}
    original_urls = draft.get("source_urls", [])
    if not isinstance(original_urls, list):
        _record_validation_warning("source_urls_not_list", "Source URL field is not a list; retained as supplied.")
        original_urls = [original_urls] if original_urls else []
    draft["source_urls"] = original_urls
    unindexed_urls = [u for u in original_urls if u not in valid_urls]
    if unindexed_urls:
        _record_validation_warning("source_not_in_research_index", "Some cited URLs were not found in the current research index; citations were preserved.", {"urls": unindexed_urls})
    passages = draft.get("evidence_passages")
    if passages is None:
        passages = []
        draft["evidence_passages"] = passages
    if not isinstance(passages, list):
        _record_validation_warning("evidence_passages_not_list", "Evidence passage structure could not be checked; original value preserved.")
        return draft
    # Evidence gaps are retained and disclosed; extraction or locator gaps do not erase
    # article material or halt otherwise supported work.
    if draft.get("evidence_gaps"):
        print("CONSTITUTION_EVIDENCE_GAPS_PRESERVED:", json.dumps(
            draft.get("evidence_gaps"), ensure_ascii=False)[:3000], flush=True)
    records = {x.get("url"): x for x in research.get("results", []) if isinstance(x, dict)}
    from urllib.parse import urlparse
    def _source_host(value):
        host = (urlparse(str(value or "")).hostname or "").lower()
        return host[4:] if host.startswith("www.") else host
    registered_hosts = {_source_host(url) for url in draft["source_urls"] if _source_host(url)}
    host_records = {}
    for record_url, record in records.items():
        host = _source_host(record_url)
        if host and host not in host_records:
            host_records[host] = record
    for index, item in enumerate(passages, 1):
        if not isinstance(item, dict):
            _record_validation_warning("passage_not_structured", "Evidence passage was not machine-readable; it was not removed.", {"passage_index": index, "value": str(item)[:500]})
            continue
        # A verbatim quote is optional: narration is judged semantically, and failed
        # extraction must remain an open evidence gap rather than blocking the episode.
        fields = ("claim_text", "source_url", "source_title", "locator_type", "locator", "screenshot_instruction")
        missing = [key for key in fields if not str(item.get(key, "")).strip()]
        if missing:
            _record_validation_warning("passage_fields_not_found", "Some evidence metadata was not found; claim and passage were preserved.", {"passage_index": index, "missing_fields": missing, "claim_text": str(item.get("claim_text") or "")[:500]})
        item["exact_quote"] = str(item.get("exact_quote") or "").strip()
        passage_host = _source_host(item["source_url"])
        if not passage_host or passage_host not in registered_hosts:
            _record_validation_warning("passage_source_not_registered", "Passage source could not be matched to the research website index; source and claim were preserved.", {"passage_index": index, "source_url": item.get("source_url")})
        # Permit a deeper page on a website already present in research. The
        # capture stage independently fetches that exact page and verifies its quote.
        source_record = records.get(item["source_url"]) or host_records.get(passage_host, {})
        if item["source_url"] not in records:
            print("CONSTITUTION_SOURCE_SUBPAGE_ALLOWED:", json.dumps({
                "passage_index": index, "source_url": item["source_url"],
                "registered_website": passage_host
            }, ensure_ascii=False), flush=True)
        claim_types = {"operative_law", "court_holding", "historical_event", "current_fact", "analysis_or_opinion"}
        if item.get("claim_type") not in claim_types:
            item["claim_type"] = "unclassified"
        if item["exact_quote"]:
            quote_diagnostic = _quote_match_diagnostics(source_record, item["exact_quote"])
            item["quote_verification"] = quote_diagnostic
            if not quote_diagnostic["matched"]:
                # Quote mismatch is a diagnostic only; semantic claim review remains separate.
                print("CONSTITUTION_QUOTE_WARNING:", json.dumps({
                    "passage_index": index, "claim_type": item["claim_type"],
                    "source_title": item["source_title"], "source_url": item["source_url"],
                    "exact_quote": item["exact_quote"], "diagnostic": quote_diagnostic
                }, ensure_ascii=False), flush=True)
        else:
            item["quote_verification"] = {
                "matched": False, "status": "NEEDS_REVIEW",
                "reason": "No verbatim excerpt was retrievable; preserve the claim and its source for later verification."
            }
            gaps = draft.setdefault("evidence_gaps", [])
            gap = {
                "passage_index": index, "source_url": item["source_url"],
                "type": "quote_extraction_unavailable",
                "status": "NEEDS_REVIEW",
                "note": "Verbatim quote could not be extracted. Do not invent or delete the claim; continue with semantic review and retain this gap."
            }
            if gap not in gaps:
                gaps.append(gap)
            print("CONSTITUTION_QUOTE_NOT_AVAILABLE_CONTINUE:", json.dumps(gap, ensure_ascii=False), flush=True)
        if item["locator_type"] not in {"pdf_page", "html_heading_or_paragraph", "book_page"}:
            _record_validation_warning("locator_not_recognized", "Locator format was not recognized; original locator was preserved.", {"passage_index": index, "locator_type": item.get("locator_type"), "locator": item.get("locator")})
    return draft





def _build_claim_validation_batches(draft, research, max_claims=4):
    """Build lossless claim groups with surrounding narration context and linked evidence."""
    passages = draft.get("evidence_passages", []) if isinstance(draft, dict) else []
    narration = str(draft.get("narration") or "") if isinstance(draft, dict) else ""
    sentences = [x.strip() for x in re.split(r"(?<=[।!?])\s+|\n+", narration) if x.strip()]
    claims = []
    for index, p in enumerate(passages if isinstance(passages, list) else []):
        if isinstance(p, dict):
            claim_text = str(p.get("claim_text") or "").strip()
            sentence_index = next((i for i, sentence in enumerate(sentences)
                                   if claim_text and (claim_text in sentence or sentence in claim_text)), None)
            context = " ".join(sentences[max(0, sentence_index-1):sentence_index+2]) if sentence_index is not None else ""
            claims.append({"claim_id": f"passage-{index}", "claim_text": claim_text,
                           "source_url": str(p.get("source_url") or "").strip(), "passage_index": index,
                           "claim_type": str(p.get("claim_type") or "unclassified"),
                           "narrative_context": context})
    for n, sentence in enumerate(sentences, 1):
        if not any(c["claim_text"] and (c["claim_text"] in sentence or sentence in c["claim_text"]) for c in claims):
            claims.append({"claim_id": f"narration-{n}", "claim_text": sentence, "source_url": "",
                           "passage_index": None, "claim_type": "narration_claim",
                           "narrative_context": " ".join(sentences[max(0, n-2):min(len(sentences), n+1)])})
    if not claims:
        _record_validation_warning("qa_no_claims", "No narration/evidence claims were available for semantic QA; preserve the draft and continue recovery.", {})
        return []
    by_url = {str(x.get("url") or ""): x for x in research.get("results", []) if isinstance(x, dict)}
    batches = []
    for start_index in range(0, len(claims), max_claims):
        group, evidence, seen = claims[start_index:start_index+max_claims], [], set()
        for c in group:
            url, record = c["source_url"], by_url.get(c["source_url"])
            if record and url not in seen:
                raw = str(record.get("browser_text") or record.get("text") or "")
                evidence.append({"title": str(record.get("title") or "")[:180], "url": url,
                                 "retrieved_text_excerpt": raw[:2400], "retrieved_characters_total": len(raw)})
                seen.add(url)
        batches.append({"batch_id": f"claims-{len(batches)+1:03d}",
                        "article_context": {"title": str(draft.get("title") or "")[:240],
                                            "topic": str(draft.get("topic") or "")[:240],
                                            "learning_objective": str(draft.get("learning_objective") or "")[:500],
                                            "editorial_intent": str(draft.get("editorial_intent") or draft.get("narrative_intent") or "")[:500],
                                            "tone": str(draft.get("tone") or "")[:160],
                                            "narrative_opening": " ".join(sentences[:2])[:900],
                                            "narrative_closing": " ".join(sentences[-2:])[:900]},
                        "claims": group, "relevant_evidence": evidence})
    ids = [c["claim_id"] for b in batches for c in b["claims"]]
    if ids != [c["claim_id"] for c in claims] or len(ids) != len(set(ids)):
        raise RuntimeError("Claim batching integrity failure.")
    print("CONSTITUTION_QA_CLAIM_BATCH_PLAN:", "claims=", len(claims), "batches=", len(batches),
          "max_claims_per_batch=", max_claims, "contextual_review=true", flush=True)
    return batches


def _run_batched_claim_qa(draft, research, article, qa_cycle):
    """Review meaning in context; keep non-critical uncertainty open instead of rejecting it."""
    # A wording/phrase/line mismatch alone is NEVER a defect; only a material meaning change is.
    # Semantic review is never by exact-word, exact-line, phrase-overlap or verbatim-sentence matching.
    # Judge the meaning and intended point of the whole passage, not an isolated line or its literal wording.
    batches = _build_claim_validation_batches(draft, research, 4)
    semantic, passage_findings, issues, unsupported, corrections, followups = [], [], [], [], [], []
    if not batches:
        return {"approved": False, "issues": ["No narration or evidence claims were available for QA; draft retained for recovery."],
                "unsupported_claims": [], "corrections_required": [],
                "semantic_claim_findings": [], "evidence_passage_findings": [],
                "followup_exa_queries": [], "verdict": "retained_incomplete_draft",
                "claim_batch_count": 0, "claim_count": 0}, "no_claims"
    for batch in batches:
        prompt = (f"Independent constitutional editorial and fact review, Article {article}, {batch['batch_id']}. "
          "Read each claim in the context of the article title, topic, learning objective and surrounding narration. "
          "The writer may use emotional emphasis, storytelling, analogy, synthesis, rhetorical framing and natural Hindi. "
          "SEMANTIC VALIDATION IS MANDATORY: judge the meaning and intended point of the whole passage, not an isolated line or its literal wording. "
          "Do NOT demand that narration copy a source sentence, use the same vocabulary, or preserve the source's sentence order. "
          "SEMANTIC PARAPHRASE RULE: faithful paraphrase, translation, synonyms and stylistic restructuring are acceptable. " 
          "A paraphrase or synonym mismatch alone must NEVER cause rejection. Examples: गोडसे ने गांधी की हत्या की; गोडसे ने गांधी का वध किया; गांधी ने गोडसे की हत्या की. " 
          "The first two preserve actor and action; the third reverses actor and target. A wording/phrase/line mismatch "
          "alone is NEVER a defect and must NEVER be marked UNSUPPORTED or REJECTED. "
          "Separate factual propositions from clearly recognizable opinion, interpretation, rhetorical emphasis and emotional framing; "
          "label opinion where needed instead of flattening the article's voice. Preserve the writer's legitimate emotional intent. "
          "Do not, however, excuse a real factual or legal distortion: check actor, action, target, date, number, negation, causation "
          "and legal effect where relevant. CRITICAL DOMAIN SEPARATION: distinguish operative_law, court_holding, historical_event, "
          "current_fact and analysis_or_opinion. For historical_event, prioritize original Constituent Assembly Debates; if unavailable "
          "use two independent reputable historical/news/academic sources. Do not demand a court judgment for a historical event. "
          "Direct quotation text in exact_quote is a separate field and alone requires verbatim source matching; narration does not. "
          "If source extraction is partial, a URL is inaccessible, a quote locator is incomplete, or the evidence is insufficient to decide, "
          "mark NEEDS_REVIEW and record the open gap; do not call it false. Mark UNSUPPORTED only when reliable evidence materially contradicts "
          "the factual meaning or the claim has no support after considering the supplied context. "
          "Return JSON with one semantic_claim_findings item per claim_id (claim_id, claim_text, source_url, statuses SUPPORTED / NEEDS_REVIEW / UNSUPPORTED; status SUPPORTED/NEEDS_REVIEW/UNSUPPORTED, "
          "materiality critical/non_critical, concise_reason, actor_match, action_match, target_match, date_number_match, negation_causation_match), "
          "one evidence_passage_findings item per passage_index (index, approved, status VERIFIED/NEEDS_REVIEW/REJECTED, notes), issues, "
          "unsupported_claims, corrections_required, followup_exa_queries, approved. Every claim_id must appear exactly once. "
          "NEEDS_REVIEW is a preserved open item, not a rejection; only material UNSUPPORTED claims or demonstrably false evidence passages "
          "prevent approval. Keep every claim and its original meaning; recommend a correction or qualification rather than deleting material.\\n"
          "BATCH:\n" + json.dumps(batch, ensure_ascii=False))
        print("CONSTITUTION_QA_CLAIM_BATCH_START:", batch["batch_id"], "claims=", len(batch["claims"]), flush=True)
        result, model = base._generate_json(prompt, "CONSTITUTION_ARTICLE_QA_CLAIM_BATCH", task="qa")
        result = result if isinstance(result, dict) else {}
        returned = result.get("semantic_claim_findings")
        returned = returned if isinstance(returned, list) else []
        by_id = {str(x.get("claim_id")): x for x in returned if isinstance(x, dict)}
        for c in batch["claims"]:
            finding = by_id.get(c["claim_id"]) or {"claim_id": c["claim_id"], "claim_text": c["claim_text"],
              "source_url": c["source_url"], "status": "NEEDS_REVIEW", "materiality": "non_critical",
              "concise_reason": "Missing batch finding; preserved as an open review item."}
            semantic.append(finding)
            status = str(finding.get("status") or "").upper()
            if status == "UNSUPPORTED":
                unsupported.append(finding)
                issues.append(finding.get("concise_reason") or c["claim_id"] + " needs correction")
            elif status == "NEEDS_REVIEW":
                issues.append(finding.get("concise_reason") or c["claim_id"] + " retained as an open review item")
        returned_passages = result.get("evidence_passage_findings")
        returned_passages = returned_passages if isinstance(returned_passages, list) else []
        by_index = {x.get("index"): x for x in returned_passages if isinstance(x, dict)}
        for index in [c["passage_index"] for c in batch["claims"] if c["passage_index"] is not None]:
            passage_findings.append(by_index.get(index) or {"index": index, "approved": False,
              "status": "NEEDS_REVIEW", "notes": "Missing passage finding; retained for follow-up, not treated as false."})
        issues.extend(str(x) for x in (result.get("issues") or []) if str(x).strip())
        corrections.extend(result.get("corrections_required") or [])
        followups.extend(result.get("followup_exa_queries") or [])
        base.save_checkpoint(f"constitution_article_{article}_qa_claim_batch_{qa_cycle:02d}_{batch['batch_id']}",
                             {"batch": batch, "result": result, "model_used": model})
        print("CONSTITUTION_QA_CLAIM_BATCH_COMPLETE:", batch["batch_id"], "model=", model,
              "returned=", len(returned), flush=True)
    expected = sum(len(b["claims"]) for b in batches)
    expected_passages = sum(1 for b in batches for c in b["claims"] if c["passage_index"] is not None)
    claims_complete = len(semantic) == expected and all(
        str(x.get("status") or "").upper() in {"SUPPORTED", "NEEDS_REVIEW"} for x in semantic)
    passages_complete = len(passage_findings) == expected_passages and all(
        str(x.get("status") or "").upper() in {"VERIFIED", "NEEDS_REVIEW"} for x in passage_findings)
    approved = bool(claims_complete and passages_complete and not unsupported)
    return {"approved": approved, "issues": issues, "unsupported_claims": unsupported,
      "corrections_required": corrections, "semantic_claim_findings": semantic,
      "evidence_passage_findings": passage_findings, "followup_exa_queries": followups,
      "verdict": "supported_with_open_review_items" if approved and issues else
                 ("all_claim_batches_supported" if approved else "material_claim_correction_required"),
      "claim_batch_count": len(batches), "claim_count": len(semantic)}


def _semantic_claim_findings_safe(findings):
    """Require structured semantic adjudication; never let unsupported claims pass QA."""
    if not isinstance(findings, list) or not findings:
        print("CONSTITUTION_SEMANTIC_QA_INVALID: missing semantic_claim_findings", flush=True)
        return False
    allowed = {"SUPPORTED", "NEEDS_REVIEW", "UNSUPPORTED"}
    invalid = []
    unsupported = []
    for index, item in enumerate(findings, 1):
        if not isinstance(item, dict):
            invalid.append(index)
            continue
        status = str(item.get("status") or "").strip().upper()
        if status not in allowed:
            invalid.append(index)
        elif status == "UNSUPPORTED":
            unsupported.append(index)
    print("CONSTITUTION_SEMANTIC_QA_SUMMARY:",
          "total=", len(findings), "unsupported=", unsupported,
          "invalid=", invalid,
          "needs_review=", sum(1 for x in findings if isinstance(x, dict)
                               and str(x.get("status") or "").strip().upper() == "NEEDS_REVIEW"),
          flush=True)
    return not invalid and not unsupported


def _evidence_findings_approved(findings, expected_count):
    """Accept a usable subset: two approved passages are enough when more were supplied."""
    if not isinstance(findings, list):
        return False
    approved_count = 0
    for item in findings:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "").strip().upper()
        finding = str(item.get("finding") or "").strip().lower()
        approved = (
            item.get("approved") is True
            or status in {"VERIFIED", "APPROVED", "PASS"}
            or finding.startswith(("verified ", "approved ", "passed "))
        )
        if approved:
            approved_count += 1
    needs_review_count = sum(1 for item in findings if isinstance(item, dict)
                             and str(item.get("status") or "").strip().upper() == "NEEDS_REVIEW")
    rejected_count = sum(1 for item in findings if isinstance(item, dict)
                         and str(item.get("status") or "").strip().upper() == "REJECTED")
    required_count = min(2, expected_count)
    complete_classification = len(findings) == expected_count and approved_count + needs_review_count == expected_count
    print("CONSTITUTION_EVIDENCE_QA_SUBSET:", approved_count, "verified of",
          expected_count, "needs_review=", needs_review_count, "rejected=", rejected_count,
          "minimum_verified=", required_count, flush=True)
    # Two verified passages remain sufficient; alternatively, a fully classified set
    # with only non-critical NEEDS_REVIEW items proceeds with those gaps preserved.
    return approved_count >= required_count or (complete_classification and rejected_count == 0)


def _save_review_record(article, kind, cycle, record):
    record = {**record, "article": str(article), "cycle": cycle,
              "created_at": datetime.now(timezone.utc).isoformat()}
    base.save_checkpoint(f"constitution_article_{article}_{kind}_{cycle:02d}", record)


def _website_followup_queries(websites):
    """Turn Gemini's proposed domains into targeted Exa discovery queries, not trusted URLs."""
    queries = []
    for item in websites or []:
        if not isinstance(item, dict):
            continue
        domain = str(item.get("domain") or "").strip().lower()
        suggested = str(item.get("suggested_query") or "").strip()
        gap = str(item.get("gap") or "").strip()
        if domain and suggested and re.fullmatch(r"[a-z0-9.-]+", domain):
            queries.append(f"site:{domain} {suggested}" + (f" {gap}" if gap else ""))
    return queries



def _build_gemini_evidence_digest(research, article, cycle):
    """Summarize all retained sources in at most three sequential, bounded Gemini requests."""
    records = [x for x in research.get("results", []) if isinstance(x, dict)]
    if not records:
        _record_validation_warning("empty_research_corpus", "No extracted research records were available for the Gemini evidence digest; continue with an empty digest and preserve the research warning.", {"article": str(article), "cycle": cycle})
        return {
            "article": str(article), "cycle": cycle, "source_count": 0,
            "source_registry": [], "batches": [],
            "retained_research_checkpoint": f"constitution_article_{article}_research"
        }
    groups = [records[i::3] for i in range(min(3, len(records)))]
    partials = []
    for batch_no, group in enumerate(groups, 1):
        compact_sources = []
        for item in group:
            text_value = str(item.get("browser_text") or item.get("text") or "")
            compact_sources.append({
                "title": str(item.get("title") or "")[:240],
                "url": str(item.get("url") or ""),
                "published_date": item.get("published_date"),
                "source_type": item.get("source_type") or item.get("browser_status") or "retrieved_source",
                "text_excerpt": text_value[:1600],
                "text_characters_retained": min(len(text_value), 1600),
                "text_characters_total": len(text_value)
            })
        prompt = (
            f"Article {article}, evidence digest batch {batch_no}/{len(groups)}. "
            "Extract a concise, source-grounded evidence digest for later constitutional research, writing and QA. "
            "Do not infer facts not present in these records. Preserve exact dates, numbers, legal provisions, "
            "case names, actors, negations and uncertainty. Distinguish operative law, court holdings, historical "
            "events, current facts and analysis/opinion. Return strict JSON with: source_findings (array of "
            "objects containing source_url, source_title, source_type, supported_claims, exact_key_passages, "
            "limitations), legal_facts (array), historical_facts (array), case_law (array), gaps (array), "
            "contradictions (array), and useful_context (array). Keep each item concise and cite the exact "
            "source_url from the supplied records. If excerpt is incomplete, say so; do not treat omitted text "
            "as proof that a claim is false.\nSOURCES:\n"
            + json.dumps(compact_sources, ensure_ascii=False)
        )
        digest, model = base._generate_json(
            prompt, f"CONSTITUTION_ARTICLE_EVIDENCE_DIGEST_{batch_no}_OF_{len(groups)}",
            task="legal_research"
        )
        if not isinstance(digest, dict):
            raise ValueError("Gemini evidence digest response must be a JSON object.")
        digest["model_used"] = model
        partials.append(digest)
        print("CONSTITUTION_GEMINI_EVIDENCE_BATCH_COMPLETE:",
              f"{batch_no}/{len(groups)}", "sources=", len(group), flush=True)
    merged = {
        "article": str(article), "cycle": cycle,
        "source_count": len(records),
        "source_registry": [{"title": str(x.get("title") or "")[:240],
                             "url": str(x.get("url") or ""),
                             "source_type": x.get("source_type") or x.get("browser_status") or "retrieved_source"}
                            for x in records if x.get("url")],
        "batches": partials,
        "retained_research_checkpoint": f"constitution_article_{article}_research"
    }
    print("CONSTITUTION_GEMINI_EVIDENCE_DIGEST_READY:",
          "source_count=", len(records), "requests=", len(partials),
          "serialized_chars=", len(json.dumps(merged, ensure_ascii=False)), flush=True)
    return merged

def _source_bundle(results):
    seen = set(); out = []
    for item in results:
        url = item.get("url")
        if url and url not in seen:
            seen.add(url); out.append(item)
    return out

def _query_key(query):
    """Normalize query wording so punctuation/case/spacing changes do not bypass deduplication."""
    return re.sub(r"[^a-z0-9]+", " ", str(query).lower()).strip()


def _is_duplicate_query(query, attempted):
    key = _query_key(query)
    if not key:
        return True
    tokens = set(key.split())
    for previous in attempted:
        old = _query_key(previous)
        if not old:
            continue
        if key == old or SequenceMatcher(None, key, old).ratio() >= 0.90:
            return True
        old_tokens = set(old.split())
        union = tokens | old_tokens
        if union and len(tokens & old_tokens) / len(union) >= 0.88:
            return True
    return False


def _filter_unseen_queries(candidates, attempted):
    """Keep only materially new searches; retain attempted history across workflow runs."""
    accepted = []
    history = list(attempted or [])
    for candidate in candidates:
        query = str(candidate).strip()
        if not query or _is_duplicate_query(query, history):
            continue
        accepted.append(query)
        history.append(query)
    return accepted


def _new_source_results(existing, incoming):
    """Return only genuinely new, URL-identified sources."""
    known = {str(x.get("url", "")).strip().rstrip("/").lower()
             for x in existing if isinstance(x, dict) and x.get("url")}
    added = []
    for item in incoming:
        url = str(item.get("url", "")).strip().rstrip("/").lower()
        if url and url not in known:
            known.add(url)
            added.append(item)
    return added


def _normalized_skip_numbers(*collections):
    """Accept legacy string markers and structured ledger skip records."""
    numbers = []
    for collection in collections:
        if not isinstance(collection, list):
            continue
        for item in collection:
            if isinstance(item, dict):
                number = item.get("article_number") or item.get("article") or item.get("id")
            else:
                number = item
            if number is not None and str(number).strip():
                value = str(number).strip()
                if value not in numbers:
                    numbers.append(value)
    return numbers


def _select_provision_from_publication_ledger(state, sha):
    registry = publication.load_registry()
    ledger, _ = publication.load_ledger()
    latest = publication.latest_published(ledger)
    skipped = _normalized_skip_numbers(
        ledger.get("skipped_articles", []), state.get("skipped_articles", [])
    )
    print("CONSTITUTION_SKIP_MARKERS_NORMALIZED:", json.dumps(skipped), flush=True)
    decision = publication.choose_next_action(latest, state, registry, skipped)
    action = decision.get("action")
    print("CONSTITUTION_RESUME_DECISION:", json.dumps(decision, ensure_ascii=False), flush=True)
    if action == "await_publication_confirmation":
        bypass = os.getenv("CONSTITUTION_BYPASS_PUBLICATION_CONFIRMATION", "").strip().lower() in {"1", "true", "yes", "on"}
        if not bypass:
            raise RuntimeError("Article " + str(decision.get("article")) +
                " is QA-complete but has no confirmed Facebook/Instagram media ID in the publication ledger. " +
                "Refusing to start the next Article until the existing publication is reconciled.")
        # One-run operator override: resume this same Article for an intentional publication retry.
        # This does NOT create a publication-ledger entry or claim that Meta accepted a post.
        selected_article = str(decision.get("article") or state.get("current_article") or "1")
        state["current_article"] = selected_article
        state["article_status"] = "in_progress"
        sha = save_state(state, sha)
        print("CONSTITUTION_PUBLICATION_CONFIRMATION_BYPASSED_FOR_THIS_RUN:", selected_article,
              "ledger_unchanged=true; publication still requires real Meta media ID", flush=True)
        return state, sha, selected_article
    if action == "series_complete":
        raise RuntimeError("The verified Constitution provision registry is complete; the series has reached its final active provision.")
    selected = str(decision.get("article") or state.get("current_article") or "1")
    if selected != str(state.get("current_article", "1")):
        state["current_article"] = selected
        state["article_status"] = "in_progress"
        state["draft_episode"] = None
        state.pop("research", None)
        sha = save_state(state, sha)
        print("CONSTITUTION_NEXT_PROVISION_SELECTED_FROM_REGISTRY:", selected, flush=True)
    elif state.get("article_status") == "complete" and action in {"resume_progress", "next_article", "continue_article"}:
        # Legacy "complete" meant QA-complete, not Meta-published. Reclassify it
        # according to the controller's explicit next action before any new work.
        state["article_status"] = "qa_complete" if action == "resume_progress" else "in_progress"
        sha = save_state(state, sha)
        print("CONSTITUTION_STALE_COMPLETE_STATUS_RECONCILED:",
              selected, "action=", action, "new_status=", state["article_status"], flush=True)
    return state, sha, selected



def _research_review_decision(review, research, article):
    """Record research review findings as warnings; never gate production progress."""
    warnings = []
    if not isinstance(review, dict):
        warnings.append({"type": "review_schema", "detail": "Research reviewer response was not an object."})
        return True, warnings, []

    if review.get("research_complete") is not True:
        warnings.append({"type": "research_incomplete", "detail": "Reviewer did not confirm research completeness."})

    results = [x for x in (research.get("results") or []) if isinstance(x, dict)]
    primary_domains = ("legislative.gov.in", "indiacode.nic.in", "egazette.gov.in")
    article_text_markers = ("india, that is bharat", "union of states")
    primary_text_supported = any(
        any(domain in str(record.get("url") or "").lower() for domain in primary_domains)
        and any(marker in " ".join(str(record.get(k) or "") for k in ("text", "browser_text")).lower()
                for marker in article_text_markers)
        for record in results
    )
    if not primary_text_supported:
        warnings.append({"type": "primary_text_not_located", "detail": "Official current Article text was not located in extracted research records."})

    retrieval_terms = (
        "truncat", "partial excerpt", "partial text", "character limit",
        "blocked", "unavailable", "extraction", "extractor", "screenshot",
        "browser retrieval", "pdf text", "full-text", "full text"
    )
    for gap in review.get("gaps", []) if isinstance(review.get("gaps"), list) else []:
        value = str(gap)
        warnings.append({"type": "retrieval_gap" if any(term in value.lower() for term in retrieval_terms)
                         else "research_gap", "detail": value})
    for contradiction in review.get("contradictions", []) if isinstance(review.get("contradictions"), list) else []:
        value = str(contradiction)
        warnings.append({"type": "reviewer_contradiction_to_check", "detail": value})
    return True, warnings, []


def build_article_episode(history=None):
    state, sha = load_state()
    state, sha, article = _select_provision_from_publication_ledger(state, sha)
    # A QA-approved final checkpoint is reusable: do not rerun research/writing/QA
    # just because publication failed or a new workflow run was started.
    final_checkpoint = base.load_checkpoint(f"constitution_article_{article}_episode_final")
    ledger, _ = publication.load_ledger()
    latest_publication = publication.latest_published(ledger)
    if isinstance(final_checkpoint, dict) and isinstance(final_checkpoint.get("final_qa"), dict) and final_checkpoint["final_qa"].get("approved") is True:
        final_part_id = str(final_checkpoint.get("episode_id") or "")
        rendered_episodes = state.get("rendered_episodes", []) if isinstance(state.get("rendered_episodes"), list) else []
        same_part_already_rendered = any(
            isinstance(item, dict) and str(item.get("article")) == article
            and str(item.get("episode_id")) == final_part_id
            for item in rendered_episodes
        )
        same_part_already_published = bool(
            (latest_publication
             and str(latest_publication.get("article_number") or "") == article
             and (
                 str(latest_publication.get("episode_id") or "") == final_part_id
                 or int(latest_publication.get("part_number") or 0) == int(final_checkpoint.get("part_number") or 1)
             ))
            or same_part_already_rendered
        )
        if not same_part_already_published:
            saved_research = base.load_checkpoint(f"constitution_article_{article}_research")
            if not isinstance(saved_research, dict):
                saved_research = state.get("research") if isinstance(state.get("research"), dict) else {}
            print("CONSTITUTION_APPROVED_EPISODE_RESUMED:", article,
                  "part=", final_checkpoint.get("part_number", 1),
                  "episode_id=", final_checkpoint.get("episode_id"), flush=True)
            return saved_research, final_checkpoint
        # The last approved Part is already published; continue the same Article with its next Part.
        pending_draft = base.load_checkpoint(f"constitution_article_{article}_episode")
        pending_is_published_part = (
            not isinstance(pending_draft, dict)
            or (
                str(pending_draft.get("title") or "") == str(final_checkpoint.get("title") or "")
                and str(pending_draft.get("narration") or "") == str(final_checkpoint.get("narration") or "")
            )
        )
        if pending_is_published_part:
            base.save_checkpoint(f"constitution_article_{article}_episode", None)
            state["draft_episode"] = None
        print("CONSTITUTION_RENDERED_OR_PUBLISHED_PART_CONFIRMED_CONTINUE_NEXT_PART:", article,
              "part=", final_checkpoint.get("part_number", 1),
              "pending_part_preserved=", not pending_is_published_part, flush=True)
    # Migrate legacy QA-approved checkpoints created before final episode checkpoints existed.
    legacy_draft = base.load_checkpoint(f"constitution_article_{article}_episode")
    approved_entry = next((item for item in reversed(state.get("episodes", []))
                           if isinstance(item, dict) and str(item.get("article")) == article
                           and item.get("status") == "qa_approved"), None)
    if isinstance(legacy_draft, dict) and approved_entry:
        legacy_hash = _content_hash(legacy_draft)
        legacy_qa = None
        for qa_cycle in range(5, 0, -1):
            candidate_qa = base.load_checkpoint(
                f"constitution_article_{article}_qa_note_{qa_cycle:02d}"
            )
            evidence_findings = candidate_qa.get("evidence_passage_findings", []) if isinstance(candidate_qa, dict) else []
            semantic_findings = candidate_qa.get("semantic_claim_findings", []) if isinstance(candidate_qa, dict) else []
            legacy_matches_approved_entry = (
                isinstance(candidate_qa, dict)
                and candidate_qa.get("approved") is True
                and str(approved_entry.get("title") or "") == str(legacy_draft.get("title") or "")
                and str(approved_entry.get("learning_objective") or "") == str(legacy_draft.get("learning_objective") or "")
                and len(evidence_findings) == len(legacy_draft.get("evidence_passages", []))
                and all(isinstance(item, dict) and item.get("approved") is True for item in evidence_findings)
                and _semantic_claim_findings_safe(semantic_findings)
            )
            if legacy_matches_approved_entry:
                legacy_qa = candidate_qa
                break
        saved_research = base.load_checkpoint(f"constitution_article_{article}_research")
        if legacy_qa and isinstance(saved_research, dict):
            migrated = dict(legacy_draft)
            migrated["final_qa"] = legacy_qa
            migrated["research_scope"] = f"भारतीय संविधान — अनुच्छेद {article}"
            migrated["article_number"] = article
            required_dimensions = {"official_current_text", "clause_explanation", "historical_background",
                                   "verified_amendment_history", "relevant_case_law", "citizen_examples",
                                   "source_traceability"}
            coverage = set(state.get("article_coverage_by_provision", {}).get(article, []))
            missing_dimensions = sorted(required_dimensions - coverage)
            migrated["remaining_required_dimensions"] = missing_dimensions
            migrated["article_complete"] = not missing_dimensions and not migrated.get("remaining_learning_objectives")
            part_number = int(approved_entry.get("part_number") or 1)
            migrated["part_number"] = part_number
            migrated["episode_id"] = f"article-{article}-part-{part_number}"
            episode_position = next((i + 1 for i, item in enumerate(state.get("episodes", []))
                                     if item is approved_entry), len(state.get("episodes", [])))
            migrated["episode_number"] = int(approved_entry.get("episode_number") or episode_position)
            migrated["content_sha256"] = legacy_hash
            approved_entry.update({"part_number": part_number, "episode_id": migrated["episode_id"],
                                   "episode_number": migrated["episode_number"], "content_sha256": legacy_hash})
            base.save_checkpoint(f"constitution_article_{article}_episode_final", migrated)
            save_state(state, sha)
            print("CONSTITUTION_LEGACY_QA_APPROVED_EPISODE_MIGRATED:",
                  article, "part=", part_number, "qa_cycle=", legacy_qa.get("cycle"),
                  "research_checkpoint_reused=true", flush=True)
            return saved_research, migrated

    research = base.load_checkpoint(f"constitution_article_{article}_research")
    if not isinstance(research, dict) or str(research.get("article", "")) != article:
        saved_research = state.get("research")
        research = saved_research if isinstance(saved_research, dict) and str(saved_research.get("article", "")) == article else None
    if not isinstance(research, dict) or not research.get("results"):
        initial = (f"Research the CURRENT and historical text of Article {article} of the Constitution of India. "
          "Prioritize the Legislative Department official Constitution editions, India Code, every potentially relevant Constitution Amendment Act and Gazette notification, "
          f"Supreme Court and High Court judgments interpreting Article {article}, relevant Constituent Assembly debates, official Parliament records. "
          f"Identify every amendment that actually changed Article {article} itself; do not assume a related Schedule change amended the Article text. "
          f"Return official source URLs and relevant exact paragraphs/pages. Include commencement dates and distinguish Article {article} text from related Schedule changes. "
          "Also consult the relevant English/Hindi Wikipedia article as an encyclopedia-level secondary starting point when useful. Extract its inline citation links and independently retrieve/check those linked sources; do not treat Wikipedia itself as primary law or as sufficient proof by itself.")
        initial_results = extract_source_texts(exa_search(initial, 1))
        research = {
            "article": article, "results": initial_results, "queries": [initial],
            "query_log": [{
                "cycle": 1, "query": initial, "status": "completed",
                "returned_source_count": len(initial_results),
                "new_source_count": len(initial_results)
            }],
            "cycle": 1
        }
        base.save_checkpoint(f"constitution_article_{article}_research", research)
        state["research"] = research
        sha = save_state(state, sha)
    # Upgrade resumable Exa-only checkpoints with browser-extracted page/PDF text.
    if any(not x.get("browser_status") for x in research.get("results", []) if isinstance(x, dict)):
        research["results"] = extract_source_texts(research.get("results", []))
        base.save_checkpoint(f"constitution_article_{article}_research", research)
        state["research"] = research
        sha = save_state(state, sha)
    # Gemini recommends new sites; browser retrieval independently acquires their Exa-discovered pages.
    first_cycle = max(1, int(research.get("cycle", 1)))
    for review_attempt in range(4):
        cycle = first_cycle + review_attempt
        research["gemini_evidence_digest"] = _build_gemini_evidence_digest(research, article, cycle)
        prompt = (f"ROLE: Independent Indian constitutional-law research auditor. Article {article} only. "
          "Use exclusively the supplied source records and browser-extracted text; do not fill gaps from memory. " 
          "Identify the relevant Constituent Assembly debate for this provision if one exists. Verify the date and text from official Parliament records; do not assume a debate or invent historical details. " 
          f"Check official current text, historical text, exact amendment history affecting Article {article}, "
          "commencement dates, case law, Constituent Assembly context, and whether each source is primary. "
          "Return strict JSON: verified_claims (array with claim, source_url, exact_support, source_type), "
          "gaps (array), contradictions (array), amendment_findings (array), case_law_findings (array), "
          "followup_exa_queries (array of precise searches), recommended_websites (array of objects: domain, rationale, gap, suggested_query), research_complete (boolean). "
          "EVIDENCE STANDARD: Separate operative legal claims from historical/contextual explanatory claims. The current text of an Article, amendment wording/effect, commencement date, binding holding, and legal status MUST be supported by the relevant primary record (Constitution/Act/Gazette/original judgment/official Parliament record). Wikipedia or journalism cannot replace that legal authority. For historical, biographical, institutional or general contextual facts where a suitable primary record is not reasonably available, two genuinely independent, reputable secondary sources may support the claim. Wikipedia is permitted as ONE secondary source, not as a sole authority: inspect its specific inline footnote(s), retrieve the linked source URL(s), and check whether each linked source actually supports the precise statement. Record the Wikipedia page and each useful linked reference separately in the source register; do not assume a blue link is valid proof. If a cited link is broken, unrelated, or does not support the claim, mark that reference unusable and seek another source. A failed homepage/URL or missing screenshot means source retrieval failed, NOT that the underlying claim is false. Never silently remove a claim, anecdote, source or narrative element merely because evidence is incomplete. Preserve it, qualify uncertainty where needed, and record the precise open gap for later review. "
          "Do not mark research complete while an operative legal claim lacks primary-source support, or while a material contextual claim lacks adequate corroboration. "
          "Never invent citations, cases, amendment effects or paragraph numbers. "
          "ANTI-REPETITION RULES: inspect the complete prior query history and source registry below. "
          "Never return an identical, paraphrased, or near-duplicate search. Every follow-up must target a specific unresolved gap "
          "and change at least one meaningful search dimension: exact document title, issuing authority, date, repository/domain, "
          "case citation, quoted phrase, archive/catalog identifier, or alternate official record. "
          "OPEN WEB DISCOVERY: do not limit research to government domains. Consider the relevant Wikipedia article and inspect its inline references, LiveLaw, Bar & Bench, other legal journalism portals, law firms, university law reviews, academic journals, research institutes, specialist legal publishers and reputable archives. Recommend additional websites when they may close a named gap; return domain, rationale, gap and a targeted query. Wikipedia is an encyclopedia-level secondary source: it may be cited as one corroborating source for non-operative historical/contextual facts only when its specific linked reference is independently checked; it is never enough alone and never substitutes for Acts, Gazette notifications, official Constitution text or original judgments. Treat news and analysis similarly as secondary leads. " 
          "Do not search again for a source URL already present unless you are explicitly retrieving a different document/version; "
          "if so, explain that distinction in the query. Prefer primary-source repositories and return no query rather than repeat a failed search. "
          "For each gap, state what exact evidence is missing and what new source would close it. "
          "\\nPRIOR SEARCH HISTORY (do not repeat):\\n" + json.dumps(research.get("queries", []), ensure_ascii=False) +
          "\\nKNOWN SOURCE URLS (do not rediscover):\\n" +
          json.dumps([x.get("url") for x in research.get("results", []) if x.get("url")], ensure_ascii=False) +
          "\\nSOURCES AND CURRENT GAPS (BATCHED DIGEST; full source archive remains in checkpoint):\\n" + json.dumps(research.get("gemini_evidence_digest", {}), ensure_ascii=False))
        review, model = base._generate_json(prompt, "CONSTITUTION_ARTICLE_RESEARCH_REVIEW", task="legal_research")
        if not isinstance(review, dict):
            review = {}
        for field in ("verified_claims","gaps","contradictions","followup_exa_queries"):
            if not isinstance(review.get(field), list):
                _record_validation_warning("research_review_schema", "Research review field missing or malformed; preserved as warning.", {"article": article, "field": field})
                review[field] = []
        review["model_used"] = model
        research["legal_review"] = review
        research["cycle"] = cycle
        research_ready, review_warnings, review_blockers = _research_review_decision(review, research, article)
        review["non_blocking_warnings"] = review_warnings
        review["blocking_findings"] = review_blockers
        if review_warnings:
            for warning in review_warnings:
                _record_validation_warning(
                    "research_" + str(warning.get("type") or "warning"),
                    "Research review issue retained as a non-blocking warning.",
                    {"article": article, "detail": warning.get("detail", "")}
                )
        if research_ready:
            print("CONSTITUTION_RESEARCH_REVIEW_ACCEPTED_WITH_WARNINGS:",
                  "article=", article, "warnings=", len(review_warnings), flush=True)
            if not review_warnings:
                break
        attempted_queries = research.setdefault("queries", [])
        website_queries = _website_followup_queries(review.get("recommended_websites", []))
        review["website_queries_generated"] = website_queries
        queries = _filter_unseen_queries(list(review["followup_exa_queries"]) + website_queries, attempted_queries)
        if not queries:
            _record_validation_warning("research_followup_unavailable", "No new research query was available; proceeding with retained corpus.", {"article": article, "review_blockers": review_blockers})
            state["research"] = research
            sha = save_state(state, sha)
            base.save_checkpoint(f"constitution_article_{article}_research", research)
            break
        research.setdefault("query_log", [])
        new_sources_total = 0
        for query in queries[:5]:
            # Persist the attempted query before network I/O so an interrupted run will not repeat it blindly.
            attempted_queries.append(query)
            research["query_log"].append({
                "cycle": cycle + 1, "query": query, "status": "started",
                "new_source_count": 0
            })
            base.save_checkpoint(f"constitution_article_{article}_research", research)
            state["research"] = research
            sha = save_state(state, sha)
            try:
                found = extract_source_texts(exa_search(query, cycle + 1))
                fresh = _new_source_results(research.get("results", []), found)
                research["results"] = _source_bundle(research.get("results", []) + fresh)
                research["query_log"][-1].update({
                    "status": "completed" if fresh else "no_new_sources",
                    "returned_source_count": len(found),
                    "new_source_count": len(fresh)
                })
                new_sources_total += len(fresh)
            except Exception as exc:
                research["query_log"][-1].update({
                    "status": "failed", "error": str(exc)[:400]
                })
                base.save_checkpoint(f"constitution_article_{article}_research", research)
                state["research"] = research
                sha = save_state(state, sha)
                raise
            base.save_checkpoint(f"constitution_article_{article}_research", research)
            state["research"] = research
            sha = save_state(state, sha)
        research["cycle"] = cycle + 1
        if new_sources_total == 0:
            _record_validation_warning("research_no_new_sources", "Follow-up search returned no new source URLs; proceeding with retained corpus.", {"article": article, "cycle": cycle})
            state["research"] = research
            sha = save_state(state, sha)
            base.save_checkpoint(f"constitution_article_{article}_research", research)
            break
    else:
        _record_validation_warning("research_review_cycles_exhausted", "Research review cycle limit reached; continuing with the latest saved research.", {"article": article})
        state["research"] = research
        sha = save_state(state, sha)
    if not research.get("legal_review", {}).get("research_complete"):
        _record_validation_warning("research_not_marked_complete", "Research was not marked complete; continuing with retained findings.", {"article": article})
    base.save_checkpoint(f"constitution_article_{article}_research", research)

    draft = base.load_checkpoint(f"constitution_article_{article}_episode") or state.get("draft_episode")
    if not isinstance(draft, dict):
        prompt = (f"ROLE: Hindi constitutional educator and scriptwriter. Create one accessible spoken-Hindi episode "
          f"about Article {article} of the Constitution of India. Explain the exact current text, each phrase/clause, "
          "TEACHING STYLE: write like a thoughtful, engaging Hindi teacher and a well-written history/non-fiction book. Build a coherent narrative with context, people, decisions, interesting verified anecdotes and cause/effect. Curiosity and memorable stories are welcome; humour is not required. Do not turn the narration into a research memo, evidence checklist, legal brief or list of citations. Explain naturally and keep listeners oriented. "
          "MULTI-PART RULE: never force the whole Article into one video. Use prior approved Parts and the cumulative coverage map to identify what is already taught. Create only the next coherent learning objective; if meaningful material remains, return it in remaining_learning_objectives and set article_complete=false. There is no maximum Part count. Never repeat a completed Part merely to fill runtime. "
          "historical background, verified amendment history, relevant court interpretation and citizen-facing examples. "
          "CRITICAL DOMAIN SEPARATION: never confuse a historical FACT/EVENT with a court CASE, court JUDGMENT, legal RULE or legal OPINION. "
          "A Constituent Assembly event (what was debated, moved, adopted, amended or voted on) is a historical_event, not a court matter. "
          "Verify it first against the original Constituent Assembly Debates / official parliamentary archival record for that date and Draft Article. "
          "If the original record is genuinely unavailable, use at least TWO independent reputable historical/news/academic secondary reports; do not force a court judgment citation for a historical event. "
          "A court_holding must be supported by the actual judgment text and identify the court, case, date and relevant paragraph/page. "
          "An operative_law claim must be supported by the Constitution, Amendment Act, Gazette or other applicable primary legal text. "
          "A current_fact must use a reliable source appropriate to that fact. An analysis_or_opinion must be labelled as analysis, not stated as a verified fact. "
          "Do not use news reports as the sole authority for current statutory text or a court's holding. Do not treat every historical fact as a legal proposition. "
          "Do not state a violation unless a court has made that finding; label allegations, pending cases and policy debates separately. "
          "AMENDMENT-NUMBER SAFETY: copy each amendment number, year and official Act title exactly from a supplied primary-source record. Never convert amendment numbers to Hindi ordinals from memory or substitute one number for another. If the source says Thirty-sixth Amendment Act, 1975, use छत्तीसवाँ (36वाँ), never छियालीसवाँ (46वाँ). If the exact title is not supported by supplied evidence, omit it and flag an evidence gap. "
          "Every legal claim must map to a URL in the supplied research. Do not fabricate any text, case, date, quote or example. " +
          "SEMANTIC PARAPHRASE RULE: narration is allowed to use natural Hindi synonyms, idioms, changed sentence order, active/passive voice and explanatory wording. " +
          "The source evidence quote is a separate verbatim excerpt from the source; it does NOT have to repeat the narration wording. " +
          "Example: \"गोडसे ने गांधी की हत्या की\" and \"गोडसे ने गांधी का वध किया\" express the same event and must be treated as semantically equivalent when the cited source supports it. " +
          "But \"गांधी ने गोडसे की हत्या की\" reverses the actor and target and must be flagged. " +
          "For every material claim, preserve who did what to whom, event/action, object, date/time, quantities, legal provision, negation, cause/effect and degree of certainty. " +
          "Never require a narration word or phrase to appear verbatim in the source. Judge meaning against the source context, not lexical overlap. "
          f"There is no word-count or duration cap: use the space needed to teach clearly without padding. One episode must have one learning objective; if Article {article} needs more episodes, explicitly list remaining learning objectives "
          f"and keep article_status=in_progress. Do not claim Article {article} is complete unless every required dimension is covered. "
          "Use these exact covered_dimensions keys where supported: official_current_text, clause_explanation, historical_background, "
          "verified_amendment_history, relevant_case_law, citizen_examples, source_traceability. "
          "Do not claim a dimension is covered if it is only briefly mentioned or unsupported. "
          "Return JSON: topic,title,narration,caption,hashtags,seo_keywords,source_urls,learning_objective,covered_dimensions,"
          "remaining_learning_objectives,article_complete,source_notes,evidence_passages. There is NO fixed word limit, minimum length, maximum length, sentence limit or forced runtime. " +
          "EVIDENCE POLICY: research sources and factual/legal verification are required, but screenshots are illustrative supporting visuals, not a mandatory proof clip for every narrated point. evidence_passages may be an empty array. Supply concise, high-value passages only for important legal text, disputed claims, key dates or especially useful historical records. Never invent a quote or locator. "
          "For operative_law use the relevant Constitution/Act/Gazette primary text. For court_holding use the actual judgment, not a news summary. For historical_event (including Constituent Assembly proceedings, dates, debate outcomes and votes), prioritize original Constituent Assembly Debates and official parliamentary archives; if genuinely unavailable, use at least TWO independent reputable historical/news/academic sources. Do not demand a court judgment for a historical event. For current_fact use an appropriate reliable source; for analysis_or_opinion label it clearly and do not present it as fact. Wikipedia may be one of two secondary sources only if its specific inline reference links are independently retrieved and verified. Never use Wikipedia alone to prove a claim. Each item must contain claim_type, claim_text (the exact narration sentence or a concise verbatim claim), source_url (copied from supplied research), source_title, exact_quote (OPTIONAL: if an exact contiguous verbatim excerpt is actually available in the supplied source text, copy it exactly; do not add ellipses or stitch together separate passages; never invent or reconstruct it. If extraction is blocked, partial, or unavailable, use an empty string and explain the gap in evidence_gaps; this must not block semantic review or remove the claim), locator_type (pdf_page, html_heading_or_paragraph, or book_page), locator (exact PDF page number / heading and paragraph / printed page number when known), and screenshot_instruction (what visible passage must be captured). Use the original source page, not a search result, website logo, ad, social preview or generated illustration. Use the closest relevant source passage and locator available. Quote matching is a diagnostic aid: minor extraction, punctuation, spacing, paraphrase or transcription differences must not block an otherwise supported article. Mark uncertain wording in source_notes; keep production moving when the source supports the underlying point. Return evidence_gaps as an array too. " +
          "Write as long as needed for complete, clear understanding; explain every legal term in plain Hindi, use step-by-step examples and context, " +
          "and never omit important detail merely to make the episode shorter. If the Article needs multiple episodes, split by distinct learning objectives " +
          "and clearly state what remains for later episodes. Avoid padding and repetition; completeness and clarity determine length. "
          "source_urls must be copied only from supplied records. Every evidence_passages[].source_url MUST be copied verbatim from one of the supplied research results URLs; never invent, reconstruct, or substitute a different page URL or domain. Every URL used by an evidence passage MUST also appear in source_urls. If the exact supporting page is not present in the supplied research results, do not cite it: request a targeted research follow-up or use another supplied source that actually supports the claim. Do not cite a plausible page merely because its website exists."
          + "\\nPRIOR INDEPENDENT QA REJECTIONS (must correct; do not repeat): " + json.dumps(state.get("last_rejected_draft_issues", []), ensure_ascii=False)
          + "\\nPREVIOUSLY COVERED DIMENSIONS: " + json.dumps(state.get("article_coverage", []), ensure_ascii=False)
          + "\\nPREVIOUS EPISODES: " + json.dumps([{"title":x.get("title"),"learning_objective":x.get("learning_objective")} for x in state.get("episodes",[])], ensure_ascii=False)
          + "\\nRESEARCH REVIEW WARNINGS (editorial hints only; verify before correcting; do not copy into narration):\\n" + json.dumps({"gaps": (research.get("legal_review") or {}).get("gaps", []), "contradictions": (research.get("legal_review") or {}).get("contradictions", [])}, ensure_ascii=False)
          + "\\nVERIFIED RESEARCH (BATCHED EVIDENCE DIGEST):\\n" + json.dumps(research.get("gemini_evidence_digest", {}), ensure_ascii=False))
        draft, model = base._generate_json(prompt, "CONSTITUTION_ARTICLE_WRITER", task="narration")
        # Preserve the raw response before validation so failures remain diagnosable.
        base.save_checkpoint(f"constitution_article_{article}_writer_raw", {
            "article": article, "model_used": model, "draft": draft,
            "research_source_count": len(research.get("results", []))
        })
        _log_draft_evidence_diagnostics(draft, research, "initial_writer")
        # Independent QA first adjudicates claim type and source suitability.
        draft = _validate_episode_draft(draft, research, strict_quotes=False)
        draft["model_used"] = model
        base.save_checkpoint(f"constitution_article_{article}_episode", draft)
        state["draft_episode"] = draft
        sha = save_state(state, sha)

    # Formal QA -> Writer response -> QA recheck. Every memo and content version is a separate checkpoint.
    max_correction_rounds = 3
    for qa_cycle in range(1, max_correction_rounds + 2):
        draft = _validate_episode_draft(draft, research, strict_quotes=False)
        draft_hash = _content_hash(draft)
        base.save_checkpoint(f"constitution_article_{article}_content_v{qa_cycle:02d}", draft)
        qa_prompt = None  # Replaced by bounded, sequential claim-level requests.
        qa, qa_model = _run_batched_claim_qa(draft, research, article, qa_cycle)
        if not isinstance(qa, dict):
            qa = {}
        if not isinstance(qa.get("approved"), bool) or not isinstance(qa.get("issues"), list):
            _record_validation_warning("qa_schema_incomplete", "Independent QA response schema was incomplete; retained as warning.", {"article": article, "qa_cycle": qa_cycle})
            qa["approved"] = False
            qa["issues"] = ["QA response schema incomplete; content retained for review."]
        semantic_ok = _semantic_claim_findings_safe(qa.get("semantic_claim_findings"))
        if not semantic_ok:
            qa["approved"] = False
            qa.setdefault("issues", []).append(
                "Semantic claim audit missing/invalid or identifies an unsupported material claim; correct or qualify it."
            )
        qa["content_sha256"] = draft_hash
        _save_review_record(article, "qa_note", qa_cycle, qa)
        evidence_findings = qa.get("evidence_passage_findings")
        evidence_passages = draft.get("evidence_passages", [])
        evidence_ok = (
            True if not evidence_passages
            else _evidence_findings_approved(evidence_findings, len(evidence_passages))
        )

        # The final reviewer can request its own targeted Exa searches when the
        # supplied bundle is insufficient. Recheck against retrieved source text.
        if not qa["approved"] or not evidence_ok:
            requested = qa.get("followup_exa_queries", [])
            if isinstance(requested, list):
                attempted = research.setdefault("qa_followup_queries", [])
                candidates = [q.strip() for q in requested if isinstance(q, str) and q.strip()]
                new_queries = _filter_unseen_queries(
                    candidates, list(research.get("queries", [])) + attempted
                )
                if new_queries:
                    fresh_total = 0
                    for followup_query in new_queries:
                        attempted.append(followup_query)
                        try:
                            found = extract_source_texts(exa_search(
                                followup_query, int(research.get("cycle", 1)) + qa_cycle
                            ))
                            fresh = _new_source_results(research.get("results", []), found)
                            if fresh:
                                research["results"] = _source_bundle(research.get("results", []) + fresh)
                                fresh_total += len(fresh)
                            print("CONSTITUTION_FINAL_QA_EXA_FOLLOWUP:",
                                  "article=", article, "qa_cycle=", qa_cycle,
                                  "new_sources=", len(fresh), "query=", followup_query[:180],
                                  flush=True)
                        except Exception as exc:
                            print("CONSTITUTION_FINAL_QA_EXA_FOLLOWUP_FAILED:",
                                  "article=", article, "qa_cycle=", qa_cycle,
                                  "query=", followup_query[:160],
                                  "error=", type(exc).__name__, str(exc)[:220], flush=True)
                    if fresh_total:
                        research["gemini_evidence_digest"] = _build_gemini_evidence_digest(
                            research, article, int(research.get("cycle", 1)) + qa_cycle
                        )
                        base.save_checkpoint(f"constitution_article_{article}_research", research)
                        state["research"] = research
                        sha = save_state(state, sha)
                        # Recheck every claim against the expanded source set; never approve a subset.
                        qa, qa_model = _run_batched_claim_qa(draft, research, article, qa_cycle)
                        if not isinstance(qa, dict):
                            qa = {}
                        if not isinstance(qa.get("approved"), bool) or not isinstance(qa.get("issues"), list):
                            _record_validation_warning("qa_recheck_schema_incomplete", "QA Exa recheck schema was incomplete; retained as warning.", {"article": article, "qa_cycle": qa_cycle})
                            qa["approved"] = False
                            qa["issues"] = ["QA recheck schema incomplete; content retained for review."]
                        semantic_ok = _semantic_claim_findings_safe(qa.get("semantic_claim_findings"))
                        if not semantic_ok:
                            qa["approved"] = False
                            qa.setdefault("issues", []).append(
                                "Semantic claim audit missing/invalid or identifies an unsupported material claim; correct or qualify it."
                            )
                        evidence_findings = qa.get("evidence_passage_findings")
                        evidence_ok = (
                            True if not evidence_passages
                            else _evidence_findings_approved(evidence_findings, len(evidence_passages))
                        )
                        qa["exa_followup_source_count"] = fresh_total
                        qa["content_sha256"] = draft_hash
                        _save_review_record(article, "qa_note_exa_recheck", qa_cycle, qa)

        if qa["approved"] and evidence_ok:
            # Evidence metadata is advisory: never make exact-quote matching a production gate.
            draft = _validate_episode_draft(draft, research, strict_quotes=False)
            break
        if qa_cycle > max_correction_rounds:
            _record_validation_warning("qa_correction_limit_reached", "QA correction attempts were exhausted; latest complete draft retained and processing continues.", {"article": article, "issues": [str(x) for x in qa.get("issues", [])][:12]})
            qa["approved"] = False
            qa["verdict"] = "retained_with_warnings"
            state["draft_episode"] = draft
            state["last_rejected_draft_issues"] = [str(x) for x in qa.get("issues", [])][:12]
            base.save_checkpoint(f"constitution_article_{article}_episode", draft)
            sha = save_state(state, sha)
            break
        findings = {"issues": qa.get("issues", []),
                    "unsupported_claims": qa.get("unsupported_claims", []),
                    "corrections_required": qa.get("corrections_required", []),
                    "evidence_passage_findings": evidence_findings if isinstance(evidence_findings, list) else [],
                    "verdict": qa.get("verdict", "")}
        correction_prompt = (f"ROLE: Writer receiving a formal QA return memo for Article {article}. Correct the submitted episode. "
          "Address EVERY material QA issue individually, using only supplied research. Preserve valid paraphrases and natural Hindi; do not change wording merely to imitate a source phrase. For NEEDS_REVIEW, clarify/qualify the claim or add a genuinely supporting source. For UNSUPPORTED, correct the factual/legal meaning or qualify it with the best supported wording; do not silently delete the claim or its narrative context. If reliable evidence truly contradicts it, preserve the original in the QA memo and explain the correction. Never invent legal facts, amendment numbers, dates, cases, quotes or locators. "
          "Preserve valid material. If QA is mistaken, explain why in writer_response and cite exact supplied evidence. "
          "Return strict JSON with corrected_episode (complete original episode object) and writer_response "
          "(items array; each item has qa_item, action [corrected|disputed|cannot_correct], old_text, new_text, source_url, evidence, explanation; plus declaration). "
          "A claim of 'fixed' without exact changed text and source is invalid. writer_response is a separate memo, not narration.\\nQA MEMO:\\n"
          + json.dumps(findings, ensure_ascii=False) + "\\nPREVIOUS CONTENT HASH: " + draft_hash
          + "\\nPREVIOUS CONTENT:\\n" + json.dumps(draft, ensure_ascii=False)
          + "\\nRESEARCH (BATCHED EVIDENCE DIGEST):\\n" + json.dumps(research.get("gemini_evidence_digest", {}), ensure_ascii=False))
        correction, correction_model = base._generate_json(correction_prompt, "CONSTITUTION_ARTICLE_WRITER_CORRECTION", task="narration")
        corrected = correction.get("corrected_episode") if isinstance(correction, dict) else None
        response_note = correction.get("writer_response") if isinstance(correction, dict) else None
        base.save_checkpoint(f"constitution_article_{article}_writer_correction_raw_{qa_cycle:02d}", {
            "article": article, "model_used": correction_model,
            "correction": correction, "research_source_count": len(research.get("results", []))
        })
        _log_draft_evidence_diagnostics(corrected, research, f"correction_{qa_cycle:02d}")
        if not isinstance(corrected, dict) or not isinstance(response_note, dict) or not isinstance(response_note.get("items"), list):
            _record_validation_warning("writer_correction_schema", "Writer correction memo was incomplete; original complete draft retained.", {"article": article, "qa_cycle": qa_cycle})
            qa["approved"] = False
            qa["verdict"] = "retained_with_warnings"
            break
        corrected = _validate_episode_draft(corrected, research, strict_quotes=False)
        corrected["model_used"] = correction_model
        corrected_hash = _content_hash(corrected)
        response_note.update({"model_used": correction_model, "previous_content_sha256": draft_hash,
                              "returned_content_sha256": corrected_hash})
        _save_review_record(article, "writer_response", qa_cycle, response_note)
        if corrected_hash == draft_hash:
            _record_validation_warning("writer_correction_unchanged", "Writer returned unchanged content; original draft retained for further review.", {"article": article, "qa_cycle": qa_cycle})
            qa["approved"] = False
            qa["verdict"] = "retained_with_warnings"
            break
        if findings["issues"] and len(response_note["items"]) < len(findings["issues"]):
            _record_validation_warning("writer_response_incomplete", "Writer memo did not address every QA note; corrected draft retained with open review items.", {"article": article, "qa_cycle": qa_cycle})
            qa["approved"] = False
            qa["verdict"] = "retained_with_warnings"
        draft = corrected
        base.save_checkpoint(f"constitution_article_{article}_episode", draft)
        state["draft_episode"] = draft
        sha = save_state(state, sha)
        print("CONSTITUTION_QA_CORRECTION_SUBMITTED:", article, "round", qa_cycle,
              "old_sha256", draft_hash, "new_sha256", corrected_hash, flush=True)
    else:
        _record_validation_warning("qa_loop_exhausted", "QA loop ended without formal approval; latest complete draft retained.", {"article": article})
        qa = {"approved": False, "verdict": "retained_with_warnings", "issues": []}
    draft["final_qa"] = {**qa, "model_used": qa_model}
    qa_ledger_status = "qa_approved" if draft["final_qa"].get("approved") is True else "retained_with_warnings"
    draft["research_scope"] = f"भारतीय संविधान — अनुच्छेद {article}"
    draft["article_number"] = article
    draft["article_complete"] = bool(draft.get("article_complete")) and not draft.get("remaining_learning_objectives")
    required_dimensions = {"official_current_text", "clause_explanation", "historical_background",
                           "verified_amendment_history", "relevant_case_law", "citizen_examples", "source_traceability"}
    coverage_map = state.setdefault("article_coverage_by_provision", {})
    if article not in coverage_map and article == "1" and state.get("article_coverage"):
        coverage_map[article] = list(state.get("article_coverage", []))
    cumulative_coverage = set(coverage_map.get(article, []))
    cumulative_coverage.update(x for x in (draft.get("covered_dimensions") or []) if isinstance(x, str))
    coverage_map[article] = sorted(cumulative_coverage)
    state["article_coverage"] = sorted(cumulative_coverage)
    missing_dimensions = sorted(required_dimensions - cumulative_coverage)
    draft["remaining_required_dimensions"] = missing_dimensions
    draft["article_complete"] = not missing_dimensions and not draft.get("remaining_learning_objectives")
    # Stable per-Article Part identity makes reruns idempotent and allows unlimited Parts.
    existing_entries = [x for x in state.get("episodes", [])
                        if isinstance(x, dict) and str(x.get("article")) == article]
    draft_hash = _content_hash({
        "title": draft.get("title"), "learning_objective": draft.get("learning_objective"),
        "narration": draft.get("narration"), "covered_dimensions": draft.get("covered_dimensions"),
        "remaining_learning_objectives": draft.get("remaining_learning_objectives"),
    })
    matching_entry = next((x for x in reversed(existing_entries)
                           if x.get("content_sha256") == draft_hash), None)
    if matching_entry is None:
        # Migrate the already QA-approved legacy Article 3 checkpoint/entry instead of
        # falsely treating its recovery as a new Part.
        matching_entry = next((x for x in reversed(existing_entries)
                               if not x.get("part_number") and x.get("title") == draft.get("title")
                               and x.get("learning_objective") == draft.get("learning_objective")), None)
    if matching_entry:
        part_number = int(matching_entry.get("part_number") or 1)
        matching_entry.update({"content_sha256": draft_hash, "part_number": part_number,
                               "status": qa_ledger_status})
    else:
        part_number = max([int(x.get("part_number") or 0) for x in existing_entries] or [0]) + 1
        state["episodes"].append({
            "article": article, "part_number": part_number,
            "episode_id": f"article-{article}-part-{part_number}",
            "title": draft["title"], "learning_objective": draft["learning_objective"],
            "source_urls": draft["source_urls"], "content_sha256": draft_hash,
            "status": qa_ledger_status, "created_at": datetime.now(timezone.utc).isoformat()
        })
    draft["part_number"] = part_number
    draft["episode_id"] = f"article-{article}-part-{part_number}"
    draft["episode_number"] = max(
        max(0, len(state.get("episodes", [])) - (0 if matching_entry else 1)),
        max([int(x.get("episode_number") or 0) for x in state.get("episodes", [])] or [0])
    ) + 1
    draft["content_sha256"] = draft_hash
    episode_entry = matching_entry or state["episodes"][-1]
    episode_entry["episode_number"] = draft["episode_number"]
    if draft["article_complete"]:
        state["article_status"] = "complete"
        state["completed_articles"] = list(dict.fromkeys(state.get("completed_articles", []) + [article]))
    else:
        state["article_status"] = "in_progress"
        state["completed_articles"] = [x for x in state.get("completed_articles", []) if str(x) != article]
    state["research_cycles"] = research.get("cycle", 1)
    state["draft_episode"] = None
    base.save_checkpoint(f"constitution_article_{article}_episode_final", draft)
    save_state(state, sha)
    print(f"CONSTITUTION_ARTICLE_{article}_EPISODE_PROCESSED; QA_STATUS:", qa_ledger_status, "ARTICLE_STATUS:", state["article_status"], flush=True)
    return research, draft
