#!/usr/bin/env python3
"""Produce evidence-first Hindi Constitution of India learning episodes."""
from __future__ import annotations
import argparse, json, os, re, sys, time, random
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
import requests
from google import genai
from google.genai import types
from model_watchdog import run_with_heartbeat

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "space_reels_output"
NASA_SEARCH = "https://images-api.nasa.gov/search"
NASA_ASSET = "https://images-api.nasa.gov/asset/"
EXA_SEARCH = "https://api.exa.ai/search"
BRAVE_WEB_SEARCH = "https://search.brave.com"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "GOT-SpaceReels/1.0 (research and education)"})

CHECKPOINT_BRANCH = os.getenv("GITHUB_CHECKPOINT_BRANCH", "constitution-series-checkpoints").strip()
CHECKPOINT_RUN_ID = os.getenv("GITHUB_RUN_ID", "").strip()

def _checkpoint_local_path(name: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", str(name))
    return OUT / "checkpoints" / f"{safe}.json"

def _checkpoint_name(name: str) -> str:
    """Namespace durable checkpoints by Facebook Page for independent series runs."""
    if os.getenv("GOT_SERIES_PAGE_ISOLATION", "").strip().lower() not in {"1", "true", "yes", "on"}:
        return name
    page = str(os.getenv("FB_PAGE_ID", "")).strip()
    default_page = "116287034717040"
    if not page or page == default_page:
        return name  # Preserve existing production checkpoints for the current Page.
    import re
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", page).strip("_")
    if not safe:
        raise ValueError("Facebook Page ID cannot be converted into a safe checkpoint namespace.")
    return f"page_{safe}_{name}"


_CHECKPOINT_TREE_CACHE = {}

def _latest_checkpoint_paths(paths, filename):
    """Return matching run-scoped checkpoint paths newest-first."""
    import re
    pattern = re.compile(r"^runs/(\d+)/" + re.escape(filename) + r"$")
    matches = []
    for path in paths or []:
        match = pattern.match(str(path))
        if match:
            matches.append((int(match.group(1)), str(path)))
    return [path for _, path in sorted(matches, reverse=True)]


def _checkpoint_paths_from_branch(repository, token, filename):
    """Find prior-run checkpoints on the durable branch, cached for this run."""
    api = f"https://api.github.com/repos/{repository}"
    cache_key = (repository, CHECKPOINT_BRANCH)
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    if cache_key not in _CHECKPOINT_TREE_CACHE:
        ref = requests.get(f"{api}/git/ref/heads/{CHECKPOINT_BRANCH}", headers=headers, timeout=30)
        if ref.status_code == 404:
            _CHECKPOINT_TREE_CACHE[cache_key] = []
        else:
            ref.raise_for_status()
            tree_sha = ref.json().get("object", {}).get("sha")
            if not tree_sha:
                raise RuntimeError("Checkpoint branch ref did not return a tree commit SHA.")
            tree = requests.get(f"{api}/git/trees/{tree_sha}", headers=headers,
                                params={"recursive": "1"}, timeout=45)
            tree.raise_for_status()
            payload = tree.json()
            if payload.get("truncated"):
                raise RuntimeError("Checkpoint branch tree is truncated; refusing incomplete checkpoint discovery.")
            _CHECKPOINT_TREE_CACHE[cache_key] = [
                item.get("path", "") for item in payload.get("tree", [])
                if item.get("type") == "blob"
            ]
    return _latest_checkpoint_paths(_CHECKPOINT_TREE_CACHE[cache_key], filename)


def load_checkpoint(name: str):
    """Load current-run or latest prior-run checkpoint from the durable branch."""
    name = _checkpoint_name(name)
    local = _checkpoint_local_path(name)
    token = (os.getenv("GH_HISTORY_TOKEN") or os.getenv("GITHUB_TOKEN") or "").strip()
    repository = os.getenv("GITHUB_REPOSITORY", "").strip()
    if token and repository:
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28"}
        paths = []
        if CHECKPOINT_RUN_ID:
            paths.append(f"runs/{CHECKPOINT_RUN_ID}/{local.name}")
        try:
            paths.extend(path for path in _checkpoint_paths_from_branch(repository, token, local.name)
                         if path not in paths)
            for path in paths:
                url = f"https://api.github.com/repos/{repository}/contents/{path}"
                response = requests.get(url, headers=headers,
                    params={"ref": CHECKPOINT_BRANCH}, timeout=30)
                if response.status_code == 404:
                    continue
                response.raise_for_status()
                import base64
                value = json.loads(base64.b64decode(response.json()["content"]).decode("utf-8"))
                local.parent.mkdir(parents=True, exist_ok=True)
                local.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
                run_match = re.match(r"runs/(\d+)/", path)
                restored_run = run_match.group(1) if run_match else "unknown"
                print("CHECKPOINT_RESTORED_FROM_GITHUB:", name, "run", restored_run, flush=True)
                return value
        except Exception as exc:
            print("CHECKPOINT_REMOTE_READ_WARNING:", name, type(exc).__name__, str(exc)[:180], flush=True)
    if local.is_file():
        try:
            value = json.loads(local.read_text(encoding="utf-8"))
            print("CHECKPOINT_RESTORED_LOCAL:", name, flush=True)
            return value
        except Exception as exc:
            print("CHECKPOINT_LOCAL_READ_WARNING:", name, type(exc).__name__, str(exc)[:180], flush=True)
    return None


def save_checkpoint(name: str, value) -> None:
    """Atomically save a stage and mirror it to a run-scoped GitHub branch."""
    import base64
    name = _checkpoint_name(name)
    local = _checkpoint_local_path(name)
    local.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2)
    temporary = local.with_suffix(".json.tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(local)
    token = (os.getenv("GH_HISTORY_TOKEN") or os.getenv("GITHUB_TOKEN") or "").strip()
    repository = os.getenv("GITHUB_REPOSITORY", "").strip()
    if not (token and repository and CHECKPOINT_RUN_ID):
        return
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    api = f"https://api.github.com/repos/{repository}"
    try:
        ref = requests.get(f"{api}/git/ref/heads/{CHECKPOINT_BRANCH}", headers=headers, timeout=30)
        if ref.status_code == 404:
            main_ref = requests.get(f"{api}/git/ref/heads/main", headers=headers, timeout=30)
            main_ref.raise_for_status()
            created = requests.post(f"{api}/git/refs", headers=headers,
                json={"ref": f"refs/heads/{CHECKPOINT_BRANCH}", "sha": main_ref.json()["object"]["sha"]},
                timeout=30)
            if created.status_code not in (201, 422):
                created.raise_for_status()
        elif not ref.ok:
            ref.raise_for_status()
        path = f"runs/{CHECKPOINT_RUN_ID}/{local.name}"
        content_url = f"{api}/contents/{path}"
        existing = requests.get(content_url, headers=headers, params={"ref": CHECKPOINT_BRANCH}, timeout=30)
        sha = existing.json().get("sha") if existing.status_code == 200 else None
        if existing.status_code not in (200, 404):
            existing.raise_for_status()
        body = {"message": f"checkpoint: {CHECKPOINT_RUN_ID} {name}",
                "content": base64.b64encode(payload.encode("utf-8")).decode("ascii"),
                "branch": CHECKPOINT_BRANCH}
        if sha: body["sha"] = sha
        written = requests.put(content_url, headers=headers, json=body, timeout=30)
        written.raise_for_status()
        print("CHECKPOINT_PERSISTED_TO_GITHUB:", name, "run", CHECKPOINT_RUN_ID, flush=True)
    except Exception as exc:
        print("CHECKPOINT_REMOTE_WRITE_WARNING:", name, type(exc).__name__, str(exc)[:220], flush=True)



def get_json(url: str, **kwargs):
    last = None
    for attempt in range(3):
        try:
            response = SESSION.get(url, timeout=45, **kwargs)
            response.raise_for_status()
            return response.json()
        except requests.HTTPError as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (403, 429):
                raise
            last = exc
            print("HTTP_GET_RETRY:", attempt + 1, type(exc).__name__, str(exc)[:160], flush=True)
            if attempt < 2: time.sleep(10)
        except Exception as exc:
            last = exc
            print("HTTP_GET_RETRY:", attempt + 1, type(exc).__name__, str(exc)[:160], flush=True)
            if attempt < 2: time.sleep(10)
    raise RuntimeError(f"GET failed after 3 attempts: {url}") from last


def choose_political_scope(history: list[dict] | None = None):
    """Retired legacy political workflow; Constitution series uses constitution_series.py."""
    raise RuntimeError("Political topic selection is disabled; Article sequence is controlled by Constitution progress.")
def exa_topic(history: list[dict], selected_branch: dict | None = None):
    """Retired legacy political workflow; Constitution series uses constitution_series.py."""
    raise RuntimeError("Legacy political Exa search is disabled; use Constitution Article research.")
def _gemini_client():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is missing.")
    # Bound one accepted-but-slow request to two minutes. Disable hidden SDK retries
    # so the explicit three-attempt/10-second policy below remains deterministic.
    http_options = types.HttpOptions(
        timeout=120000,
        retry_options=types.HttpRetryOptions(attempts=1),
    )
    return genai.Client(api_key=key, http_options=http_options)


def _model_routes(task: str) -> list[tuple[str, str]]:
    """Use only the two requested Gemini models, always in the same order."""
    return [
        ("gemini", "gemini-3.5-flash"),
        ("gemini", "gemini-3.5-flash-lite"),
    ]

def _generate_json(prompt: str, label: str, task: str = "visual") -> tuple[dict, str]:
    """Try each configured model three times, then fail visibly instead of looping forever.

    Callers checkpoint each stage, so a later workflow run resumes this stage without
    restarting completed research, FLUX, Chatterbox or rendering work.
    """
    if not os.getenv("GEMINI_API_KEY", "").strip():
        raise RuntimeError("GEMINI_API_KEY is missing; both configured routes use Gemini.")
    routes = _model_routes(task)
    print(f"MODEL_{label}_CYCLE_START:", 1, "task", task, "models",
          ",".join(model for _, model in routes), flush=True)
    for route_index, (provider, model) in enumerate(routes):
        for attempt in range(1, 4):
            client = None
            try:
                client = _gemini_client()
                result = run_with_heartbeat(
                    lambda: client.models.generate_content(
                        model=model, contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            thinking_config=types.ThinkingConfig(thinking_level="high"),
                        ),
                    ),
                    label=label,
                    model=model,
                )
                raw = (result.text or "").strip()
                if not raw:
                    raise ValueError("Model returned an empty response.")
                parsed = json.loads(raw)
                if not isinstance(parsed, dict):
                    raise ValueError("Model response JSON must be an object.")
                print(f"MODEL_{label}_SUCCESS:", provider, model, "attempt", attempt,
                      "task", task, flush=True)
                return parsed, model
            except Exception as exc:
                response = getattr(exc, "response", None)
                status = (getattr(response, "status_code", None) or getattr(exc, "code", None)
                          or getattr(exc, "status_code", None) or getattr(exc, "status", None))
                print(f"MODEL_{label}_FAILED:", model, "attempt", attempt,
                      "of 3", "status", status, type(exc).__name__, str(exc)[:220], flush=True)
                if attempt < 3 or route_index < len(routes) - 1:
                    print(f"MODEL_{label}_RETRY_WAIT: 10 seconds before next attempt/route", flush=True)
                    time.sleep(10)
            finally:
                if client is not None:
                    close = getattr(client, "close", None)
                    if callable(close):
                        try: close()
                        except Exception as close_exc:
                            print("GEMINI_CLIENT_CLOSE_WARNING:", type(close_exc).__name__,
                                  str(close_exc)[:160], flush=True)
        print(f"MODEL_{label}_SWITCHING_MODEL:", model, "after 3 attempts", flush=True)
    raise RuntimeError(
        f"All configured model routes failed for {label}/{task}; three attempts per model were exhausted. "
        "Completed checkpoints are preserved."
    )

def review_research(research: dict):
    """Retired legacy political workflow; Constitution series uses constitution_series.py."""
    raise RuntimeError("Legacy political research review is disabled; use Constitution legal research review.")
def _normal_topic(value: str) -> str:
    stopwords = {
        "the", "and", "for", "with", "from", "into", "new", "latest", "study",
        "research", "scientists", "science", "discovery", "breakthrough", "reveals",
        "finds", "found", "a", "an", "of", "in", "on", "to", "by", "is", "are",
        "how", "what", "why", "this", "that", "का", "की", "के", "में", "से", "और",
        "एक", "नया", "नई", "नए", "द्वारा", "है", "हैं", "पर", "को", "विज्ञान",
        "अध्ययन", "खोज", "शोध", "भौतिकी", "जीवविज्ञान", "रसायन", "चिकित्सा",
        "जलवायु", "अंतरिक्ष", "खगोल", "ऊर्जा", "रोबोटिक्स", "गणित", "biology",
        "physics", "chemistry", "medicine", "climate", "space", "astronomy",
        "energy", "robotics", "mathematics", "materials", "artificial", "intelligence"
    }
    words = re.findall(r"[a-z0-9]+|[\\u0900-\\u097f]+", (value or "").casefold())
    return " ".join(x for x in words if x not in stopwords and len(x) > 1)


def _normalized_source_urls(values) -> set[str]:
    output = set()
    for value in values or []:
        parsed = urlparse(str(value).strip())
        if parsed.scheme and parsed.netloc:
            output.add((parsed.netloc.casefold() + parsed.path.rstrip("/")).casefold())
    return output


def _topic_is_duplicate(topic: str, history: list[dict] | list[str],
                        title: str = "", source_urls=None) -> bool:
    current_text = (str(topic or "") + " " + str(title or "")).strip()
    normalized = _normal_topic(current_text)
    current = set(normalized.split())
    current_urls = _normalized_source_urls(source_urls)
    if not current and not current_urls: return False
    for item in history:
        if isinstance(item, str):
            old_topic, old_title, old_urls = item, "", []
        else:
            old_topic = str(item.get("topic", ""))
            old_title = str(item.get("title", ""))
            old_urls = item.get("source_urls", [])
        old_text = (old_topic + " " + old_title).strip()
        old_normalized = _normal_topic(old_text)
        previous = set(old_normalized.split())
        shared = len(current & previous)
        overlap = shared / max(1, min(len(current), len(previous)))
        jaccard = shared / max(1, len(current | previous))
        shared_urls = current_urls & _normalized_source_urls(old_urls)
        if (normalized and normalized == old_normalized) or shared_urls or (
            shared >= 3 and overlap >= 0.70 and jaccard >= 0.45
        ):
            print("PUBLISHED_TOPIC_DUPLICATE_BLOCKED:", current_text, "matches", old_text,
                  "shared_source_urls=", len(shared_urls), flush=True)
            return True
    return False


def make_script(research: dict, history: list[dict]):
    """Retired legacy political workflow; Constitution series uses constitution_series.py."""
    raise RuntimeError("Legacy political satire writer is disabled; use Constitution episode writer.")
