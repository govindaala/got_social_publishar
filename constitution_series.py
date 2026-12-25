#!/usr/bin/env python3
"""Evidence-first, sequential Constitution of India learning-series research and script stages."""
from __future__ import annotations
import base64, json, os, time
from datetime import datetime, timezone
from pathlib import Path
import requests
import z_image_base_pipeline as base

ROOT = Path(__file__).resolve().parent
STATE_PATH = ROOT / "space_reels_output" / "constitution_progress.json"
STATE_FILE = "data/constitution_progress.json"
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
    url = f"https://api.github.com/repos/{repo}/contents/{STATE_FILE}"
    response = requests.get(url, headers=_headers(), params={"ref": STATE_BRANCH}, timeout=30)
    if response.status_code == 404:
        state = {"series": "Bharatiya Samvidhan", "current_article": "1",
                 "article_status": "in_progress", "completed_articles": [],
                 "episodes": [], "article_coverage": [], "research_cycles": 0, "draft_episode": None, "last_updated": None}
        return state, None
    response.raise_for_status()
    item = response.json()
    state = json.loads(base64.b64decode(item["content"]).decode("utf-8"))
    return state, item.get("sha")

def save_state(state, sha):
    repo = os.getenv("GITHUB_REPOSITORY", "govindaala/got_social_publishar")
    url = f"https://api.github.com/repos/{repo}/contents/{STATE_FILE}"
    state["last_updated"] = datetime.now(timezone.utc).isoformat()
    body = {"message": "Persist Constitution series Article 1 progress",
            "content": base64.b64encode(json.dumps(state, ensure_ascii=False, indent=2).encode()).decode(),
            "branch": STATE_BRANCH}
    if sha: body["sha"] = sha
    response = requests.put(url, headers=_headers(), json=body, timeout=30)
    if response.status_code in (409, 422):
        raise RuntimeError("Constitution progress write conflict; refusing to overwrite another run.")
    response.raise_for_status()
    new_sha = (response.json().get("content") or {}).get("sha")
    print("CONSTITUTION_PROGRESS_PERSISTED:", STATE_FILE, "branch=", STATE_BRANCH, flush=True)
    return new_sha

def exa_search(query, cycle):
    key = os.getenv("EXA_AI", "").strip()
    if not key:
        raise RuntimeError("EXA_AI secret missing; Article 1 legal research cannot continue.")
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

def _source_bundle(results):
    seen = set(); out = []
    for item in results:
        url = item.get("url")
        if url and url not in seen:
            seen.add(url); out.append(item)
    return out