def _fallback_visual_plan(script: dict, research: dict) -> dict:
    """Create a useful, shot-level fallback storyboard without model access."""
    narration = str(script.get("narration", "")).strip()
    sentences = [x.strip() for x in re.split(r"(?<=[।?!])\s*", narration) if x.strip()]
    if not sentences:
        sentences = [narration or str(script.get("title", "Science discovery"))]
    topic = str(script.get("topic") or script.get("title") or "science research").strip()
    title = next((str(x.get("title","")).strip() for x in research.get("results",[]) if isinstance(x,dict) and x.get("title")), topic)
    count = max(5, min(30, (len(sentences)+2)//3))
    scenes=[]
    for i in range(count):
        a=round(i*len(sentences)/count); b=round((i+1)*len(sentences)/count)
        excerpt=" ".join(sentences[a:b]).strip() or sentences[min(a,len(sentences)-1)]
        kind="video" if i < max(1,min(5,round(count*.2))) else "image"
        query=f"{topic} {title} scientific research"
        scenes.append({
            "scene_no":i+1,"narration_excerpt":excerpt,"asset_type":kind,
            "visual_description":f"Illustrative constitutional educational visual directly explaining: {excerpt[:220]}",
            "duration_seconds":6,"illustrative":True,
            "shots":[{
                "shot_id":f"{i+1:02d}A","script_text":excerpt,"duration_seconds":6,
                "asset_type":kind,"visual_description":f"Clear, literal constitutional educational visual for {excerpt[:180]}",
                "search_queries":[query, f"{topic} public administration illustration", f"{topic} public policy infographic"],
                "preferred_sources":["Wikimedia Commons","Openverse","Pexels","Pixabay","NIH"],
                "fallback_queries":[f"{topic} educational animation",f"{topic} microscopy"],
                "motion":"slow_zoom_in" if kind=="image" else "steady_motion",
                "overlay_text":""
            }]
        })
    return {"scenes":scenes,"image_search_queries":[x["shots"][0]["search_queries"][0] for x in scenes if x["asset_type"]=="image"],
            "video_search_queries":[x["shots"][0]["search_queries"][0] for x in scenes if x["asset_type"]=="video"],
            "fallback_search_queries":[f"{topic} government policy editorial visuals",f"{topic} public infrastructure",f"{topic} scientific illustration"],
            "model_used":"local_storyboard_fallback","fallback_reason":"Gemini storyboard unavailable or invalid"}


def _normalize_visual_plan(plan: dict) -> dict:
    """Normalize Gemini's scene/shot JSON into a stable machine-readable schema."""
    normalized=[]
    for scene_index, raw in enumerate(plan.get("scenes",[]),1):
        if not isinstance(raw,dict): continue
        scene=dict(raw); scene_no=int(scene.get("scene_no") or scene_index)
        raw_shots=scene.get("shots")
        if not isinstance(raw_shots,list) or not raw_shots:
            raw_shots=[{
                "shot_id":f"{scene_no:02d}A","script_text":scene.get("narration_excerpt",""),
                "duration_seconds":scene.get("duration_seconds",5),"asset_type":scene.get("asset_type","image"),
                "visual_description":scene.get("visual_description",""),
                "search_queries":[scene.get("search_query","")]+list(scene.get("alternate_search_queries") or []),
                "preferred_sources":scene.get("preferred_sources",[]),
                "fallback_queries":scene.get("fallback_search_queries",[]),
                "motion":scene.get("motion","slow_zoom_in"),"overlay_text":scene.get("overlay_text","")
            }]
        shots=[]
        for shot_index, raw_shot in enumerate(raw_shots,1):
            if not isinstance(raw_shot,dict): continue
            shot=dict(raw_shot); kind=str(shot.get("asset_type") or scene.get("asset_type") or "image").lower()
            if kind not in {"image","video"}: kind="image"
            queries=shot.get("search_queries")
            if not isinstance(queries,list): queries=[shot.get("search_query","")]+list(shot.get("alternate_search_queries") or [])
            queries=list(dict.fromkeys(str(q).strip() for q in queries if str(q).strip()))
            if not queries:
                raise ValueError(f"Scene {scene_no} shot {shot_index} has no search query.")
            shot.update({"shot_id":str(shot.get("shot_id") or f"{scene_no:02d}{chr(64+shot_index)}"),
                         "asset_type":kind,"search_queries":queries[:6],
                         "duration_seconds":max(1.0,min(20.0,float(shot.get("duration_seconds") or 5))),
                         "visual_description":str(shot.get("visual_description") or scene.get("visual_description") or ""),
                         "preferred_sources":shot.get("preferred_sources") if isinstance(shot.get("preferred_sources"),list) else [],
                         "fallback_queries":shot.get("fallback_queries") if isinstance(shot.get("fallback_queries"),list) else [],
                         "motion":str(shot.get("motion") or "slow_zoom_in"),
                         "overlay_text":str(shot.get("overlay_text") or "")})
            shots.append(shot)
        if not shots: continue
        scene.update({"scene_no":scene_no,"shots":shots,
                      "asset_type":shots[0]["asset_type"],
                      "search_query":shots[0]["search_queries"][0],
                      "alternate_search_queries":shots[0]["search_queries"][1:]})
        normalized.append(scene)
    if not normalized: raise ValueError("Storyboard has no valid scenes or shots.")
    plan["scenes"]=normalized
    plan["image_search_queries"]=[q for sc in normalized for sh in sc["shots"] if sh["asset_type"]=="image" for q in sh["search_queries"][:1]]
    plan["video_search_queries"]=[q for sc in normalized for sh in sc["shots"] if sh["asset_type"]=="video" for q in sh["search_queries"][:1]]
    plan.setdefault("fallback_search_queries",[])
    return plan


def make_visual_plan(script: dict, research: dict, correction: str = "") -> dict:
    cached = load_checkpoint("visual_plan")
    if isinstance(cached, dict) and cached.get("scenes"):
        print("VISUAL_PLAN_SKIPPED: completed checkpoint already exists", flush=True)
        return cached
    prompt = (
        "आप भारतीय संविधान की हिंदी शैक्षिक वीडियो के visual director हैं। स्वीकृत narration का अर्थ, क्रम या तथ्य न बदलें। 9:16 portrait 1080x1920 Reel video के लिए हर scene को जरूरत के अनुसार 1-4 छोटे shots में बाँटें। इस pipeline में FLUX से AI-generated visuals बनते हैं; इसलिए किसी काल्पनिक अखबार, वेबसाइट, टीवी स्क्रीन, headline, logo, दस्तावेज़, quote या screenshot को असली स्रोत-साक्ष्य की तरह चित्रित न करें। किसी AI image को वास्तविक घटना या वास्तविक फोटो बताने का संकेत न दें। हर shot में narration के विचार को साफ समझाने वाला मौलिक illustrative visual दें—जैसे 3D cutaway cross-section, isometric educational diagram, simple infographic-style composition, symbolic editorial illustration या साफ 3D concept art। सरकारी इमारत, सार्वजनिक infrastructure, policy-related objects और आम नागरिकों के गैर-पहचान योग्य दृश्य तभी दिखाएं जब narration से उनका सीधा संबंध हो। किसी व्यक्ति की गलत या भ्रामक likeness न बनाएं। AI image के अंदर कोई text, caption, subtitle, watermark, logo या readable lettering बिल्कुल न रखें; वीडियो render में भी कोई title, caption, subtitle, attribution label या अन्य text overlay न जोड़ें; स्रोत का प्रमाण केवल वास्तविक article-page screenshot के रूप में दिखाएं। दृश्य शोध में दिए तथ्य से मेल खाएं, उन्हें बढ़ा-चढ़ाकर या उल्टा न दिखाएं। हर scene में scene_no, narration_excerpt और shots दें। हर shot में ये अनिवार्य fields हों: shot_id, script_text, duration_seconds, asset_type (image), visual_description, search_queries (2-4 छोटे English visual-description queries; प्रत्येक 2-6 शब्द), preferred_sources, fallback_queries (कम से कम 2), motion और overlay_text (खाली string)। एक ही दृश्य की पुनरावृत्ति न करें; narration के अलग-अलग beats के लिए अलग दृश्य-रूपक चुनें। हर frame में एक मुख्य वास्तविक स्रोत-दस्तावेज़ या एक explanatory visual रखें; collage न बनाएं। दस्तावेज़ का पूरा जरूरी संदर्भ और अक्षर पठनीय रखें। JSON object लौटाएँ; कोई markdown fence नहीं। Approved script: " + json.dumps(script, ensure_ascii=False) +
        "\\nResearch: " + json.dumps(research, ensure_ascii=False) +
        (("\\nSchema correction: " + correction) if correction else "")
    )
    last = None
    for attempt in range(1, 4):
        try:
            prompt += "\nVISUAL DIRECTOR CHECKLIST: Plan visuals in narration order. For each shot, identify the exact spoken beat, the main subject, what the viewer should understand in one glance, and a fresh composition. Prefer explanatory diagrams and symbolic editorial visuals over generic stock-photo descriptions. Use visual metaphors only when their meaning is clear and fair. Keep every image free of text and fabricated evidence. Use one main source document or one explanatory visual per frame; never make a collage. Keep document text and page context legible. Do not omit any important narration beat. Assign each shot a visual_purpose: named_person_context, source_evidence_context, explanatory_visual, or atmosphere. If the narration names a real public leader or describes a specific meeting/interaction, search for an authentic, context-matched photograph of that exact person/event; include the exact names and event in search_queries, and never substitute an unrelated politician or generic crowd. A real leader photo is documentary context, not decoration. Never generate or fabricate a real leader likeness, a meeting, a handshake, or a historical event with FLUX. If authentic matching footage/photo is unavailable, use a clearly symbolic non-identifiable explanatory illustration instead. For factual claims, the authentic article-page screenshot is evidence context; never create fake headlines, fake article pages or AI evidence. A large number of unrelated downloaded assets must not count as coverage; every shot needs a semantically matching asset.\n";
            raw, model = _generate_json(prompt, "VISUAL_PLAN", task="storyboard")
            if isinstance(raw, list): raw = {"scenes": raw}
            if not isinstance(raw, dict): raise ValueError("Storyboard must be a JSON object.")
            plan = _normalize_visual_plan(raw)
            plan["model_used"] = model
            save_checkpoint("visual_plan", plan)
            return plan
        except Exception as exc:
            last = exc
            print("VISUAL_PLAN_VALIDATION_RETRY:", attempt, type(exc).__name__, str(exc)[:180], flush=True)
            prompt += "\\nSchema correction: every scene needs shots; every shot needs 2-4 short search_queries and required fields."
    raise RuntimeError("Gemini did not return a valid storyboard after 3 schema-correction prompts; prior checkpoints remain saved.") from last

def load_published_history():
    """Retired legacy political workflow; Constitution series uses constitution_series.py."""
    raise RuntimeError("Political topic history is retired; Constitution progress has its own state file.")
def record_topic_selection(script: dict, research: dict):
    """Retired legacy political workflow; Constitution series uses constitution_series.py."""
    raise RuntimeError("Political topic history is retired; use Constitution progress.")
def record_published_topic(script: dict, research: dict):
    """Retired legacy political workflow; Constitution series uses constitution_series.py."""
    raise RuntimeError("Political topic history is retired; use Constitution progress.")
def qa_script(script: dict, research: dict):
    """Retired legacy political workflow; Constitution series uses constitution_series.py."""
    raise RuntimeError("Legacy political satire QA is disabled; use independent Constitution QA.")
def discover_unique_script(published_history: list[dict] | None = None) -> tuple[dict, dict]:
    """Run the Constitution of India sequential Article workflow; political topic flow is retired."""
    from constitution_series import build_article_episode
    return build_article_episode(published_history or [])

def nasa_items(query: str, media_type: str, page: int = 1):
    data = get_json(NASA_SEARCH, params={"q": query, "media_type": media_type, "page_size": 100, "page": page})
    collection = data.get("collection", {})
    return collection.get("items", []), int(collection.get("metadata", {}).get("total_pages", 1) or 1)


def nasa_video_download(item: dict, destination: Path) -> dict | None:
    data = item.get("data", [{}])[0]
    nasa_id = data.get("nasa_id")
    if not nasa_id:
        return None
    manifest = get_json(NASA_ASSET + requests.utils.quote(nasa_id, safe=""))
    urls = manifest.get("collection", {}).get("items", [])
    candidates = [x.get("href", "") for x in urls if str(x.get("href","")).lower().split("?")[0].endswith(".mp4")]
    for url in candidates:
        try:
            with SESSION.get(url, stream=True, timeout=120) as response:
                response.raise_for_status()
                size = 0
                with destination.open("wb") as handle:
                    for chunk in response.iter_content(1024 * 1024):
                        if chunk:
                            handle.write(chunk); size += len(chunk)
                if size > 100_000:
                    return {"nasa_id": nasa_id, "title": data.get("title",""), "url": url,
                            "bytes": size, "media_type": "video", "source": "NASA Image and Video Library",
                            "rights_note": "NASA media; verify embedded third-party credits before reuse."}
                destination.unlink(missing_ok=True)
        except Exception as exc:
            print("NASA_VIDEO_DOWNLOAD_FAILED:", type(exc).__name__, flush=True)
            destination.unlink(missing_ok=True)
    return None


def _terms(text: str) -> set[str]:
    return {x.lower() for x in re.findall(r"[a-z0-9]{3,}|[\u0900-\u097f]{3,}", text or "")}


def _relevance(title: str, description: str, queries: list[str]) -> float:
    haystack = _terms((title or "") + " " + (description or ""))
    # Score against the best matching individual search phrase. Combining every
    # phrase into one giant denominator unfairly penalizes relevant niche assets.
    phrase_scores = []
    for query in queries:
        terms = _terms(query)
        if terms:
            phrase_scores.append(len(haystack & terms) / len(terms))
    return max(phrase_scores, default=0.0)


def _image_candidate_rejection(url: str, title: str = "", description: str = "",
                               query: str = "", width: int = 0, height: int = 0) -> str | None:
    """Reject decorative, advertising, low-information and off-topic image candidates."""
    from urllib.parse import urlparse
    url_text = str(url or "").casefold()
    label = (str(title or "") + " " + str(description or "")).casefold()
    combined = url_text + " " + label
    blocked = (
        "logo", "logotype", "favicon", "sprite", "avatar", "icon", "brandmark",
        "advert", "advertisement", "adserver", "doubleclick", "googlesyndication",
        "adsystem", "tracking-pixel", "pixel.gif", "promo-banner", "cookie-banner",
        "masthead", "site-header", "social-share", "newsletter", "sponsor",
    )
    if any(term in combined for term in blocked):
        return "decorative_or_advertising_asset"
    host = urlparse(url_text).netloc
    if any(term in host for term in ("doubleclick", "googlesyndication", "adservice", "adserver")):
        return "advertising_host"
    if width and height:
        ratio = width / max(1, height)
        if width < 320 or height < 180:
            return "image_dimensions_below_content_threshold"
        if ratio > 3.2 or ratio < 0.30:
            return "banner_or_strip_aspect_ratio"
    if query:
        query_terms = _terms(query)
        label_terms = _terms(str(title or "") + " " + str(description or ""))
        meaningful = {x for x in query_terms if len(x) >= 4}
        if meaningful:
            if not label_terms:
                return "missing_descriptive_image_label"
            overlap = len(meaningful & label_terms) / len(meaningful)
            if not (meaningful & label_terms) or overlap < 0.10:
                return "no_textual_topic_match"
    return None


def _download_media(url: str, destination: Path, media_type: str, max_bytes: int) -> dict | None:
    """Download and lightly validate a real media file; no browser/search-page captures."""
    import hashlib
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_suffix(destination.suffix + ".part")
    dimensions = None
    try:
        with SESSION.get(url, stream=True, timeout=(20, 90), allow_redirects=True) as response:
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").split(";")[0].lower()
            total = 0
            with temp.open("wb") as handle:
                for chunk in response.iter_content(1024 * 512):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"media exceeds {max_bytes} byte safety limit")
                    handle.write(chunk)
        if total < 8_000:
            raise ValueError("downloaded media is too small")
        if media_type == "image":
            from PIL import Image
            with Image.open(temp) as image:
                image.verify()
            with Image.open(temp) as image:
                if image.width < 160 or image.height < 120:
                    raise ValueError("image dimensions are too small")
                dimensions = [image.width, image.height]
                ext = (image.format or "").lower()
                ext = {"jpeg": ".jpg", "png": ".png", "webp": ".webp", "gif": ".gif"}.get(ext, "")
                if not ext:
                    raise ValueError("unsupported image format")
        else:
            with temp.open("rb") as handle:
                head = handle.read(32)
            if not (b"ftyp" in head or head.startswith(b"\x1aE\xdf\xa3") or head.startswith(b"OggS")):
                if not content_type.startswith("video/"):
                    raise ValueError("download is not recognized as a video file")
            path_ext = Path(urlparse(url).path).suffix.lower()
            ext = path_ext if path_ext in {".mp4", ".m4v", ".webm", ".ogv", ".mov"} else ".mp4"
        digest = hashlib.sha256(temp.read_bytes()).hexdigest()
        destination = destination.with_suffix(ext)
        temp.replace(destination)
        return {
            "file": str(destination.relative_to(ROOT)),
            "bytes": total,
            "sha256": digest,
            "media_type": media_type,
            "width": dimensions[0] if dimensions else None,
            "height": dimensions[1] if dimensions else None,
            "url": url,
        }
    except requests.HTTPError as exc:
        temp.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        if getattr(exc.response, "status_code", None) in (403, 429):
            raise
        print("MEDIA_DOWNLOAD_SKIPPED:", media_type, type(exc).__name__, str(exc)[:140], flush=True)
        return None
    except Exception as exc:
        temp.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        print("MEDIA_DOWNLOAD_SKIPPED:", media_type, type(exc).__name__, str(exc)[:140], flush=True)
        return None


def _commons_results(query: str, media_type: str) -> list[dict]:
    filetype = "bitmap" if media_type == "image" else "video"
    payload = get_json("https://commons.wikimedia.org/w/api.php", params={
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"filetype:{filetype} {query}", "gsrnamespace": 6,
        "gsrlimit": 30, "prop": "imageinfo", "iiprop": "url|mime|size"
    })
    pages = (payload.get("query") or {}).get("pages") or {}
    output = []
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        url = info.get("url")
        mime = str(info.get("mime", "")).lower()
        if not url:
            continue
        if media_type == "image" and not mime.startswith("image/"):
            continue
        if media_type == "video" and not mime.startswith("video/"):
            continue
        output.append({"url": url, "title": page.get("title", ""), "description": page.get("title", "")})
    return output


def _archive_results(query: str, media_type: str) -> list[dict]:
    mediatype = "image" if media_type == "image" else "movies"
    search = get_json("https://archive.org/advancedsearch.php", params={
        "q": f'({query}) AND mediatype:{mediatype}',
        "fl[]": ["identifier", "title"], "rows": 20, "page": 1, "output": "json"
    })
    docs = (search.get("response") or {}).get("docs") or []
    output = []
    allowed = {".jpg", ".jpeg", ".png", ".webp"} if media_type == "image" else {".mp4", ".m4v", ".webm", ".ogv"}
    for doc in docs:
        identifier = str(doc.get("identifier", "")).strip()
        if not identifier:
            continue
        try:
            metadata = get_json(f"https://archive.org/metadata/{requests.utils.quote(identifier, safe='')}")
            files = metadata.get("files") or []
            candidates = []
            for item in files:
                name = str(item.get("name", ""))
                ext = Path(name).suffix.lower()
                if ext not in allowed or item.get("private") == "true":
                    continue
                try:
                    size = int(item.get("size", 0) or 0)
                except Exception:
                    size = 0
                limit = 30 * 1024 * 1024 if media_type == "image" else 100 * 1024 * 1024
                if size and size > limit:
                    continue
                candidates.append(name)
            if candidates:
                name = candidates[0]
                output.append({
                    "url": "https://archive.org/download/" + requests.utils.quote(identifier, safe="") + "/" + requests.utils.quote(name, safe="/"),
                    "title": doc.get("title") or identifier,
                    "description": doc.get("title") or identifier
                })
        except Exception as exc:
            print("ARCHIVE_ITEM_SKIPPED:", identifier, type(exc).__name__, flush=True)
    return output


def _openverse_results(query: str) -> list[dict]:
    payload = get_json("https://api.openverse.org/v1/images/", params={"q": query, "page_size": 20})
    return [
        {"url": x.get("url"), "title": x.get("title", ""), "description": x.get("title", "")}
        for x in payload.get("results", []) if x.get("url")
    ]


def _pixabay_results(query: str, media_type: str) -> list[dict]:
    key = os.getenv("PIXABAY_API_KEY", "").strip()
    if not key:
        return []
    endpoint = "https://pixabay.com/api/" if media_type == "image" else "https://pixabay.com/api/videos/"
    payload = get_json(endpoint, params={"key": key, "q": query, "per_page": 50, "safesearch": "true"})
    output = []
    for item in payload.get("hits", []):
        if media_type == "image":
            url = item.get("largeImageURL") or item.get("webformatURL")
        else:
            variants = item.get("videos") or {}
            best = variants.get("large") or variants.get("medium") or variants.get("small") or {}
            url = best.get("url")
        if url:
            output.append({"url": url, "title": item.get("tags", query), "description": item.get("tags", query)})
    return output


def _pexels_results(query: str, media_type: str) -> list[dict]:
    key = os.getenv("PEXELS_API_KEY", "").strip()
    if not key:
        return []
    if media_type == "image":
        payload = get_json("https://api.pexels.com/v1/search", params={"query": query, "per_page": 40},
                           headers={"Authorization": key})
        return [{"url": (x.get("src") or {}).get("large2x") or (x.get("src") or {}).get("large"),
                 "title": x.get("alt") or query, "description": x.get("alt") or query}
                for x in payload.get("photos", []) if (x.get("src") or {}).get("large")]
    payload = get_json("https://api.pexels.com/videos/search", params={"query": query, "per_page": 30},
                       headers={"Authorization": key})
    output = []
    for item in payload.get("videos", []):
        files = sorted(item.get("video_files", []), key=lambda x: (x.get("width", 0) * x.get("height", 0)), reverse=True)
        if files and files[0].get("link"):
            output.append({"url": files[0]["link"], "title": item.get("url", query), "description": query})
    return output


def _nasa_results(query: str, media_type: str) -> list[dict]:
    payload = get_json(NASA_SEARCH, params={"q": query, "media_type": media_type, "page_size": 30, "page": 1})
    items = (payload.get("collection") or {}).get("items") or []
    output = []
    allowed = {".jpg", ".jpeg", ".png"} if media_type == "image" else {".mp4"}
    for item in items:
        data = (item.get("data") or [{}])[0]
        nasa_id = data.get("nasa_id")
        if not nasa_id:
            continue
        try:
            manifest = get_json(NASA_ASSET + requests.utils.quote(nasa_id, safe=""))
            assets = (manifest.get("collection") or {}).get("items") or []
            for asset in assets:
                url = asset.get("href", "")
                if Path(urlparse(url).path).suffix.lower() in allowed:
                    output.append({"url": url, "title": data.get("title", query),
                                   "description": data.get("description", "")})
                    break
        except Exception as exc:
            print("NASA_ASSET_SKIPPED:", nasa_id, type(exc).__name__, flush=True)
    return output



def _article_page_images(article_urls: list[str] | None) -> list[dict]:
    """Extract original image URLs embedded in research article pages."""
    from html.parser import HTMLParser
    from urllib.parse import urljoin
    class ImageParser(HTMLParser):
        def __init__(self):
            super().__init__(); self.items=[]
        def handle_starttag(self, tag, attrs):
            if tag.lower() not in {"img", "meta"}: return
            a={str(k).lower():str(v) for k,v in attrs if k and v}
            if tag.lower()=="meta":
                # OpenGraph/Twitter images are frequently site logos or social banners,
                # not the photograph embedded in the article body. Never treat them as evidence.
                return
            raw=a.get("src") or a.get("data-src") or a.get("data-original") or a.get("data-lazy-src") or ""
            srcset=a.get("srcset") or a.get("data-srcset") or ""
            if srcset:
                candidates=[]
                for part in srcset.split(","):
                    pieces=part.strip().split()
                    if not pieces: continue
                    descriptor=pieces[1] if len(pieces)>1 else "1x"
                    match=re.match(r"([0-9.]+)(w|x)$",descriptor)
                    score=float(match.group(1))*(1 if match.group(2)=="w" else 1000) if match else 1
                    candidates.append((score,pieces[0]))
                if candidates: raw=max(candidates,key=lambda x:x[0])[1]
            label = a.get("alt") or a.get("title") or ""
            context = " ".join((a.get("class", ""), a.get("id", ""), a.get("role", "")))
            if raw and label.strip() and not _image_candidate_rejection(raw, label, context):
                self.items.append((raw, label))
    output=[]; seen=set()
    for page_url in list(dict.fromkeys(str(x).strip() for x in (article_urls or []) if str(x).startswith(("http://","https://"))))[:20]:
        try:
            response=SESSION.get(page_url,timeout=(15,35),allow_redirects=True)
            response.raise_for_status()
            if "html" not in response.headers.get("Content-Type","").lower(): continue
            parser=ImageParser(); parser.feed(response.text[:3_000_000])
            added=0
            for raw,alt in parser.items:
                url=urljoin(response.url,raw.strip())
                if not url.startswith(("http://","https://")) or url in seen: continue
                if _image_candidate_rejection(url, alt, page_url): continue
                if urlparse(url).netloc.lower() == urlparse(response.url).netloc.lower() and urlparse(url).path.lower().endswith((".svg",".ico")): continue
                seen.add(url)
                output.append({"url":url,"title":alt or "Research article image","description":alt or page_url,
                               "article_url":page_url,"source":"Research article page"})
                added+=1
                if added>=12: break
            print("RESEARCH_ARTICLE_IMAGES_FOUND:",page_url,"count=",added,flush=True)
        except Exception as exc:
            print("RESEARCH_ARTICLE_IMAGE_EXTRACTION_FAILED:",page_url,type(exc).__name__,str(exc)[:140],flush=True)
    return output



def _screenshot_public_page_image(page_url: str, image_url: str, destination: Path) -> dict | None:
    """Capture a matching image as rendered by its publicly accessible source page when direct download fails."""
    import hashlib
    import io
    from PIL import Image
    from playwright.sync_api import sync_playwright

    destination = Path(destination).with_suffix(".jpg")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
            page.goto(page_url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1200)
            image_locator = None
            for locator in page.locator("img").all():
                try:
                    info = locator.evaluate("""(el) => {
                      const parts=[]; let node=el;
                      for(let i=0; node && i<5; i++, node=node.parentElement) {
                        parts.push([node.id || '', typeof node.className==='string' ? node.className : '',
                          node.getAttribute('aria-label') || '', node.getAttribute('role') || ''].join(' '));
                      }
                      return {src:el.src||'',currentSrc:el.currentSrc||'',alt:el.alt||'',
                        width:el.naturalWidth||0,height:el.naturalHeight||0,complete:!!el.complete,
                        boxWidth:el.getBoundingClientRect().width,boxHeight:el.getBoundingClientRect().height,
                        context:parts.join(' ')};
                    }""")
                    rendered = info.get("currentSrc") or info.get("src") or ""
                    same_image = (urlparse(rendered).netloc == urlparse(image_url).netloc and
                                  urlparse(rendered).path == urlparse(image_url).path)
                    reject = _image_candidate_rejection(rendered, info.get("alt", ""), info.get("context", ""),
                                                        "", int(info.get("width", 0)), int(info.get("height", 0)))
                    if (info.get("complete") and not reject and same_image
                            and info.get("width", 0) >= 320 and info.get("height", 0) >= 180
                            and info.get("boxWidth", 0) >= 260 and info.get("boxHeight", 0) >= 150):
                        image_locator = locator
                        break
                except Exception:
                    continue
            if image_locator is None:
                browser.close()
                print("IMAGE_SCREENSHOT_FALLBACK_NOT_FOUND:", page_url, flush=True)
                return None
            raw = image_locator.screenshot(type="jpeg", quality=92, timeout=15000)
            browser.close()

        with Image.open(io.BytesIO(raw)) as captured:
            captured = captured.convert("RGB")
            reject = _image_candidate_rejection(image_url, "", "", "", captured.width, captured.height)
            if reject:
                print("IMAGE_SCREENSHOT_FALLBACK_REJECTED:", reject, image_url[:160], flush=True)
                return None
            if captured.width < 320 or captured.height < 180:
                print("IMAGE_SCREENSHOT_FALLBACK_TOO_SMALL:", captured.width, captured.height, flush=True)
                return None
            captured.save(destination, format="JPEG", quality=92, optimize=True)
            width, height = captured.size
        payload = destination.read_bytes()
        if len(payload) < 8000:
            destination.unlink(missing_ok=True)
            print("IMAGE_SCREENSHOT_FALLBACK_FILE_TOO_SMALL:", len(payload), flush=True)
            return None
        digest = hashlib.sha256(payload).hexdigest()
        print("IMAGE_SCREENSHOT_FALLBACK_SUCCESS:", page_url, width, height, len(payload), flush=True)
        return {
            "file": str(destination.relative_to(ROOT)), "bytes": len(payload),
            "sha256": digest, "media_type": "image", "width": width,
            "height": height, "url": image_url, "captured_from_page": page_url,
        }
    except Exception as exc:
        destination.unlink(missing_ok=True)
        print("IMAGE_SCREENSHOT_FALLBACK_FAILED:", type(exc).__name__, str(exc)[:160], flush=True)
        return None



def _browser_image_search_screenshots(query: str, output_dir: Path, max_images: int = 6) -> list[dict]:
    """Open image-search previews and capture the large rendered image, not its thumbnail."""
    import hashlib
    import io
    from urllib.parse import quote
    from PIL import Image
    from playwright.sync_api import sync_playwright

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    captured, seen = [], set()
    search_pages = [
        ("Bing Images", "https://www.bing.com/images/search?q=" + quote(query)),
        ("Google Images", "https://www.google.com/search?tbm=isch&q=" + quote(query)),
    ]
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            try:
                context = browser.new_context(
                    viewport={"width": 1920, "height": 1200},
                    device_scale_factor=2,
                    screen={"width": 1920, "height": 1200},
                )
                for engine, search_url in search_pages:
                    if len(captured) >= max_images:
                        break
                    page = context.new_page()
                    try:
                        page.goto(search_url, wait_until="domcontentloaded", timeout=35000)
                        page.wait_for_timeout(1800)
                        thumbnails = page.locator("img").all()
                        inspected = 0
                        for thumb in thumbnails:
                            if len(captured) >= max_images or inspected >= 18:
                                break
                            try:
                                meta = thumb.evaluate("""el => ({
                                    src: el.currentSrc || el.src || '',
                                    alt: el.alt || '',
                                    w: el.naturalWidth || 0,
                                    h: el.naturalHeight || 0,
                                    visible: !!(el.offsetWidth || el.offsetHeight)
                                })""")
                                src = str(meta.get("src") or "")
                                if (not meta.get("visible") or meta.get("w", 0) < 120
                                        or meta.get("h", 0) < 90
                                        or any(x in src.lower() for x in ("logo", "favicon", "avatar", "sprite", "icon"))):
                                    continue
                                inspected += 1
                                thumb.scroll_into_view_if_needed(timeout=3000)
                                thumb.click(timeout=4500)
                                page.wait_for_timeout(900)
                                # Search engines expose the selected result as a much larger preview.
                                # Choose the largest fully decoded image, excluding the original thumbnail.
                                candidates = page.locator("img").all()
                                best = None
                                best_area = 0
                                best_meta = {}
                                for candidate in candidates:
                                    try:
                                        info = candidate.evaluate("""el => ({
                                            src: el.currentSrc || el.src || '',
                                            alt: el.alt || '',
                                            w: el.naturalWidth || 0,
                                            h: el.naturalHeight || 0,
                                            visible: !!(el.offsetWidth || el.offsetHeight),
                                            rw: el.getBoundingClientRect().width,
                                            rh: el.getBoundingClientRect().height
                                        })""")
                                        area = int(info.get("w", 0)) * int(info.get("h", 0))
                                        reject = _image_candidate_rejection(
                                            info.get("src", ""), info.get("alt", ""), "", query,
                                            int(info.get("w", 0)), int(info.get("h", 0)))
                                        if (info.get("visible") and not reject
                                                and info.get("w", 0) >= 500
                                                and info.get("h", 0) >= 300
                                                and info.get("rw", 0) >= 260 and info.get("rh", 0) >= 180
                                                and area > best_area):
                                            best, best_area, best_meta = candidate, area, info
                                    except Exception:
                                        continue
                                # If no large preview appeared, skip this result rather than saving a tiny thumbnail.
                                if best is None:
                                    continue
                                preview_src = str(best_meta.get("src") or src)
                                reject = _image_candidate_rejection(preview_src, best_meta.get("alt", ""), "", query,
                                    int(best_meta.get("w", 0)), int(best_meta.get("h", 0)))
                                if reject:
                                    print("BROWSER_IMAGE_REJECTED:", reject, preview_src[:160], flush=True)
                                    continue
                                identity = preview_src.split("?")[0]
                                if identity in seen:
                                    continue
                                raw = best.screenshot(type="jpeg", quality=94, timeout=15000)
                                with Image.open(io.BytesIO(raw)) as im:
                                    im = im.convert("RGB")
                                    if im.width < 500 or im.height < 300:
                                        continue
                                    destination = output_dir / f"browser_search_{len(captured)+1:02d}.jpg"
                                    im.save(destination, format="JPEG", quality=94, optimize=True)
                                    width, height = im.size
                                payload = destination.read_bytes()
                                if len(payload) < 12000:
                                    destination.unlink(missing_ok=True)
                                    continue
                                seen.add(identity)
                                captured.append({
                                    "source": engine + " opened large image preview screenshot",
                                    "title": str(best_meta.get("alt") or meta.get("alt") or query)[:220],
                                    "description": query,
                                    "url": preview_src,
                                    "page_url": page.url,
                                    "file": str(destination),
                                    "media_type": "image",
                                    "bytes": len(payload),
                                    "sha256": hashlib.sha256(payload).hexdigest(),
                                    "natural_dimensions": [int(best_meta.get("w", width)), int(best_meta.get("h", height))],
                                    "downloaded_original_media": False,
                                    "captured_from_browser_search": True,
                                    "captured_large_preview": True,
                                })
                                print("BROWSER_IMAGE_LARGE_PREVIEW_CAPTURED:", engine, query[:100],
                                      width, "x", height, destination, len(payload), flush=True)
                            except Exception as exc:
                                print("BROWSER_IMAGE_PREVIEW_SKIPPED:", engine, type(exc).__name__,
                                      str(exc)[:100], flush=True)
                    except Exception as exc:
                        print("BROWSER_IMAGE_SEARCH_ENGINE_FAILED:", engine, type(exc).__name__, str(exc)[:140], flush=True)
                    finally:
                        page.close()
                context.close()
            finally:
                browser.close()
    except Exception as exc:
        print("BROWSER_IMAGE_SEARCH_SCREENSHOT_FAILED:", type(exc).__name__, str(exc)[:160], flush=True)
    return captured

def _social_platform_results(query: str, media_type: str) -> list[dict]:
    """Find public, topic-related posts/media across major social platforms via Exa."""
    key=os.getenv("EXA_AI","").strip()
    if not key:
        print("SOCIAL_MEDIA_SEARCH_SKIPPED: EXA_AI key unavailable",flush=True)
        return []
    from html.parser import HTMLParser
    from urllib.parse import urljoin
    domains=("facebook.com","instagram.com","x.com","twitter.com","youtube.com","youtu.be")
    search_query=(f'Public {media_type} posts and media about: {query}. '
                  f'Find relevant content on Facebook, Instagram, X Twitter and YouTube. '
                  'Return actual post or media pages, not profile homepages or advertisements.')
    try:
        response=SESSION.post(EXA_SEARCH,json={
            "query":search_query,"type":"auto","numResults":24,
            "includeDomains":list(domains),
            "contents":{"text":{"maxCharacters":1200}}
        },headers={"x-api-key":key,"Content-Type":"application/json"},timeout=55)
        response.raise_for_status()
        pages=[]
        for result in response.json().get("results",[]):
            page=str(result.get("url") or "").strip()
            host=urlparse(page).netloc.lower().removeprefix("www.")
            if page.startswith("http") and any(host==d or host.endswith("."+d) for d in domains):
                pages.append({"url":page,"title":str(result.get("title") or query),
                              "description":str(result.get("text") or query)[:900]})
        output=[]; seen=set()
        if media_type=="video":
            for item in pages:
                if item["url"] not in seen:
                    seen.add(item["url"])
                    output.append({**item,"webpage_url":item["url"],"source_page_url":item["url"],
                                   "source":"Public social-media post"})
            print("SOCIAL_VIDEO_POSTS_FOUND:",len(output),flush=True)
            return output
        class SocialImageParser(HTMLParser):
            def __init__(self):
                super().__init__(); self.images=[]
            def handle_starttag(self,tag,attrs):
                a={str(k).lower():str(v) for k,v in attrs if k and v}
                if tag.lower()=="meta":
                    prop=(a.get("property") or a.get("name") or "").lower()
                    if prop in {"og:image","og:image:url","twitter:image","twitter:image:src"}:
                        self.images.append((a.get("content",""),a.get("alt","")))
                elif tag.lower()=="img":
                    raw=a.get("src") or a.get("data-src") or a.get("data-original") or a.get("data-lazy-src") or ""
                    alt=a.get("alt") or a.get("title") or ""
                    if raw: self.images.append((raw,alt))
        for page in pages[:16]:
            try:
                response=SESSION.get(page["url"],timeout=(12,22),allow_redirects=True)
                if not response.ok or "html" not in response.headers.get("Content-Type","").lower():
                    continue
                parser=SocialImageParser(); parser.feed(response.text[:2_000_000])
                for raw,alt in parser.images:
                    url=urljoin(response.url,raw.strip())
                    if not url.startswith("http") or url in seen: continue
                    label=(alt+" "+page["title"]+" "+page["description"]).strip()
                    if _image_candidate_rejection(url,label,page["description"],query):
                        continue
                    seen.add(url)
                    output.append({"url":url,"title":alt or page["title"],
                        "description":page["description"] or query,"page_url":response.url,
                        "source":"Public social-media post image"})
                    if len(output)>=12: break
            except Exception as exc:
                print("SOCIAL_IMAGE_POST_SKIPPED:",type(exc).__name__,str(exc)[:120],flush=True)
            if len(output)>=12: break
        print("SOCIAL_IMAGES_FOUND:",len(output),"from",len(pages),"public posts",flush=True)
        return output
    except Exception as exc:
        print("SOCIAL_PLATFORM_SEARCH_FAILED_CONTINUING:",type(exc).__name__,str(exc)[:180],flush=True)
        return []


def _download_social_video(page_url: str, destination: Path, max_bytes: int=100*1024*1024) -> dict | None:
    """Download a publicly accessible social video with yt-dlp; no login/DRM bypass."""
    try:
        import yt_dlp
        import hashlib
        destination.parent.mkdir(parents=True,exist_ok=True)
        template=str(destination.with_suffix(""))+".%(ext)s"
        options={"outtmpl":template,"format":"best[height<=1080]/best",
                 "merge_output_format":"mp4","noplaylist":True,"quiet":True,
                 "no_warnings":True,"socket_timeout":25,"retries":2,
                 "extractor_retries":2,"max_filesize":max_bytes}
        with yt_dlp.YoutubeDL(options) as ydl:
            info=ydl.extract_info(page_url,download=True)
            path=Path(ydl.prepare_filename(info))
            if not path.is_file():
                candidates=list(destination.parent.glob(destination.stem+".*"))
                path=next((x for x in candidates if x.suffix.lower() in {".mp4",".webm",".mkv",".mov"}),None)
            if not path or not path.is_file() or path.stat().st_size<8000:
                return None
            if path.stat().st_size>max_bytes:
                path.unlink(missing_ok=True); return None
            digest=hashlib.sha256(path.read_bytes()).hexdigest()
            return {"file":str(path.relative_to(ROOT)),"bytes":path.stat().st_size,
                    "sha256":digest,"media_type":"video","url":page_url}
    except Exception as exc:
        print("SOCIAL_VIDEO_DOWNLOAD_SKIPPED:",type(exc).__name__,str(exc)[:180],flush=True)
        return None


def _capture_social_video_playback(page_url: str, destination: Path, max_seconds: int=12) -> dict | None:
    """Play a public post in a real browser, save a screen recording and useful frame screenshots."""
    import hashlib
    import shutil
    import subprocess
    import tempfile
    from playwright.sync_api import sync_playwright
    destination.parent.mkdir(parents=True,exist_ok=True)
    capture_root=OUT/"media"/"social_playback_captures"
    capture_root.mkdir(parents=True,exist_ok=True)
    temp_dir=Path(tempfile.mkdtemp(prefix="social_playback_",dir=str(capture_root)))
    recording=None
    frame_path=None
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--autoplay-policy=no-user-gesture-required"])
            context=browser.new_context(viewport={"width":1920,"height":1080},record_video_dir=str(temp_dir),
                                        record_video_size={"width":1920,"height":1080})
            page=context.new_page()
            page.set_default_timeout(9000)
            page.goto(page_url,wait_until="domcontentloaded",timeout=35000)
            page.wait_for_timeout(1800)
            # Attempt normal user-visible play controls, then HTML5 playback where available.
            for selector in ['video','button[aria-label*="Play" i]','button[title*="Play" i]',
                             '[data-testid*="play" i]','[aria-label*="play" i]']:
                try:
                    loc=page.locator(selector).first
                    if loc.count():
                        if selector=="video":
                            awaitable=False
                            state=loc.evaluate("""v => ({ready:v.readyState,paused:v.paused,duration:Number.isFinite(v.duration)?v.duration:0})""")
                            loc.evaluate("""v => {v.muted=true; const p=v.play(); if(p&&p.catch)p.catch(()=>{});}""")
                        else:
                            loc.click(timeout=1800,force=True)
                        break
                except Exception:
                    continue
            # Wait for actual playback progress; a blocked/consent page is not misrepresented as a video.
            page.wait_for_timeout(max(4000,min(int(max_seconds*1000),12000)))
            videos=page.locator("video")
            video_state=[]
            try:
                for idx in range(min(videos.count(),5)):
                    video_state.append(videos.nth(idx).evaluate("""v => ({
                        currentTime:v.currentTime||0, ready:v.readyState||0,
                        width:v.videoWidth||0,height:v.videoHeight||0,
                        paused:v.paused, duration:Number.isFinite(v.duration)?v.duration:0
                    })"""))
            except Exception:
                pass
            try:
                main=page.locator("main, article, [role='main']").first
                if main.count() and main.is_visible():
                    main.evaluate("""el => {
                      const r=el.getBoundingClientRect();
                      const scale=Math.min(1.5,(window.innerWidth-32)/Math.max(1,r.width),
                                           (window.innerHeight-32)/Math.max(1,r.height));
                      el.style.transformOrigin='top left'; el.style.zoom=String(scale);
                      el.style.margin='0'; window.scrollTo(0,0);
                    }""")
                    main.screenshot(path=str(capture_root/(destination.stem+"_page.jpg")),type="jpeg",quality=92,timeout=12000)
                else:
                    page.screenshot(path=str(capture_root/(destination.stem+"_page.jpg")),full_page=False,timeout=12000)
            except Exception:
                pass
            if video_state and any(x["width"]>=320 and x["height"]>=180 and x["ready"]>=2 for x in video_state):
                try:
                    videos.first.screenshot(path=str(capture_root/(destination.stem+"_frame.jpg")),timeout=12000)
                    frame_path=capture_root/(destination.stem+"_frame.jpg")
                except Exception:
                    pass
            video_handle=page.video
            await_close=True
            page.close()
            context.close()
            try:
                recording=Path(video_handle.path())
            except Exception:
                recording=None
            browser.close()
        playing=any(x["width"]>=320 and x["height"]>=180 and x["currentTime"]>0 for x in video_state)
        loaded_frame=any(x["width"]>=320 and x["height"]>=180 and x["ready"]>=2 for x in video_state)
        if not playing:
            if loaded_frame and frame_path and frame_path.is_file():
                from PIL import Image
                with Image.open(frame_path) as shot:
                    width,height=shot.size
                payload=frame_path.read_bytes()
                print("SOCIAL_VIDEO_FRAME_SCREENSHOT_SAVED:",page_url,str(frame_path),flush=True)
                return {"file":str(frame_path.relative_to(ROOT)),"bytes":len(payload),
                        "sha256":hashlib.sha256(payload).hexdigest(),"media_type":"image",
                        "width":width,"height":height,"url":page_url,
                        "source":"Public social video frame screenshot","captured_from_playback":True}
            print("SOCIAL_PLAYBACK_NO_PLAYING_VIDEO:",page_url,"video_state=",video_state,flush=True)
            return None
        if not recording or not recording.is_file() or recording.stat().st_size<8000:
            print("SOCIAL_PLAYBACK_NO_RECORDING:",page_url,"video_state=",video_state,flush=True)
            return None
        final=destination.with_suffix(".mp4")
        if shutil.which("ffmpeg"):
            proc=subprocess.run(["ffmpeg","-y","-i",str(recording),"-an","-c:v","libx264","-preset","veryfast",
                                 "-pix_fmt","yuv420p","-movflags","+faststart",str(final)],
                                capture_output=True,text=True,timeout=90)
            if proc.returncode==0 and final.is_file() and final.stat().st_size>8000:
                recording=final
            else:
                print("SOCIAL_PLAYBACK_MP4_CONVERSION_FAILED:",proc.stderr[-500:],flush=True)
        if recording.stat().st_size>100*1024*1024:
            print("SOCIAL_PLAYBACK_RECORDING_TOO_LARGE:",recording.stat().st_size,flush=True)
            return None
        payload=recording.read_bytes()
        digest=hashlib.sha256(payload).hexdigest()
        print("SOCIAL_VIDEO_SCREEN_RECORDING_SAVED:",page_url,str(recording),len(payload),
              "frames=",video_state,flush=True)
        return {"file":str(recording.relative_to(ROOT)),"bytes":len(payload),"sha256":digest,
                "media_type":"video","url":page_url,"source":"Public social video screen recording",
                "captured_from_playback":True,"playback_frames":video_state,
                "frame_screenshot":str(frame_path.relative_to(ROOT)) if frame_path and frame_path.is_file() else None}
    except Exception as exc:
        print("SOCIAL_VIDEO_PLAYBACK_CAPTURE_FAILED:",type(exc).__name__,str(exc)[:220],flush=True)
        return None
    finally:
        # Keep recordings and screenshots for debugging; remove only an empty temp directory.
        try:
            if temp_dir.exists() and not any(temp_dir.iterdir()): temp_dir.rmdir()
        except Exception:
            pass


def collect_media(topic: str, search_queries: list[str] | None = None,
                  desired_image_count: int = 10, desired_video_count: int = 3,
                  article_urls: list[str] | None = None, file_prefix: str = "") -> list[dict]:
    """Download real topic-matched media files from open/public media libraries."""
    queries, seen = [], set()
    for query in [topic, *(search_queries or [])]:
        query = re.sub(r"\s+", " ", str(query)).strip()
        if query and query.casefold() not in seen:
            queries.append(query)
            seen.add(query.casefold())
    if not queries:
        queries = [topic]

    topic_text = " ".join(queries).casefold()
    is_space_topic = any(word in topic_text for word in (
        "space", "nasa", "astronomy", "astronomical", "planet", "galaxy",
        "black hole", "solar", "moon", "mars", "satellite", "अंतरिक्ष", "ग्रह", "चंद्र"
    ))
    capture_dir = OUT / "media" / "downloads"
    capture_dir.mkdir(parents=True, exist_ok=True)
    safe_prefix = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(file_prefix)).strip("_")
    file_prefix_text = (safe_prefix + "_") if safe_prefix else ""
    records, source_counts, blocked, hashes = [], {}, set(), set()
    image_total, video_total = 0, 0
    print("DIRECT_MEDIA_SEARCH_MODE: original media downloads first; opened large browser image previews are fallback when downloads are missing", flush=True)
    # Images embedded in the exact research articles are first-class candidates.
    article_images = _article_page_images(article_urls)
    for item in article_images:
        if image_total >= desired_image_count: break
        url=item["url"]
        if url in {x.get("url") for x in records}: continue
        target=capture_dir / f"{file_prefix_text}image_research_article_{len(records)+1:04d}.jpg"
        try:
            downloaded = None
            try:
                downloaded = _download_media(url, target, "image", 30 * 1024 * 1024)
            except Exception as exc:
                print("RESEARCH_ARTICLE_IMAGE_DIRECT_DOWNLOAD_FAILED:", url, type(exc).__name__, str(exc)[:140], flush=True)
            if not downloaded:
                screenshot_target = target.with_name(target.stem + "_page_capture.jpg")
                downloaded = _screenshot_public_page_image(item["article_url"], url, screenshot_target)
            if not downloaded:
                continue
            if downloaded["sha256"] in hashes:
                Path(downloaded["file"]).unlink(missing_ok=True)
                continue
            hashes.add(downloaded["sha256"])
            records.append({**item, "file": downloaded["file"], "media_type": "image", "bytes": downloaded["bytes"],
                "sha256": downloaded["sha256"], "natural_dimensions": [downloaded["width"], downloaded["height"]],
                "downloaded_original_media": bool(not downloaded.get("captured_from_page")),
                "captured_from_page": downloaded.get("captured_from_page")})
            image_total += 1
            print("RESEARCH_ARTICLE_IMAGE_DOWNLOADED:" if not downloaded.get("captured_from_page") else "RESEARCH_ARTICLE_IMAGE_SCREENSHOT_CAPTURED:",
                  item["article_url"], downloaded["file"], flush=True)
        except Exception as exc:
            print("RESEARCH_ARTICLE_IMAGE_DOWNLOAD_FAILED:", url, type(exc).__name__, str(exc)[:140], flush=True)

    for query_index, query in enumerate(queries, 1):
        for media_type in ("image", "video"):
            if media_type == "image" and image_total >= desired_image_count:
                continue
            if media_type == "video" and video_total >= desired_video_count:
                continue
            providers = [
                ("Science source websites (Exa)", lambda q, mt=media_type: _exa_source_images(q, mt)),
                ("Facebook Instagram X YouTube public posts", lambda q, mt=media_type: _social_platform_results(q, mt)),
                ("Openverse", _openverse_results if media_type == "image" else None),
                ("Wikimedia Commons", lambda q, mt=media_type: _commons_results(q, mt)),
                ("Internet Archive", lambda q, mt=media_type: _archive_results(q, mt)),
                ("Pixabay", lambda q, mt=media_type: _pixabay_results(q, mt)),
                ("Pexels", lambda q, mt=media_type: _pexels_results(q, mt)),
                ("Library of Congress", lambda q, mt=media_type: _loc_results(q, mt)),
                ("GBIF biodiversity media", lambda q, mt=media_type: _gbif_results(q, mt)),
                ("NLM Open-i", lambda q, mt=media_type: _openi_results(q, mt)),
                ("Smithsonian Open Access", lambda q, mt=media_type: _smithsonian_results(q, mt)),
                ("Europeana", lambda q, mt=media_type: _europeana_results(q, mt)),
            ]
            if is_space_topic:
                providers.append(("NASA Image and Video Library", lambda q, mt=media_type: _nasa_results(q, mt)))
            for source_name, search_fn in providers:
                if search_fn is None:
                    continue
                if media_type == "image" and image_total >= desired_image_count:
                    break
                if media_type == "video" and video_total >= desired_video_count:
                    break
                if source_name in blocked:
                    continue
                try:
                    print("MEDIA_SEARCH:", source_name, media_type, query[:110], flush=True)
                    results = search_fn(query) or []
                    added_here = 0
                    for result in results:
                        if media_type == "image" and image_total >= desired_image_count:
                            break
                        if media_type == "video" and video_total >= desired_video_count:
                            break
                        url = str(result.get("url", "")).strip()
                        if not url or url in {x.get("url") for x in records}:
                            continue
                        if media_type == "image":
                            rejection = _image_candidate_rejection(
                                url, result.get("title", ""), result.get("description", ""), query)
                            if rejection:
                                print("IMAGE_CANDIDATE_REJECTED:", source_name, rejection, url[:150], flush=True)
                                continue
                        slug = re.sub(r"[^a-z0-9]+", "_", source_name.lower()).strip("_")
                        ext = Path(urlparse(url).path).suffix.lower()
                        if media_type == "image":
                            ext = ext if ext in {".jpg", ".jpeg", ".png", ".webp", ".gif"} else ".jpg"
                            limit = 30 * 1024 * 1024
                        else:
                            ext = ext if ext in {".mp4", ".m4v", ".webm", ".ogv", ".mov"} else ".mp4"
                            limit = 100 * 1024 * 1024
                        target = capture_dir / f"{file_prefix_text}{media_type}_{slug}_{query_index:03d}_{len(records)+1:04d}{ext}"
                        downloaded = None
                        try:
                            if media_type == "video" and (result.get("webpage_url") or result.get("source_page_url")):
                                social_page=str(result.get("webpage_url") or result.get("source_page_url"))
                                downloaded = _download_social_video(social_page, target, limit)
                                if not downloaded:
                                    # Second path: open the public post, play the video and record the rendered viewport.
                                    downloaded = _capture_social_video_playback(
                                        social_page,target.with_name(target.stem+"_screen_recording"),max_seconds=12)
                            else:
                                downloaded = _download_media(url, target, media_type, limit)
                        except Exception as exc:
                            print("MEDIA_DIRECT_DOWNLOAD_FAILED:", source_name, media_type, type(exc).__name__, str(exc)[:140], flush=True)
                        if not downloaded and media_type == "image":
                            source_page = str(result.get("page_url") or result.get("source_page_url") or result.get("webpage_url") or "").strip()
                            if source_page.startswith(("http://", "https://")):
                                screenshot_target = target.with_name(target.stem + "_page_capture.jpg")
                                downloaded = _screenshot_public_page_image(source_page, url, screenshot_target)
                        if not downloaded:
                            continue
                        if media_type == "image":
                            rejection = _image_candidate_rejection(
                                url, result.get("title", ""), result.get("description", ""), query,
                                int(downloaded.get("width") or 0), int(downloaded.get("height") or 0))
                            if rejection:
                                Path(downloaded["file"]).unlink(missing_ok=True)
                                print("IMAGE_FILE_REJECTED:", source_name, rejection, url[:150], flush=True)
                                continue
                        if downloaded["sha256"] in hashes:
                            Path(downloaded["file"]).unlink(missing_ok=True)
                            continue
                        hashes.add(downloaded["sha256"])
                        actual_media_type=downloaded.get("media_type") or media_type
                        records.append({
                            "source": downloaded.get("source") or source_name,
                            "title": str(result.get("title") or query),
                            "description": str(result.get("description") or query),
                            "url": url,
                            "file": downloaded["file"],
                            "media_type": actual_media_type,
                            "bytes": downloaded["bytes"],
                            "sha256": downloaded["sha256"],
                            "natural_dimensions": ([downloaded["width"], downloaded["height"]] if downloaded.get("width") and downloaded.get("height") else None),
                            "downloaded_original_media": not bool(downloaded.get("captured_from_playback")),
                            "captured_from_playback": bool(downloaded.get("captured_from_playback")),
                            "frame_screenshot": downloaded.get("frame_screenshot"),
                        })
                        if actual_media_type == "image":
                            image_total += 1
                        else:
                            video_total += 1
                        added_here += 1
                        print("MEDIA_FILE_DOWNLOADED:", source_name, media_type, downloaded["file"], downloaded["bytes"], flush=True)
                    source_counts[source_name] = source_counts.get(source_name, 0) + added_here
                except Exception as exc:
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    print("MEDIA_SOURCE_FAILED_CONTINUING:", source_name, media_type, status, type(exc).__name__, str(exc)[:160], flush=True)
                    if status in (403, 429):
                        blocked.add(source_name)
        # Browser image-search screenshots are deliberately disabled: they are often UI previews,
        # can be low-provenance, and add long unpredictable waits. Continue with licensed/direct sources.
        if image_total >= desired_image_count and video_total >= desired_video_count:
            break

    print("MEDIA_SOURCE_TOTALS:", json.dumps(source_counts, ensure_ascii=False, sort_keys=True), flush=True)
    print("MEDIA_SOURCE_BLOCKED:", json.dumps(sorted(blocked)), flush=True)
    print("DOWNLOADED_MEDIA_TOTALS:", "images=", image_total, "videos=", video_total, flush=True)
    if not records:
        print("NO_REAL_MEDIA_DOWNLOADED: Gemini image fallback may still create storyboard stills.", flush=True)
    return records


def _loc_results(query: str, media_type: str) -> list[dict]:
    if media_type != "image": return []
    payload=get_json("https://www.loc.gov/photos/",params={"q":query,"fo":"json","c":30})
    out=[]
    for item in payload.get("results",[]):
        resources=item.get("image_url") or []; url=resources[-1] if resources else ""
        if url: out.append({"url":url,"title":item.get("title") or query,"description":item.get("description") or query,"page_url":item.get("id","")})
    return out

def _gbif_results(query: str, media_type: str) -> list[dict]:
    if media_type != "image": return []
    payload=get_json("https://api.gbif.org/v1/occurrence/search",params={"media_type":"StillImage","q":query,"limit":40})
    out=[]
    for item in payload.get("results",[]):
        for media in item.get("media") or []:
            url=media.get("identifier","")
            if url.startswith("http"): out.append({"url":url,"title":item.get("scientificName") or query,"description":media.get("title") or item.get("scientificName") or query,"license":media.get("license","")})
    return out

def _openi_results(query: str, media_type: str) -> list[dict]:
    if media_type != "image": return []
    payload=get_json("https://openi.nlm.nih.gov/api/search",params={"query":query,"m":40,"it":"x"})
    out=[]
    for item in payload.get("list") or payload.get("results") or []:
        url=item.get("imgLarge") or item.get("img") or item.get("image_url") or ""
        if url and not url.startswith("http"): url="https://openi.nlm.nih.gov"+url
        if url.startswith("http"): out.append({"url":url,"title":item.get("title") or query,"description":item.get("caption") or query})
    return out