def build_article_episode(history=None):
    state, sha = load_state()
    article = str(state.get("current_article", "1"))
    if article != "1":
        raise RuntimeError("This constitution-series build currently supports Article 1 only; later Articles are blocked until separately implemented and verified.")
    if state.get("article_status") == "complete":
        raise RuntimeError("Article 1 is marked complete. Article 2 must not start until the next sequential Article module is implemented.")
    research = base.load_checkpoint("constitution_article_1_research") or state.get("research")
    if not isinstance(research, dict) or not research.get("results"):
        initial = ("Research the CURRENT and historical text of Article 1 of the Constitution of India. "
          "Prioritize Legislative Department official Constitution editions, India Code, Constitution (Seventh Amendment) Act 1956 and Gazette, "
          "Supreme Court and High Court judgments interpreting Article 1, Constituent Assembly debates, official Parliament records. "
          "Identify every amendment that actually changed Article 1 itself; do not assume an amendment did so merely because it changed the First Schedule. "
          "Return official source URLs and relevant exact paragraphs/pages. Include commencement dates and distinguish Article 1 text from Schedule changes.")
        research = {"article":"1", "results":exa_search(initial, 1), "queries":[initial], "cycle":1}
        base.save_checkpoint("constitution_article_1_research", research)
        state["research"] = research
        sha = save_state(state, sha)
    # The Article 1 debate spans two sittings; retrieve the official 17 September record explicitly.
    debate_17_url = "https://eparlib.sansad.in/bitstream/123456789/763284/1/cad_17-09-1949.pdf"
    if not any(debate_17_url in str(item.get("url", "")) for item in research.get("results", []) if isinstance(item, dict)):
        debate_query = 'site:eparlib.sansad.in/bitstream/123456789/763284/1/cad_17-09-1949.pdf "Article 1" "1671" "Constituent Assembly Debates"'
        research["results"] = _source_bundle(research.get("results", []) + exa_search(debate_query, int(research.get("cycle", 1))))
        research.setdefault("queries", []).append(debate_query)
        base.save_checkpoint("constitution_article_1_research", research)
        state["research"] = research
        sha = save_state(state, sha)
    # Independent legal gap review drives further Exa searches; Gemini never claims it searched.
    first_cycle = max(1, int(research.get("cycle", 1)))
    for review_attempt in range(4):
        cycle = first_cycle + review_attempt
        prompt = ("ROLE: Independent Indian constitutional-law research auditor. Article 1 only. "
          "Use exclusively the supplied Exa source records; do not browse or fill gaps from memory. " 
          "The Article 1 debate spans 17 and 18 September 1949: on 17 September it was reached and adjourned for lack of quorum; on 18 September it continued and Article 1 was adopted. " 
          "Verify both sittings from the official Lok Sabha Secretariat record; do not treat the 18 September transcript alone as the complete two-day record. "
          "Check official current text, historical text, exact amendment history affecting Article 1 (not merely Schedule I), "
          "commencement dates, case law, Constituent Assembly context, and whether each source is primary. "
          "Return strict JSON: verified_claims (array with claim, source_url, exact_support, source_type), "
          "gaps (array), contradictions (array), amendment_findings (array), case_law_findings (array), "
          "followup_exa_queries (array of precise searches), research_complete (boolean). "
          "Do not mark complete if any material legal claim lacks primary-source support. "
          "Never invent citations, cases, amendment effects or paragraph numbers.\\nSOURCES:\\n"
          + json.dumps(research, ensure_ascii=False))
        review, model = base._generate_json(prompt, "CONSTITUTION_ARTICLE_1_REVIEW", task="legal_research")
        for field in ("verified_claims","gaps","contradictions","followup_exa_queries"):
            if not isinstance(review.get(field), list):
                raise ValueError("Legal review schema invalid: " + field)
        review["model_used"] = model
        research["legal_review"] = review
        research["cycle"] = cycle
        if review.get("research_complete") is True and not review["gaps"] and not review["contradictions"]:
            break
        queries = [str(q).strip() for q in review["followup_exa_queries"] if str(q).strip()]
        if not queries:
            state["research"] = research
            sha = save_state(state, sha)
            raise RuntimeError("Article 1 research remains incomplete and Gemini supplied no actionable Exa follow-up queries; refusing to invent missing law.")
        for query in queries[:5]:
            research["results"] = _source_bundle(research["results"] + exa_search(query, cycle + 1))
            research.setdefault("queries", []).append(query)
        research["cycle"] = cycle + 1
        base.save_checkpoint("constitution_article_1_research", research)
        state["research"] = research
        sha = save_state(state, sha)
    else:
        state["research"] = research
        sha = save_state(state, sha)
        raise RuntimeError("Article 1 research did not pass legal completeness within four review cycles; progress remains blocked.")
    if not research.get("legal_review", {}).get("research_complete"):
        raise RuntimeError("Article 1 legal research not complete; production stopped.")
    base.save_checkpoint("constitution_article_1_research", research)

    draft = base.load_checkpoint("constitution_article_1_episode") or state.get("draft_episode")
    if not isinstance(draft, dict):
        prompt = ("ROLE: Hindi constitutional educator and scriptwriter. Create one accessible spoken-Hindi episode "
          "about Article 1 of the Constitution of India. Explain the exact current text, each phrase/clause, "
          "historical background, verified amendment history, relevant court interpretation and citizen-facing examples. "
          "Do not state a violation unless a court has made that finding; label allegations, pending cases and policy debates separately. "
          "Every legal claim must map to a URL in the supplied research. Do not fabricate any text, case, date, quote or example. "
          "There is no word-count or duration cap: use the space needed to teach clearly without padding. One episode must have one learning objective; if Article 1 needs more episodes, explicitly list remaining learning objectives "
          "and keep article_status=in_progress. Do not claim Article 1 is complete unless every required dimension is covered. "
          "Use these exact covered_dimensions keys where supported: official_current_text, clause_explanation, historical_background, "
          "verified_amendment_history, relevant_case_law, citizen_examples, source_traceability. "
          "Do not claim a dimension is covered if it is only briefly mentioned or unsupported. "
          "Return JSON: topic,title,narration,caption,hashtags,seo_keywords,source_urls,learning_objective,covered_dimensions,"
          "remaining_learning_objectives,article_complete,source_notes,evidence_passages. There is NO fixed word limit, minimum length, maximum length, sentence limit or forced runtime. " +
          "EVIDENCE SCREENSHOTS ARE REQUIRED: for each material factual/legal point narrated, provide at least one evidence_passages item linking that exact narration point to its primary source. Each item must contain claim_text (the exact narration sentence or a concise verbatim claim), source_url (copied from supplied research), source_title, exact_quote (verbatim text actually present in supplied source text; never reconstruct or invent), locator_type (pdf_page, html_heading_or_paragraph, or book_page), locator (exact PDF page number / heading and paragraph / printed page number when known), and screenshot_instruction (what visible passage must be captured). Use the original source page, not a search result, website logo, ad, social preview or generated illustration. If the supplied source text does not contain an exact passage or reliable locator, do not invent one: list it in evidence_gaps and keep production blocked until researched. Return evidence_gaps as an array too. " +
          "Write as long as needed for complete, clear understanding; explain every legal term in plain Hindi, use step-by-step examples and context, " +
          "and never omit important detail merely to make the episode shorter. If the Article needs multiple episodes, split by distinct learning objectives " +
          "and clearly state what remains for later episodes. Avoid padding and repetition; completeness and clarity determine length. "
          "source_urls must be copied only from supplied records."
          + "\\nPREVIOUSLY COVERED DIMENSIONS: " + json.dumps(state.get("article_coverage", []), ensure_ascii=False)
          + "\\nPREVIOUS EPISODES: " + json.dumps([{"title":x.get("title"),"learning_objective":x.get("learning_objective")} for x in state.get("episodes",[])], ensure_ascii=False)
          + "\\nVERIFIED RESEARCH:\\n" + json.dumps(research, ensure_ascii=False))
        draft, model = base._generate_json(prompt, "CONSTITUTION_ARTICLE_1_WRITER", task="narration")
        required = ("topic","title","narration","caption","learning_objective")
        if any(not str(draft.get(k,"")).strip() for k in required):
            raise ValueError("Constitution episode missing required field.")
        valid_urls = {x.get("url") for x in research.get("results", [])}
        draft["source_urls"] = [u for u in draft.get("source_urls", []) if u in valid_urls]
        if not draft["source_urls"]:
            raise ValueError("Constitution episode has no traceable source URLs.")
        passages = draft.get("evidence_passages")
        if not isinstance(passages, list) or not passages:
            raise ValueError("Evidence screenshots missing: every episode needs source passages tied to narrated claims.")
        if draft.get("evidence_gaps"):
            raise ValueError("Evidence screenshots blocked by unresolved source passages: " + "; ".join(map(str, draft["evidence_gaps"][:5])))
        valid_source_records = {x.get("url"): x for x in research.get("results", []) if isinstance(x, dict)}
        for index, item in enumerate(passages, 1):
            if not isinstance(item, dict):
                raise ValueError(f"Evidence passage {index} is not a structured object.")
            required_evidence = ("claim_text", "source_url", "source_title", "exact_quote", "locator_type", "locator", "screenshot_instruction")
            missing_evidence = [key for key in required_evidence if not str(item.get(key, "")).strip()]
            if missing_evidence:
                raise ValueError(f"Evidence passage {index} missing: {', '.join(missing_evidence)}")
            if item["source_url"] not in valid_source_records or item["source_url"] not in draft["source_urls"]:
                raise ValueError(f"Evidence passage {index} cites a URL not retained in the verified episode source register.")
            source_text = str(valid_source_records[item["source_url"]].get("text", ""))
            if len(item["exact_quote"]) < 35 or item["exact_quote"] not in source_text:
                raise ValueError(f"Evidence passage {index} quote is not an exact extract from the supplied source text.")
            if item["locator_type"] not in {"pdf_page", "html_heading_or_paragraph", "book_page"}:
                raise ValueError(f"Evidence passage {index} has an unsupported locator_type.")
        draft["model_used"] = model
        base.save_checkpoint("constitution_article_1_episode", draft)
        state["draft_episode"] = draft
        sha = save_state(state, sha)

    qa_prompt = ("ROLE: Independent constitutional-law fact checker, not the writer. Audit every material claim in this Hindi episode "
      "against only the attached research. Check exact Article 1 text, current/historical distinction, amendment scope, commencement, "
      "case citations, paragraph references, examples and source URL traceability. Reject unsupported or overclaimed violation statements. "
      "Also audit every evidence_passages item: the claim must match the narration, exact_quote must be verbatim in the cited retrieved source text, source_url must be a retained source, locator must identify the exact page/heading/paragraph, and screenshot_instruction must request the original source passage with enough surrounding context. Reject fabricated quotations, vague locators, logos, ads, search-result screenshots or AI-generated document imagery. "
      "Return JSON: approved boolean, issues array, unsupported_claims array, corrections_required array, evidence_passage_findings array, verdict. "
      "No hidden reasoning; provide concise defects and source references.\nRESEARCH:\n"
      + json.dumps(research, ensure_ascii=False) + "\nEPISODE:\n" + json.dumps(draft, ensure_ascii=False))
    qa, qa_model = base._generate_json(qa_prompt, "CONSTITUTION_ARTICLE_1_INDEPENDENT_QA", task="qa")
    if not isinstance(qa.get("approved"), bool) or not isinstance(qa.get("issues"), list):
        raise ValueError("Independent constitutional QA schema invalid.")
    if not qa["approved"]:
        raise RuntimeError("Independent constitutional QA rejected Article 1 episode: " + "; ".join(map(str, qa["issues"][:6])))
    if not isinstance(qa.get("evidence_passage_findings"), list) or len(qa["evidence_passage_findings"]) != len(draft.get("evidence_passages", [])):
        raise RuntimeError("Independent QA did not individually review every evidence screenshot passage.")
    if any(not isinstance(x, dict) or x.get("approved") is not True for x in qa["evidence_passage_findings"]):
        raise RuntimeError("Independent QA rejected one or more source passages for on-screen evidence.")
    draft["final_qa"] = {**qa, "model_used": qa_model}
    draft["research_scope"] = "भारतीय संविधान — अनुच्छेद 1"
    draft["article_number"] = "1"
    draft["article_complete"] = bool(draft.get("article_complete")) and not draft.get("remaining_learning_objectives")
    required_dimensions = {"official_current_text", "clause_explanation", "historical_background",
                           "verified_amendment_history", "relevant_case_law", "citizen_examples", "source_traceability"}
    cumulative_coverage = set(state.get("article_coverage", []))
    cumulative_coverage.update(x for x in (draft.get("covered_dimensions") or []) if isinstance(x, str))
    state["article_coverage"] = sorted(cumulative_coverage)
    missing_dimensions = sorted(required_dimensions - cumulative_coverage)
    draft["remaining_required_dimensions"] = missing_dimensions
    draft["article_complete"] = not missing_dimensions and not draft.get("remaining_learning_objectives")
    draft["episode_number"] = len(state.get("episodes", [])) + 1
    state["episodes"].append({"article":"1","title":draft["title"],
       "learning_objective":draft["learning_objective"],"source_urls":draft["source_urls"],
       "status":"qa_approved","created_at":datetime.now(timezone.utc).isoformat()})
    if draft["article_complete"]:
        state["article_status"] = "complete"
        state["completed_articles"] = sorted(set(state.get("completed_articles",[]) + ["1"]))
    else:
        state["article_status"] = "in_progress"
    state["research_cycles"] = research.get("cycle", 1)
    state["draft_episode"] = None
    save_state(state, sha)
    print("CONSTITUTION_ARTICLE_1_EPISODE_QA_APPROVED; ARTICLE_STATUS:", state["article_status"], flush=True)
    return research, draft