def _smithsonian_results(query: str, media_type: str) -> list[dict]:
    if media_type != "image": return []
    key=os.getenv("SMITHSONIAN_API_KEY","").strip()
    if not key: return []
    payload=get_json("https://api.si.edu/openaccess/api/v1.0/search",params={"q":query,"api_key":key})
    out=[]
    for item in (payload.get("response") or {}).get("rows",[]):
        content=item.get("content") or {}; desc=content.get("descriptiveNonRepeating") or {}; online=desc.get("online_media") or {}
        for asset in online.get("media") or []:
            url=asset.get("content","")
            if url.startswith("http"): out.append({"url":url,"title":content.get("title") or query,"description":query,"page_url":desc.get("record_link","")})
    return out

def _europeana_results(query: str, media_type: str) -> list[dict]:
    if media_type != "image": return []
    key=os.getenv("EUROPEANA_API_KEY","").strip()
    if not key: return []
    payload=get_json("https://api.europeana.eu/record/v2/search.json",params={"wskey":key,"query":query,"media":True,"rows":30})
    out=[]
    for item in payload.get("items",[]):
        url=item.get("edmPreview") or ""
        if url.startswith("http"): out.append({"url":url,"title":(item.get("title") or [query])[0],"description":(item.get("dcDescription") or [query])[0],"page_url":item.get("guid","")})
    return out

def _exa_source_images(query: str, media_type: str) -> list[dict]:
    """Search unrestricted public sources through Exa, then extract relevant page images."""
    if media_type != "image": return []
    key=os.getenv("EXA_AI","").strip()
    if not key: return []
    try:
        # No fixed allowlist or includeDomains filter: search all suitable public sources.
        payload=SESSION.post(EXA_SEARCH,json={"query":query,"type":"auto","numResults":12,"contents":{"text":{"maxCharacters":900}}},headers={"x-api-key":key,"Content-Type":"application/json"},timeout=55)
        payload.raise_for_status()
        pages=[x.get("url","") for x in payload.json().get("results",[]) if x.get("url","").startswith("http")][:12]
        images=_article_page_images(pages)
        for item in images: item["source"]="Public source pages discovered through unrestricted Exa search"
        print("EXA_UNRESTRICTED_SOURCE_SEARCH: pages=",len(pages),"images=",len(images),flush=True)
        return images
    except Exception as exc:
        print("EXA_SOURCE_DOMAIN_SEARCH_FAILED:",type(exc).__name__,str(exc)[:160],flush=True)
        return []

def collect_media_for_scenes(script: dict, research: dict) -> list[dict]:
    """Collect a small, high-quality real-media set per scene; media outages never abort narration/render preparation."""
    plan=script.get("visual_plan") or {}
    scenes=plan.get("scenes") or []
    article_urls=[x.get("url","") for x in research.get("results",[]) if isinstance(x,dict) and x.get("url")]
    merged=[]; hashes=set(); urls=set()
    diagnostics={"scenes":len(scenes),"scene_searches":0,"scene_failures":0,"accepted_assets":0}
    for scene_index,scene in enumerate(scenes,1):
        scene_no=int(scene.get("scene_no") or scene_index)
        shots=scene.get("shots") if isinstance(scene.get("shots"),list) else []
        valid_shots=[x for x in shots if isinstance(x,dict) and x.get("asset_type","image") in {"image","video"}]
        # One focused search per scene avoids multiplying 10+ provider calls by every storyboard shot.
        shot_queries=[]
        for shot in valid_shots:
            shot_queries.extend(str(q).strip() for q in shot.get("search_queries",[]) if str(q).strip())
        if not shot_queries:
            shot_queries=[str(scene.get("search_query") or scene.get("visual_description") or script.get("title") or "").strip()]
        queries=list(dict.fromkeys(q for q in shot_queries if q))[:3]
        if not queries:
            print("MEDIA_SCENE_SKIPPED_NO_QUERY:",scene_no,flush=True)
            continue
        primary=queries[0]
        try:
            diagnostics["scene_searches"]+=1
            found=collect_media(primary,queries[1:],desired_image_count=4,desired_video_count=2,
                article_urls=article_urls if scene_index==1 else None,
                file_prefix=f"scene_{scene_no:03d}")
        except Exception as exc:
            diagnostics["scene_failures"]+=1
            found=[]
            print("MEDIA_SCENE_SEARCH_FAILED_CONTINUING:",scene_no,type(exc).__name__,str(exc)[:200],flush=True)
        # Attribute each accepted asset to its best matching shot; never force an unrelated asset onto a shot.
        for item in found:
            digest=item.get("sha256",""); url=item.get("url","")
            if (digest and digest in hashes) or (url and url in urls):
                continue
            if digest: hashes.add(digest)
            if url: urls.add(url)
            item["scene_no"]=scene_no
            candidates=valid_shots or [{"shot_id":f"{scene_no:02d}A","search_queries":[primary]}]
            def _shot_score(candidate):
                qs=candidate.get("search_queries") or [primary]
                return max((_relevance(item.get("title",""),item.get("description",""),[q]) for q in qs),default=0.0)
            best=max(candidates,key=_shot_score)
            item["shot_id"]=str(best.get("shot_id") or f"{scene_no:02d}A")
            item["scene_search_query"]=primary
            item["shot_search_queries"]=best.get("search_queries") or [primary]
            merged.append(item)
            diagnostics["accepted_assets"]+=1
        print("PER_SCENE_MEDIA_SEARCH_DONE:",scene_no,"queries=",len(queries),
              "candidates=",len(found),"unique_assets=",diagnostics["accepted_assets"],flush=True)
    # Source-page capture is attempted once per episode and retained even if individual media providers fail.
    try:
        article_capture=capture_article_screenshot_collage(article_urls,OUT/"media"/"article_source_captures.jpg")
    except Exception as exc:
        article_capture=None
        diagnostics["scene_failures"]+=1
        print("ARTICLE_SOURCE_CAPTURE_FAILED_CONTINUING:",type(exc).__name__,str(exc)[:180],flush=True)
    if article_capture:
        article_capture["scene_no"]=int(scenes[0].get("scene_no") or 1) if scenes else 1
        first_shots=(scenes[0].get("shots") or []) if scenes else []
        article_capture["shot_id"]=str(first_shots[0].get("shot_id") or "01A") if first_shots else "01A"
        article_capture["downloaded_original_media"]=False
        article_capture["captured_from_article_pages"]=True
        merged.append(article_capture)
        diagnostics["accepted_assets"]+=1
        print("ARTICLE_SOURCE_CAPTURE_ADDED_TO_MEDIA_MANIFEST:",article_capture["file"],flush=True)
    else:
        print("ARTICLE_SOURCE_CAPTURE_NOT_AVAILABLE: using only individually validated downloaded media",flush=True)
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/"media_search_diagnostics.json").write_text(json.dumps(diagnostics,ensure_ascii=False,indent=2),encoding="utf-8")
    print("MEDIA_SEARCH_DIAGNOSTICS:",json.dumps(diagnostics,ensure_ascii=False),flush=True)
    return merged

def capture_article_screenshot_collage(article_urls: list[str], destination: Path) -> dict | None:
    """Capture readable original article pages, one page per vertical slide, without added text."""
    urls=list(dict.fromkeys(str(x).strip() for x in article_urls if str(x).startswith(("http://","https://"))))[:8]
    if not urls: return None
    try:
        from playwright.sync_api import sync_playwright
        from PIL import Image
        import io, subprocess
        captures=[]
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
            try:
                context=browser.new_context(viewport={"width":1440,"height":1500},device_scale_factor=1)
                for url in urls:
                    page=context.new_page()
                    try:
                        page.goto(url,wait_until="domcontentloaded",timeout=40000)
                        page.wait_for_timeout(1100)
                        target=page.locator("article, main, [role='main']").first
                        if target.count() and target.is_visible():
                            # Scale the whole primary content block to fit the browser viewport.
                            # Screenshot the element itself so sidebars, clipped edges and empty
                            # browser margins are not included in the captured evidence.
                            target.evaluate("""el => {
                              const r=el.getBoundingClientRect();
                              const vw=window.innerWidth-32, vh=window.innerHeight-32;
                              const scale=Math.min(1.6,vw/Math.max(1,r.width),vh/Math.max(1,r.height));
                              el.style.transformOrigin='top left';
                              el.style.zoom=String(scale);
                              el.style.margin='0';
                              window.scrollTo(0,0);
                            }""")
                            raw=target.screenshot(type="jpeg",quality=94,timeout=20000)
                        else:
                            raw=page.screenshot(type="jpeg",quality=94,full_page=False,timeout=20000)
                        captures.append((raw,urlparse(page.url).netloc))
                        print("ARTICLE_PAGE_SCREENSHOT_CAPTURED:",urlparse(page.url).netloc,"bytes=",len(raw),flush=True)
                    except Exception as exc:
                        print("ARTICLE_SCREENSHOT_FAILED:",type(exc).__name__,str(exc)[:140],flush=True)
                    finally:
                        page.close()
                context.close()
            finally:
                browser.close()
        if not captures: return None
        destination=Path(destination); destination.parent.mkdir(parents=True,exist_ok=True)
        frame_dir=destination.parent/"article_page_frames"
        frame_dir.mkdir(parents=True,exist_ok=True)
        slide_paths=[]
        for page_index,(raw,host) in enumerate(captures,1):
            with Image.open(io.BytesIO(raw)) as opened:
                page_image=opened.convert("RGB")
                page_image.thumbnail((1040,1880),Image.Resampling.LANCZOS)
                slide=Image.new("RGB",(1080,1920),(12,16,24))
                slide.paste(page_image,((1080-page_image.width)//2,(1920-page_image.height)//2))
                slide_path=frame_dir/f"page_{page_index:02d}.jpg"
                slide.save(slide_path,quality=94,optimize=True)
                slide_paths.append(slide_path)
        # One full-size article screenshot per slide keeps page text readable.
        frame_no=0
        for slide_path in slide_paths:
            with Image.open(slide_path) as opened:
                base=opened.convert("RGB")
                width,height=base.size
                for frame in range(45):
                    progress=frame/44
                    zoom=1.0+0.035*progress
                    crop_w=int(width/zoom); crop_h=int(height/zoom)
                    left=(width-crop_w)//2; top=(height-crop_h)//2
                    view=base.crop((left,top,left+crop_w,top+crop_h)).resize((1080,1920),Image.Resampling.LANCZOS)
                    view.save(frame_dir/f"frame_{frame_no:05d}.jpg",quality=91,optimize=True)
                    frame_no+=1
        video_path=destination.with_suffix(".mp4")
        subprocess.run(["ffmpeg","-y","-hide_banner","-loglevel","error","-framerate","30","-i",str(frame_dir/"frame_%05d.jpg"),
            "-c:v","libx264","-preset","veryfast","-crf","21","-pix_fmt","yuv420p","-movflags","+faststart",str(video_path)],check=True)
        print("ARTICLE_SCREENSHOTS_ONE_PAGE_PER_SLIDE:",len(slide_paths),"slides; no added titles or captions",flush=True)
        return {"source":"Original article-page screenshots","title":"Research article pages","description":"Readable full-size article screenshots, one page per slide","url":urls[0],
                "file":str(video_path.relative_to(ROOT)),"media_type":"video","is_article_screenshot_collage":True}
    except Exception as exc:
        print("ARTICLE_SCREENSHOT_COLLAGE_FAILED:",type(exc).__name__,str(exc)[:180],flush=True)
        return None

def _gemini_cookie_list(raw: str) -> list[dict]:
    """Parse browser JSON exports, Netscape cookies.txt files, or a Cookie header."""
    import http.cookies
    raw = (raw or "").strip()
    if not raw:
        return []

    # Browser extensions commonly export a JSON array (or a wrapper object).
    try:
        parsed = json.loads(raw)
    except Exception:
        parsed = None
    if isinstance(parsed, dict):
        parsed = parsed.get("cookies") or parsed.get("items")
    if isinstance(parsed, list):
        output = []
        for item in parsed:
            if not isinstance(item, dict) or not item.get("name") or item.get("value") is None:
                continue
            cookie = {
                "name": str(item["name"]), "value": str(item["value"]),
                "domain": str(item.get("domain") or ".google.com"),
                "path": str(item.get("path") or "/"),
                "secure": bool(item.get("secure", True)),
                "httpOnly": bool(item.get("httpOnly", False)),
            }
            expiry = item.get("expirationDate", item.get("expires"))
            try:
                if expiry is not None and float(expiry) > 0:
                    cookie["expires"] = float(expiry)
            except Exception:
                pass
            same_site = str(item.get("sameSite") or "").lower()
            if same_site in {"lax", "strict", "none"}:
                cookie["sameSite"] = same_site.capitalize()
            output.append(cookie)
        return output

    # Netscape cookies.txt: domain, include-subdomains, path, secure,
    # expiry, name and value are tab-separated. #HttpOnly_ is a domain prefix,
    # not a comment, and must be retained as the cookie's httpOnly flag.
    netscape = []
    for line in raw.splitlines():
        line = line.strip("\\r")
        if not line or line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue
        http_only = line.startswith("#HttpOnly_")
        if http_only:
            line = line[len("#HttpOnly_"):]
        fields = line.split("\\t")
        if len(fields) != 7:
            continue
        domain, include_subdomains, path, secure, expiry, name, value = fields
        if not domain or not name:
            continue
        cookie = {
            "name": name, "value": value, "domain": domain,
            "path": path or "/", "secure": secure.upper() == "TRUE",
            "httpOnly": http_only,
        }
        try:
            expires = int(expiry)
            if expires > 0:
                cookie["expires"] = expires
        except (TypeError, ValueError):
            pass
        netscape.append(cookie)
    if netscape:
        return netscape

    # Last fallback: a raw HTTP Cookie header.
    header = raw.removeprefix("Cookie:").strip()
    jar = http.cookies.SimpleCookie()
    try:
        jar.load(header)
    except Exception:
        return []
    return [
        {"name": name, "value": morsel.value, "domain": ".google.com",
         "path": "/", "secure": True, "httpOnly": False}
        for name, morsel in jar.items()
    ]


def generate_missing_gemini_images(script: dict, media: list[dict], max_images: int = 5) -> list[dict]:
    """Use the signed-in Gemini web app for storyboard scenes lacking a relevant image."""
    raw_cookies = os.getenv("GEMINI_COOKIES", "").strip()
    if not raw_cookies:
        print("GEMINI_WEB_IMAGE_FALLBACK_SKIPPED: GEMINI_COOKIES secret is empty", flush=True)
        return []
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        print("GEMINI_WEB_IMAGE_FALLBACK_SKIPPED: Playwright unavailable:", type(exc).__name__, flush=True)
        return []

    cookies = _gemini_cookie_list(raw_cookies)
    if not cookies:
        print("GEMINI_WEB_IMAGE_FALLBACK_SKIPPED: cookie value is not a supported JSON cookie array or Cookie header", flush=True)
        return []

    scenes = (script.get("visual_plan") or {}).get("scenes", [])
    missing = []
    for scene in scenes:
        if scene.get("asset_type") != "image":
            continue
        queries = [str(scene.get("search_query", ""))] + [str(x) for x in (scene.get("alternate_search_queries") or [])]
        candidates = [x for x in media if x.get("media_type") == "image" and x.get("scene_no") == scene.get("scene_no")]
        best_score = max((_relevance(x.get("title", ""), x.get("description", ""), queries) for x in candidates), default=0.0)
        if best_score < 0.18:
            missing.append(scene)
    if not missing:
        print("GEMINI_WEB_IMAGE_FALLBACK_NOT_NEEDED: every image scene has a matching downloaded image", flush=True)
        return []

    generated = []
    output_dir = OUT / "media" / "gemini_generated"
    output_dir.mkdir(parents=True, exist_ok=True)
    print("GEMINI_WEB_IMAGE_FALLBACK_START:", "missing_scenes=", len(missing), "generation_limit=", max_images, flush=True)

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            try:
                context = browser.new_context(viewport={"width": 1440, "height": 1200}, device_scale_factor=1)
                context.add_cookies(cookies)
                page = context.new_page()
                page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=90000)
                page.wait_for_timeout(7000)
                if "accounts.google.com" in page.url or "ServiceLogin" in page.url:
                    raise RuntimeError("Gemini did not accept the supplied session; check that the exported cookies are current.")
                completed = 0
                for scene in missing[:max_images]:
                    query = str(scene.get("search_query") or script.get("topic") or "science research").strip()
                    description = str(scene.get("visual_description") or scene.get("narration_excerpt") or query).strip()
                    prompt = (
                        "Generate one original, highly relevant, photorealistic editorial science image for a Hindi educational vertical video. "
                        "Visual subject: " + query + ". Scene details: " + description[:700] + ". "
                        "Make the central scientific subject unmistakable, visually rich, realistic and factually plausible. "
                        "Create a clear 3:2 landscape educational visual, not a poster, card, slide, screenshot, or framed illustration. "
                        "Absolutely no text, letters, numbers, captions, title, header, top banner, top strip, footer, watermark, logo, UI, "
                        "border, outline, frame, picture frame, rectangular box, inset panel, rounded card, white margin, black margin, "
                        "split-screen, collage, or decorative corner marks. Do not place any separate object or graphic bar at the top. "
                        "The scientific scene itself must fill the entire canvas naturally from edge to edge, with no visible enclosing box. "
                        "Compose for a 3:2 landscape feed-video frame, with the main subject centered and enough visual detail."
                    )
                    before = set(page.locator("img").evaluate_all("(els) => els.map(e => e.currentSrc || e.src).filter(Boolean)"))
                    editor = page.locator("rich-textarea [contenteditable='true']").last
                    if editor.count() == 0:
                        editor = page.locator("[contenteditable='true']").last
                    if editor.count() == 0:
                        raise RuntimeError("Could not find Gemini's message composer; the web app layout may have changed.")
                    editor.fill(prompt)
                    editor.press("Enter")
                    chosen = None
                    for poll in range(90):
                        page.wait_for_timeout(2000)
                        items = page.locator("img").evaluate_all(
                            "(els) => els.map((e,i) => ({i,src:e.currentSrc||e.src,alt:e.alt||'',w:e.naturalWidth||0,h:e.naturalHeight||0}))"
                        )
                        fresh = [x for x in items if x["src"] and x["src"] not in before and x["w"] >= 400 and x["h"] >= 400]
                        if fresh:
                            fresh.sort(key=lambda x: (("generated" in x["alt"].lower()) * 10, x["w"] * x["h"]), reverse=True)
                            chosen = fresh[0]
                            break
                    if not chosen:
                        print("GEMINI_IMAGE_SCENE_TIMEOUT:", scene.get("scene_no"), flush=True)
                        continue
                    destination = output_dir / f"gemini_scene_{int(scene.get('scene_no') or completed+1):03d}.png"
                    page.locator("img").nth(chosen["i"]).screenshot(path=str(destination), timeout=45000)
                    from PIL import Image
                    with Image.open(destination) as image:
                        image.verify()
                    with Image.open(destination) as image:
                        width, height = image.size
                    if width < 300 or height < 300:
                        destination.unlink(missing_ok=True)
                        print("GEMINI_IMAGE_REJECTED_SMALL:", scene.get("scene_no"), width, height, flush=True)
                        continue
                    import hashlib
                    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
                    record = {
                        "source": "Gemini web image generation",
                        "title": query,
                        "description": description,
                        "url": "https://gemini.google.com/app",
                        "file": str(destination.relative_to(ROOT)),
                        "media_type": "image",
                        "bytes": destination.stat().st_size,
                        "sha256": digest,
                        "natural_dimensions": [width, height],
                        "downloaded_original_media": False,
                        "ai_generated": True,
                        "scene_no": scene.get("scene_no"),
                    }
                    generated.append(record)
                    scene["gemini_generated_image"] = record["file"]
                    completed += 1
                    print("GEMINI_IMAGE_GENERATED:", scene.get("scene_no"), record["file"], width, height, flush=True)
                    page.wait_for_timeout(8000)
                context.close()
            finally:
                browser.close()
    except Exception as exc:
        print("GEMINI_WEB_IMAGE_FALLBACK_FAILED_CONTINUING:", type(exc).__name__, str(exc)[:180], flush=True)
    print("GEMINI_WEB_IMAGE_FALLBACK_TOTAL:", len(generated), flush=True)
    return generated

def validate_audio(path: Path):
    if not path.is_file() or path.stat().st_size < 1000:
        raise RuntimeError("Chatterbox WAV is missing or empty.")
    import subprocess
    info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)], text=True))
    streams = [x for x in info.get("streams", []) if x.get("codec_type") == "audio"]
    if not streams:
        raise RuntimeError("Chatterbox output has no audio stream.")
    return streams[0]



def create_gemini_editing_plan(script: dict, audio_path: Path, media: list[dict], srt_path: Path | None = None) -> dict:
    """Ask Gemini Vision for a fresh, per-video edit decision list and validate it for FFmpeg."""
    import subprocess, io, re
    from PIL import Image, ImageDraw, ImageFont

    audio_path=Path(audio_path).resolve()
    probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(audio_path)],text=True))
    audio_stream=next(x for x in probe.get("streams",[]) if x.get("codec_type")=="audio")
    audio_duration=float(probe.get("format",{}).get("duration") or 0)
    if audio_duration<=0: raise RuntimeError("Gemini edit planner received audio with no valid duration.")
    audio_meta={"file":audio_path.name,"description":"Single-speaker Hindi Chatterbox narration; align visual cuts to the actual spoken phrases and their SRT timestamps.",
        "duration_seconds":round(audio_duration,3),"codec":audio_stream.get("codec_name"),
        "sample_rate_hz":int(audio_stream.get("sample_rate") or 0),"channels":audio_stream.get("channels"),
        "bit_rate":audio_stream.get("bit_rate"),"file_bytes":audio_path.stat().st_size}
    transcript=""
    if srt_path and Path(srt_path).is_file():
        raw=Path(srt_path).read_text(encoding="utf-8",errors="replace")
        transcript=" ".join(line.strip() for line in raw.splitlines()
            if line.strip() and not line.strip().isdigit() and "-->" not in line)
    if not transcript:
        transcript=str(script.get("narration") or script.get("voiceover") or script.get("script") or "")
    if not transcript:
        transcript=json.dumps(script,ensure_ascii=False)[:16000]
    # Preserve word/phrase timing from Chatterbox SRT so Gemini can align every visual beat.
    timed_cues=[]
    if srt_path and Path(srt_path).is_file():
        srt_text=Path(srt_path).read_text(encoding="utf-8",errors="replace")
        for block in re.split(r"\n\s*\n",srt_text.strip()):
            match=re.search(r"(\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,.]\d{3})",block)
            if not match: continue
            words=" ".join(x.strip() for x in block.splitlines()[1:] if x.strip())
            def _srt_seconds(value):
                hh,mm,tail=value.replace(",",".").split(":")
                return round(int(hh)*3600+int(mm)*60+float(tail),3)
            if words: timed_cues.append({"start_seconds":_srt_seconds(match.group(1)),"end_seconds":_srt_seconds(match.group(2)),"text":words})
    # Measure audio loudness; Gemini receives technical audio facts, not just a filename.
    audio_meta["transcript_characters"]=len(transcript)
    audio_meta["timed_transcript_cues"]=len(timed_cues)
    try:
        loudness=subprocess.run(["ffmpeg","-hide_banner","-i",str(audio_path),"-af","volumedetect","-f","null","-"],
            text=True,capture_output=True,check=False).stderr
        for metric in ("mean_volume","max_volume"):
            found=re.search(metric+r":\s*(-?[0-9.]+ dB)",loudness)
            if found: audio_meta[metric]=found.group(1)
    except Exception as exc:
        print("EDIT_PLAN_AUDIO_ANALYSIS_WARNING:",type(exc).__name__,flush=True)

    allowed_transitions=["fade","smoothleft","smoothright","dissolve","wipeleft","wiperight","wipeup","wipedown",
        "slideleft","slideright","slideup","slidedown","circleopen","circleclose","radial","pixelize",
        "diagtl","diagtr","diagbl","diagbr","zoomin","fadeblack","fadewhite"]
    allowed_motions=["slow_zoom_in","slow_zoom_out","pan_left_to_right","pan_right_to_left","tilt_up","tilt_down","subtle_parallax","static"]
    inventory=[]
    tile_items=[]
    for index,item in enumerate(media,1):
        path=ROOT/str(item.get("file",""))
        if not path.is_file(): continue
        asset_id=f"A{index:03d}"
        entry={"asset_id":asset_id,"file":str(item.get("file")),"media_type":item.get("media_type"),
            "source":item.get("source",""),"title":item.get("title",""),
            "description":item.get("description",""),"url":item.get("url",""),
            "ai_generated":bool(item.get("ai_generated")),"article_screenshot":bool(item.get("is_article_screenshot_collage")),
            "source_evidence":bool(item.get("is_source_evidence")),"evidence_index":item.get("evidence_index"),
            "claim_text":item.get("claim_text",""),"exact_quote":item.get("exact_quote",""),"locator":item.get("locator",""),
            "width":item.get("width") or (item.get("natural_dimensions") or [None,None])[0],
            "height":item.get("height") or (item.get("natural_dimensions") or [None,None])[1],
            "bytes":path.stat().st_size}
        if entry["media_type"]=="image":
            try:
                with Image.open(path) as im:
                    entry["width"],entry["height"]=im.size
                    im.thumbnail((260,360),Image.Resampling.LANCZOS)
                    tile_items.append((asset_id,im.convert("RGB").copy(),entry["title"],entry["description"]))
            except Exception as exc:
                print("EDIT_PLAN_IMAGE_METADATA_WARNING:",asset_id,type(exc).__name__,flush=True)
        elif entry["media_type"]=="video":
            try:
                frame=subprocess.run(["ffmpeg","-y","-hide_banner","-loglevel","error","-ss","1","-i",str(path),
                    "-frames:v","1","-vf","scale=260:360:force_original_aspect_ratio=decrease","-f","image2pipe","-vcodec","mjpeg","-"],
                    check=True,capture_output=True).stdout
                with Image.open(io.BytesIO(frame)) as im: tile_items.append((asset_id,im.convert("RGB").copy(),entry["title"],entry["description"]))
            except Exception as exc:
                print("EDIT_PLAN_VIDEO_THUMBNAIL_WARNING:",asset_id,type(exc).__name__,flush=True)
        inventory.append(entry)
    if not inventory: raise RuntimeError("Gemini edit planner has no usable media inventory.")
    asset_summary={"total":len(inventory),
        "images":sum(x.get("media_type")=="image" for x in inventory),
        "videos":sum(x.get("media_type")=="video" for x in inventory),
        "original_source_assets":sum(not x.get("ai_generated") for x in inventory),
        "ai_generated_assets":sum(bool(x.get("ai_generated")) for x in inventory),
        "article_screenshot_assets":sum(bool(x.get("article_screenshot")) for x in inventory)}
    print("GEMINI_EDIT_ASSET_COUNTS:",json.dumps(asset_summary,ensure_ascii=False),flush=True)
    # Visual contact sheet is sent to Gemini only; it is never inserted into the published video.
    columns=4; cell_w,cell_h=300,430
    rows=max(1,(len(tile_items)+columns-1)//columns)
    sheet=Image.new("RGB",(columns*cell_w,rows*cell_h),(24,28,36))
    draw=ImageDraw.Draw(sheet)
    for i,(asset_id,im,title,description) in enumerate(tile_items):
        x=(i%columns)*cell_w; y=(i//columns)*cell_h
        sheet.paste(im,(x+(cell_w-im.width)//2,y+8))
        draw.text((x+8,y+374),asset_id,fill=(255,235,120))
        draw.text((x+8,y+392),str(title)[:38],fill=(245,245,245))
        draw.text((x+8,y+410),str(description)[:38],fill=(190,200,210))
    contact_bytes=io.BytesIO()
    sheet.save(contact_bytes,format="JPEG",quality=82,optimize=True)
    sheet_bytes=contact_bytes.getvalue()

    # Unique per-run variation: the plan is deliberately never loaded from a prior checkpoint.
    style=random.SystemRandom().choice([
        "documentary newsroom pacing with restrained purposeful cuts",
        "fast investigative montage with deliberate pauses for important evidence",
        "visual contrast and match-cut driven editorial storytelling",
        "measured opening evidence sequence followed by varied rhythmic scene changes",
        "dynamic public-affairs explainer with occasional longer visual holds",
        "constitutional educational storytelling with authentic documents, institutions, maps and explanatory context shots"])
    nonce=f"{datetime.now(timezone.utc).isoformat()}-{random.SystemRandom().getrandbits(64):016x}"
    prompt=(
      "You are the lead professional video editor and visual director for this one Hindi Constitution education video. "
      "Create a NEW editing plan for THIS run; do not reuse a generic or previous plan. The editing style brief for this run is: "+style+". "
      "You are given the exact narration transcript, Chatterbox audio metadata, an asset inventory with descriptions and a contact sheet labelled with asset IDs. "
      "Inspect the actual contact sheet, match every selected asset to the spoken meaning, and decide which image/video belongs at each exact narration beat. "
      "Build a complete, chronologically ordered edit decision list for a 9:16 portrait, 1080x1920, 30 fps Reel video. "
      "Use only asset_id values present in the inventory. Prefer relevant original downloaded photographs and public footage; use FLUX/AI images only where real media does not cover the beat. "
      "Include original article-page screenshots where useful, but keep each article page as a large readable shot, not a tiny collage. "
      "Do not invent a photo's identity, event, date or context. Do not put any text on the published video: no titles, subtitles, captions, labels, lower-thirds, logos or watermarks. "
      "Use varied transitions and camera motions only when they help the story; avoid repeating the same transition consecutively. "
      "Match clip timing to the actual spoken words and keep the full audio covered. "
      "Return ONLY valid JSON matching this schema: "
      "{'plan_version':'1.0','run_nonce':'string','creative_direction':'string','total_audio_seconds':number,"
      "'clips':[{'order':integer,'asset_id':'A001','duration_seconds':number,'narration_start_seconds':number,"
      "'narration_end_seconds':number,'spoken_words':'exact short transcript excerpt','visual_reason':'string',"
      "'motion':'slow_zoom_in|slow_zoom_out|pan_left_to_right|pan_right_to_left|tilt_up|tilt_down|subtle_parallax|static',"
      "'transition_in':'fade|smoothleft|smoothright|dissolve|wipeleft|wiperight|wipeup|wipedown|slideleft|slideright|slideup|slidedown|circleopen|circleclose|radial|pixelize|diagtl|diagtr|diagbl|diagbr|zoomin|fadeblack|fadewhite',"
      "'transition_seconds':number,'fit_mode':'contain|cover','source_start_seconds':number}],"
      "'editing_notes':['string']} . "
      "Every clip duration must be at least 1.0 second; clip list must cover the entire narration from 0 to the audio duration without gaps. "
      "For video assets, source_start_seconds must be within the source clip if known; for images use 0. "
      "No new images should be generated by this planning step. "
      "RUN_NONCE: "+nonce+
      "\nAUDIO_METADATA_AND_MEASURED_LOUDNESS:\n"+json.dumps(audio_meta,ensure_ascii=False)+
      "\nTIMESTAMPED_SPEECH_CUES_FROM_CHATTERBOX_SRT:\n"+json.dumps(timed_cues,ensure_ascii=False)[:30000]+
      "\nEXACT_FULL_AUDIO_TRANSCRIPT:\n"+transcript[:24000]+
      "\nSCRIPT_AND_TOPIC:\n"+json.dumps({k:v for k,v in script.items() if k not in {"visual_plan"}},ensure_ascii=False)[:12000]+
      "\nASSET_COUNTS:\n"+json.dumps(asset_summary,ensure_ascii=False)+
      "\nASSET_INVENTORY_WITH_DESCRIPTIONS_AND_DIMENSIONS:\n"+json.dumps(inventory,ensure_ascii=False)[:26000]+
      "\nALLOWED_MOTIONS:"+json.dumps(allowed_motions)+
      "\nALLOWED_TRANSITIONS:"+json.dumps(allowed_transitions)
    )
    routes=_model_routes("editing_plan")
    for route_index,(provider,model) in enumerate(routes):
        for attempt in range(1,4):
            client=None
            try:
                client=_gemini_client()
                result=run_with_heartbeat(
                    lambda: client.models.generate_content(
                        model=model,
                        contents=[prompt,types.Part.from_bytes(data=sheet_bytes,mime_type="image/jpeg")],
                        config=types.GenerateContentConfig(response_mime_type="application/json",
                            thinking_config=types.ThinkingConfig(thinking_level="high"))),
                    label="EDITING_PLAN", model=model)
                plan=json.loads((result.text or "").strip())
                if not isinstance(plan,dict) or not isinstance(plan.get("clips"),list) or not plan["clips"]:
                    raise ValueError("Gemini editing plan must contain a non-empty clips list.")
                asset_ids={x["asset_id"] for x in inventory}
                cursor=0.0; clips=[]; previous_transition=None
                for order,clip in enumerate(plan["clips"],1):
                    if not isinstance(clip,dict) or clip.get("asset_id") not in asset_ids:
                        raise ValueError("Gemini selected an unknown asset_id.")
                    duration=float(clip.get("duration_seconds") or 0)
                    start=float(clip.get("narration_start_seconds",cursor))
                    end=float(clip.get("narration_end_seconds",start+duration))
                    if duration<1.0 or end<=start or abs((end-start)-duration)>0.75:
                        raise ValueError("Gemini clip timing is invalid.")
                    if abs(start-cursor)>0.35:
                        raise ValueError(f"Gemini timeline gap/overlap at clip {order}: expected {cursor:.2f}, got {start:.2f}.")
                    motion=str(clip.get("motion") or "static")
                    transition=str(clip.get("transition_in") or "fade")
                    if motion not in allowed_motions or transition not in allowed_transitions:
                        raise ValueError("Gemini selected an unsupported FFmpeg motion or transition.")
                    if transition==previous_transition:
                        raise ValueError("Gemini repeated the same transition in consecutive clips.")
                    previous_transition=transition
                    transition_seconds=max(0.2,min(0.8,float(clip.get("transition_seconds") or 0.4)))
                    # Add the incoming overlap to each clip after the first. This makes
                    # xfade's overlap subtraction preserve the full narration duration.
                    render_duration=duration+(transition_seconds if order>1 else 0.0)
                    clean=dict(clip); clean.update({"order":order,"duration_seconds":duration,
                        "render_duration_seconds":render_duration,
                        "narration_start_seconds":cursor,"narration_end_seconds":cursor+duration,
                        "motion":motion,"transition_in":transition,
                        "transition_seconds":transition_seconds,
                        "fit_mode":"contain" if clip.get("fit_mode")=="contain" else "cover",
                        "source_start_seconds":max(0.0,float(clip.get("source_start_seconds") or 0.0))})
                    clips.append(clean); cursor+=duration
                if cursor<audio_duration-0.75:
                    raise ValueError(f"Gemini timeline is short by {audio_duration-cursor:.2f} seconds.")
                if cursor>audio_duration+max(5.0,len(clips)*0.8):
                    raise ValueError("Gemini timeline is substantially longer than the narration.")
                if abs(cursor-audio_duration)>max(1.5,len(clips)*0.25):
                    raise ValueError(f"Gemini timeline duration {cursor:.2f}s does not match audio {audio_duration:.2f}s.")
                plan.update({"plan_version":"1.0","run_nonce":nonce,"model_used":model,
                    "creative_direction":str(plan.get("creative_direction") or style),
                    "total_audio_seconds":audio_duration,"clips":clips,
                    "asset_inventory":inventory,"audio_metadata":audio_meta,
                    "transcript_source":"Chatterbox narration.srt" if srt_path and Path(srt_path).is_file() else "approved script",
                    "timestamped_speech_cues":timed_cues})
                print("GEMINI_EDITING_PLAN_ACCEPTED:",model,"clips=",len(clips),
                    "audio_seconds=",round(audio_duration,2),"style=",plan["creative_direction"],flush=True)
                for clip in clips:
                    print("GEMINI_EDIT_CLIP:",clip["order"],clip["asset_id"],
                        f"{clip['narration_start_seconds']:.2f}-{clip['narration_end_seconds']:.2f}",
                        clip["motion"],clip["transition_in"],clip.get("spoken_words","")[:90],flush=True)
                return plan
            except Exception as exc:
                print("GEMINI_EDITING_PLAN_RETRY:",model,"attempt",attempt,"of 3",
                    type(exc).__name__,str(exc)[:220],flush=True)
                if attempt < 3 or route_index < len(routes) - 1:
                    print("GEMINI_EDITING_PLAN_RETRY_WAIT: 10 seconds",flush=True)
                    time.sleep(10)
            finally:
                if client is not None:
                    try: client.close()
                    except Exception: pass

        print("GEMINI_EDITING_PLAN_SWITCHING_MODEL:",model,"after 3 attempts",flush=True)
    raise RuntimeError("All configured Gemini routes failed to produce a valid editing plan; checkpoints and generated media remain available for resume.")


def _camera_motion_filter(motion: str, duration: float) -> str:
    """Return a bounded FFmpeg zoompan filter for a still image."""
    frames = max(1, int(max(1.0, float(duration)) * 30))
    motion = str(motion or "slow_zoom_in").strip().lower()
    if motion == "slow_zoom_out":
        return "zoompan=z='if(eq(on,1),1.08,max(1.0,zoom-0.0008))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"
    if motion == "pan_left_to_right":
        return f"zoompan=z='1.06':x='(iw-iw/zoom)*min(on/{frames},1)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"
    if motion == "pan_right_to_left":
        return f"zoompan=z='1.06':x='(iw-iw/zoom)*(1-min(on/{frames},1))':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"
    if motion == "tilt_up":
        return f"zoompan=z='1.06':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-min(on/{frames},1))':d=1:s=1080x1920:fps=30"
    if motion == "tilt_down":
        return f"zoompan=z='1.06':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*min(on/{frames},1)':d=1:s=1080x1920:fps=30"
    if motion == "subtle_parallax":
        return f"zoompan=z='1.045':x='iw/2-(iw/zoom/2)+(iw-iw/zoom)*0.08*sin(on/{frames}*PI)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"
    return "zoompan=z='min(zoom+0.0008,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"


def _create_procedural_documentary_fallback(scene_no: int, shot_id: str) -> Path:
    """Last-resort, non-AI vector illustration; avoids blank frames without pretending to be source media."""
    from PIL import Image, ImageDraw, ImageFilter
    import math
    folder=OUT/"media"/"procedural_fallbacks"
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/f"scene_{int(scene_no):03d}_{re.sub(r'[^A-Za-z0-9_-]','_',str(shot_id))}.png"
    if target.is_file():
        return target
    width,height=1080,1920
    image=Image.new("RGB",(width,height),(18,30,48))
    draw=ImageDraw.Draw(image,"RGBA")
    for radius in range(520,160,-60):
        alpha=max(8,34-(520-radius)//12)
        draw.ellipse((810-radius,500-radius,810+radius,500+radius),
                     fill=(39,59,82,alpha),outline=(150,177,205,20),width=2)
    # Subtle editorial geometry and a clearly illustrative open-volume motif.
    for radius in range(420,180,-48):
        draw.ellipse((810-radius,500-radius,810+radius,500+radius),
                     outline=(150,177,205,22),width=2)
    draw.polygon([(310,350),(790,405),(790,820),(310,730)],fill=(225,215,190,255),outline=(247,238,218,255))
    draw.polygon([(830,405),(1310,350),(1310,730),(830,820)],fill=(239,230,207,255),outline=(255,247,225,255))
    draw.polygon([(790,405),(810,405),(830,405),(830,820),(810,850),(790,820)],fill=(104,83,61,255))
    for row in range(8):
        y=455+row*38
        draw.line((370,y,735,y+35),fill=(93,104,112,100),width=4)
        draw.line((865,y+35,1230,y),fill=(93,104,112,100),width=4)
    draw.line((310,350,790,405),fill=(255,255,255,180),width=5)
    draw.line((830,405,1310,350),fill=(255,255,255,180),width=5)
    # Abstract constitutional wheel motif; decorative, not a reproduced official seal.
    cx,cy=810,250
    draw.ellipse((cx-76,cy-76,cx+76,cy+76),outline=(185,204,224,150),width=5)
    draw.ellipse((cx-12,cy-12,cx+12,cy+12),fill=(185,204,224,170))
    for angle in range(0,360,15):
        rad=math.radians(angle)
        draw.line((cx+18*math.cos(rad),cy+18*math.sin(rad),
                   cx+69*math.cos(rad),cy+69*math.sin(rad)),fill=(185,204,224,135),width=3)
    image=image.filter(ImageFilter.GaussianBlur(0.25))
    image.save(target,optimize=True)
    print("PROCEDURAL_DOCUMENTARY_FALLBACK_CREATED:",scene_no,shot_id,str(target),flush=True)
    return target


def render(script: dict, media: list[dict], audio_path: Path, editing_plan: dict | None = None):
    import subprocess, math
    validate_audio(audio_path)
    target=OUT/"final_space_reel.mp4"
    plan_scenes=(script.get("visual_plan") or {}).get("scenes",[])
    units=[]
    if editing_plan:
        inventory=editing_plan.get("asset_inventory",[])
        asset_map={x["asset_id"]:x for x in inventory}
        media_by_file={str(x.get("file")):x for x in media}
        for clip in editing_plan.get("clips",[]):
            asset=asset_map.get(clip.get("asset_id"))
            if not asset: raise RuntimeError("Editing plan references unknown asset: "+str(clip.get("asset_id")))
            source=media_by_file.get(str(asset.get("file")),asset)
            asset_path=ROOT/str(asset.get("file",""))
            if not asset_path.is_file(): raise RuntimeError("Editing plan asset file missing: "+str(asset_path))
            shot=dict(clip)
            shot["motion"]=clip.get("motion","static")
            shot["transition_in"]=clip.get("transition_in","fade")
            shot["article_source_collage"]=bool(source.get("is_article_screenshot_collage") or asset.get("article_screenshot"))
            shot["source_evidence"]=bool(source.get("is_source_evidence") or asset.get("source_evidence"))
            units.append((asset_path,asset.get("media_type")=="image",float(clip.get("render_duration_seconds") or clip["duration_seconds"]),shot))
        print("FFMPEG_APPLYING_GEMINI_EDITING_PLAN:",len(units),"ordered clips",flush=True)
    else:
        for scene_index,scene in enumerate(plan_scenes,1):
            scene_no=int(scene.get("scene_no") or scene_index)
            shots=scene.get("shots") if isinstance(scene.get("shots"),list) else [scene]
            for shot_index,shot in enumerate(shots,1):
                shot_id=str(shot.get("shot_id") or f"{scene_no:02d}{chr(64+shot_index)}")
                kind=shot.get("asset_type") or scene.get("asset_type","image")
                queries=shot.get("search_queries") or [shot.get("search_query") or scene.get("search_query","")]
                candidates=[x for x in media if int(x.get("scene_no") or -1)==scene_no and str(x.get("shot_id") or "")==shot_id and x.get("media_type") in {kind,"video"}]
                if not candidates:
                    candidates=[x for x in media if int(x.get("scene_no") or -1)==scene_no and x.get("media_type")==kind]
                selected=None
                # Prefer relevant real-world source media over FLUX illustrations.
                # An unrelated source asset must never displace a better-matched generated fallback.
                candidates=[x for x in candidates if not x.get("is_article_screenshot_collage")]
                if candidates:
                    source_candidates=[x for x in candidates if not x.get("ai_generated")]
                    source_best=max(source_candidates,key=lambda x:(_relevance(x.get("title",""),x.get("description",""),queries)+(0.10 if x.get("media_type")=="video" else 0.0)),default=None)
                    source_score=_relevance(source_best.get("title",""),source_best.get("description",""),queries) if source_best else 0.0
                    if source_best and source_score>=0.12:
                        selected=source_best
                        print("SOURCE_MEDIA_PREFERRED_OVER_FLUX:",scene_no,shot_id,selected.get("source",""),selected.get("media_type"),flush=True)
                    else:
                        selected=max(candidates,key=lambda x:(_relevance(x.get("title",""),x.get("description",""),queries)+(0.08 if x.get("media_type")=="video" else 0.0)))
                if selected:
                    units.append((ROOT/selected["file"],selected.get("media_type")=="image",float(shot.get("duration_seconds") or 5),shot))
                else:
                    # Do not substitute an empty dark card. Reuse a real, episode-sourced visual
                    # only when its provenance is known; otherwise let the article-source capture
                    # serve as the scene's documentary fallback.
                    article_fallback=next((x for x in media if x.get("captured_from_article_pages") and x.get("file")),None)
                    global_candidates=[x for x in media if x.get("media_type") in {"image","video"}
                        and not x.get("is_article_screenshot_collage")
                        and (ROOT/str(x.get("file",""))).is_file()]
                    global_best=max(global_candidates,key=lambda x:_relevance(
                        x.get("title",""),x.get("description",""),queries),default=None)
                    fallback=article_fallback or (global_best if global_best and
                        _relevance(global_best.get("title",""),global_best.get("description",""),queries)>=0.12 else None)
                    if fallback:
                        fallback_path=ROOT/str(fallback["file"])
                        fallback_image=fallback.get("media_type")=="image"
                        fallback_shot=dict(shot)
                        fallback_shot["motion"]="slow_zoom_in" if fallback_image else "static"
                        fallback_shot["source_fallback"]=True
                        print("SOURCE_MEDIA_FALLBACK_USED:",scene_no,shot_id,fallback.get("source",""),flush=True)
                        units.append((fallback_path,fallback_image,float(shot.get("duration_seconds") or 5),fallback_shot))
                    else:
                        # Last resort only: a clean, explicitly logged procedural illustration.
                        # It is never labeled as a photograph or source evidence and prevents media outages
                        # from blocking narration/render completion.
                        fallback_path=_create_procedural_documentary_fallback(scene_no,shot_id)
                        print("MEDIA_SEARCH_EXHAUSTED_PROCEDURAL_FALLBACK_USED:",scene_no,shot_id,flush=True)
                        fallback_shot=dict(shot)
                        fallback_shot["motion"]="slow_zoom_in"
                        fallback_shot["procedural_fallback"]=True
                        units.append((fallback_path,True,float(shot.get("duration_seconds") or 5),fallback_shot))
    if not editing_plan:
        article_collage=next((x for x in media if x.get("is_article_screenshot_collage") and x.get("file")),None)
        if article_collage:
            units.insert(0,(ROOT/article_collage["file"],False,4.8,{"article_source_collage":True}))
            print("ARTICLE_COLLAGE_OPENING_BEAT_ENABLED: gentle motion and smooth transition",flush=True)
    if not units:
        units=[(ROOT/x["file"],x.get("media_type")=="image",5.0,{}) for x in media if x.get("media_type") in {"image","video"}]
    if not units: raise RuntimeError("No validated visual assets are available for rendering.")
    audio_info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","json",str(audio_path)],text=True))
    audio_duration=float(audio_info["format"]["duration"])
    transition=.45
    sequence=[]
    if editing_plan:
        sequence=[(path,is_image,max(1.0,duration),shot) for path,is_image,duration,shot in units]
        print("GEMINI_EDITING_PLAN_SEQUENCE_LOCKED: renderer will not reorder clips",flush=True)
    else:
        timeline=0.0; cursor=0
        while timeline < audio_duration and len(sequence)<500:
            path,is_image,duration,shot=units[cursor%len(units)]
            duration=max(2.0,min(20.0,duration))
            sequence.append((path,is_image,duration,shot))
            timeline+=duration-transition if sequence else duration
            cursor+=1
    inputs=[]
    for path,is_image,_,shot in sequence:
        if is_image:
            inputs += ["-loop","1","-framerate","30","-i",str(path)]
        else:
            source_start=max(0.0,float(shot.get("source_start_seconds") or 0.0))
            if source_start>0: inputs += ["-ss",f"{source_start:.3f}"]
            inputs += ["-stream_loop","-1","-i",str(path)]
    inputs += ["-i",str(audio_path)]
    filters=[]; labels=[]
    for i,(_,is_image,duration,shot) in enumerate(sequence):
        if shot.get("article_source_collage") or shot.get("source_evidence"):
            filters.append(f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p,trim=duration={duration:.3f},settb=AVTB,setpts=PTS-STARTPTS[v{i}]")
        else:
            motion = _camera_motion_filter(shot.get("motion", "slow_zoom_in"), duration) if is_image and shot.get("motion") != "static" and not shot.get("source_evidence") else ""
            motion_stage = f",{motion}" if motion else ""
            fit_mode=shot.get("fit_mode","contain")
            foreground_scale=("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
                if fit_mode=="cover" else "scale=1620:1080:force_original_aspect_ratio=decrease")
            filters.append(f"[{i}:v]split=2[bgraw{i}][fgraw{i}];[bgraw{i}]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:12[bg{i}];[fgraw{i}]{foreground_scale}[fg{i}];[bg{i}][fg{i}]overlay=(W-w)/2:(H-h)/2{motion_stage},setsar=1,fps=30,format=yuv420p,trim=duration={duration:.3f},settb=AVTB,setpts=PTS-STARTPTS[v{i}]")
            if is_image:
                print("FFMPEG_CAMERA_MOTION_APPLIED:", i, shot.get("motion", "slow_zoom_in"), flush=True)
        labels.append(f"[v{i}]")
    current=labels[0]; offset=sequence[0][2]
    # Shuffle a broad transition palette for each video; avoid a repetitive fixed cycle.
    transitions=["fade","smoothleft","smoothright","dissolve","wipeleft","wiperight","wipeup","wipedown",
                 "slideleft","slideright","slideup","slidedown","circleopen","circleclose","radial",
                 "pixelize","diagtl","diagtr","diagbl","diagbr","zoomin","fadeblack","fadewhite"]
    random.shuffle(transitions)
    previous_transition=None
    for i in range(1,len(sequence)):
        transition_name=str(sequence[i][3].get("transition_in") or transitions[(i-1)%len(transitions)]) if editing_plan else transitions[(i-1)%len(transitions)]
        transition_duration=max(0.2,min(0.8,float(sequence[i][3].get("transition_seconds") or transition))) if editing_plan else transition
        if transition_name==previous_transition and not editing_plan:
            transition_name=transitions[i%len(transitions)]
        nxt=f"[vx{i}]"
        filters.append(f"{current}{labels[i]}xfade=transition={transition_name}:duration={transition_duration}:offset={max(0.1,offset-transition_duration):.3f}{nxt}")
        print("FFMPEG_TRANSITION_SELECTED:",i,transition_name,flush=True)
        previous_transition=transition_name
        current=nxt; offset+=sequence[i][2]-transition_duration
    # Narration is audio-only. Never burn captions, titles, labels or subtitles into the video.
    if editing_plan:
        planned_duration=sum(x[2] for x in sequence)-sum(max(0.2,min(0.8,float(x[3].get("transition_seconds") or transition))) for x in sequence[1:])
        pad_seconds=max(0.0,audio_duration-planned_duration)
        filters.append(f"{current}tpad=stop_mode=clone:stop_duration={pad_seconds:.3f},format=yuv420p[vout]")
    else:
        filters.append(f"{current}format=yuv420p[vout]")
    print("VIDEO_TEXT_OVERLAYS_DISABLED: no subtitles, captions or titles are rendered", flush=True)
    command=["ffmpeg","-y","-hide_banner","-loglevel","error",*inputs,"-filter_complex",";".join(filters),
             "-map","[vout]","-map",f"{len(sequence)}:a:0","-shortest","-c:v","libx264","-preset","veryfast",
             "-crf","23","-pix_fmt","yuv420p","-c:a","aac","-b:a","160k","-movflags","+faststart",str(target)]
    subprocess.run(command,check=True)
    probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(target)],text=True))
    video=next(x for x in probe["streams"] if x["codec_type"]=="video")
    if (video.get("width"),video.get("height"))!=(1080,1920): raise RuntimeError("Rendered video is not 1080x1920 (9:16).")
    print("SHOT_LEVEL_RENDER_COMPLETE: shots=",len(sequence),"audio_seconds=",round(audio_duration,2),flush=True)
    return target


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", help="Validated Chatterbox WAV returned by Kaggle; omit for research/media-only stage.")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    history = load_published_history()
    research, script = discover_unique_script(history)
    (OUT / "exa_research.json").write_text(json.dumps(research, ensure_ascii=False, indent=2), encoding="utf-8")
    plan = make_visual_plan(script, research)
    script["visual_plan"] = plan
    media = load_checkpoint("media_manifest")
    if media is None:
        media = collect_media_for_scenes(script, research)
        save_checkpoint("media_manifest", media)
    else:
        print("MEDIA_COLLECTION_SKIPPED: completed checkpoint already exists", flush=True)
    if not media: raise RuntimeError("No usable downloaded visual assets are available.")
    script["visual_plan"] = plan
    (OUT / "visual_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "media_manifest.json").write_text(json.dumps(media, ensure_ascii=False, indent=2), encoding="utf-8")
    print("RESEARCH_AND_MEDIA_PREFLIGHT_OK", "images=", sum(x["media_type"] == "image" for x in media),
          "videos=", sum(x["media_type"] == "video" for x in media), flush=True)
    if args.audio:
        video = render(script, media, Path(args.audio).resolve())
        print("SPACE_REEL_READY:", video, flush=True)
    else:
        print("WAITING_FOR_CHATTERBOX_KAGGLE_AUDIO: no Piper fallback; no video published.", flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("SPACE_REEL_PIPELINE_FAILED:", str(exc), file=sys.stderr)
        raise