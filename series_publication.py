#!/usr/bin/env python3
"""Persistent publication ledger for the Constitution video series.

Only successful Meta publish responses are recorded. A rendered/uploaded artifact
without a Facebook or Instagram media ID is never considered the latest episode.
"""
from __future__ import annotations
import base64, json, os, time
from datetime import datetime, timezone
from pathlib import Path
import requests

LEDGER_PATH = "data/constitution_publication_ledger.json"
DEFAULT_FACEBOOK_PAGE_ID = "116287034717040"
API = "https://api.github.com"

def ledger_path_for_page(page_id=None):
    page = str(page_id or os.getenv("FB_PAGE_ID") or DEFAULT_FACEBOOK_PAGE_ID).strip()
    if not page or page == DEFAULT_FACEBOOK_PAGE_ID:
        return LEDGER_PATH
    import re
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", page).strip("_")
    if not safe:
        raise ValueError("Facebook Page ID cannot be converted into a safe ledger key.")
    return f"data/pages/{safe}/constitution_publication_ledger.json"

def _headers():
    token = (os.getenv("GH_HISTORY_TOKEN") or os.getenv("GITHUB_TOKEN") or "").strip()
    if not token:
        raise RuntimeError("GitHub token missing; cannot safely record publication.")
    return {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}

def _request(method, url, **kwargs):
    last = None
    for attempt in range(3):
        try:
            response = requests.request(method, url, headers=_headers(), timeout=30, **kwargs)
            if response.status_code in (409, 422) and attempt < 2:
                last = RuntimeError("Publication ledger changed concurrently")
                time.sleep(2)
                continue
            response.raise_for_status()
            return response
        except Exception as exc:
            last = exc
            if attempt < 2:
                time.sleep(2)
    raise RuntimeError("Could not persist publication ledger") from last

def load_ledger(repo=None, branch=None):
    repo = repo or os.getenv("GITHUB_REPOSITORY", "govindaala/got_social_publishar")
    branch = branch or os.getenv("GITHUB_HISTORY_BRANCH", "constitution-series-progress")
    ledger_path = ledger_path_for_page()
    url = f"{API}/repos/{repo}/contents/{ledger_path}"
    response = requests.get(url, headers=_headers(), params={"ref": branch}, timeout=30)
    if response.status_code == 404:
        return {"schema_version": 1, "publications": []}, None
    response.raise_for_status()
    item = response.json()
    ledger = json.loads(base64.b64decode(item["content"]).decode("utf-8"))
    if not isinstance(ledger, dict) or not isinstance(ledger.get("publications", []), list):
        raise RuntimeError("Publication ledger has an invalid schema; refusing to guess resume position.")
    return ledger, item.get("sha")

def record_publication(platform, media_id, script, artifact_name=None, run_id=None, run_number=None):
    platform = str(platform).lower().strip()
    media_id = str(media_id).strip()
    if platform not in {"facebook", "instagram"} or not media_id:
        raise ValueError("Only a confirmed Facebook/Instagram media ID can be recorded.")
    repo = os.getenv("GITHUB_REPOSITORY", "govindaala/got_social_publishar")
    branch = os.getenv("GITHUB_HISTORY_BRANCH", "constitution-series-progress")
    ledger_path = ledger_path_for_page()
    url = f"{API}/repos/{repo}/contents/{ledger_path}"
    get = requests.get(url, headers=_headers(), params={"ref": branch}, timeout=30)
    if get.status_code == 404:
        ledger, sha = {"schema_version": 1, "publications": []}, None
    else:
        get.raise_for_status()
        item = get.json()
        ledger = json.loads(base64.b64decode(item["content"]).decode("utf-8"))
        sha = item.get("sha")
    run_id = str(run_id or os.getenv("GITHUB_RUN_ID", ""))
    # Meta may return duplicate job retries; same run/platform/media ID is idempotent.
    if any(x.get("run_id") == run_id and x.get("platform") == platform and x.get("media_id") == media_id
           for x in ledger.get("publications", [])):
        print("PUBLICATION_LEDGER_DUPLICATE_IGNORED", platform, media_id, flush=True)
        return
    entry = {
        "platform": platform, "media_id": media_id,
        "run_id": run_id, "run_number": int(run_number or os.getenv("GITHUB_RUN_NUMBER", "0")),
        "artifact_name": artifact_name or f"got-constitution-final-{os.getenv('GITHUB_RUN_NUMBER','')}",
        "article_number": str(script.get("article_number") or script.get("article") or ""),
        "episode_number": script.get("episode_number"),
        "part_number": script.get("part_number"),
        "episode_id": str(script.get("episode_id") or ""),
        "title": str(script.get("title", "")),
        "topic": str(script.get("topic", "")),
        "learning_objective": str(script.get("learning_objective", "")),
        "article_complete": script.get("article_complete") is True,
        "published_at": datetime.now(timezone.utc).isoformat(),
    }
    ledger.setdefault("publications", []).append(entry)
    ledger["publications"] = ledger["publications"][-500:]
    body = {"message": f"Record confirmed {platform} Constitution episode publication",
            "content": base64.b64encode(json.dumps(ledger, ensure_ascii=False, indent=2).encode()).decode(),
            "branch": branch}
    if sha:
        body["sha"] = sha
    put = _request("PUT", url, json=body)
    print("CONSTITUTION_PUBLICATION_RECORDED:", platform, media_id, "article=",entry["article_number"],
          "episode=",entry["episode_number"], "artifact=",entry["artifact_name"], flush=True)

def latest_published(ledger):
    entries = [x for x in ledger.get("publications", [])
               if x.get("platform") in {"facebook", "instagram"} and x.get("media_id")]
    if not entries:
        return None
    # Same rendered artifact posted on both platforms counts as one Part.
    entries.sort(key=lambda x: (x.get("published_at", ""), int(x.get("run_number") or 0)))
    return entries[-1]

def load_registry(path=None):
    """Load an official-source-derived registry; never infer the next Article arithmetically."""
    path = Path(path or os.getenv("CONSTITUTION_REGISTRY_PATH", "data/constitution_provision_registry.json"))
    if not path.is_file():
        raise RuntimeError("Constitution provision registry is missing; refusing to guess the sequence.")
    registry = json.loads(path.read_text(encoding="utf-8"))
    if registry.get("registry_status") != "verified":
        raise RuntimeError("Constitution provision registry is not verified; production remains blocked.")
    sequence = registry.get("sequence")
    if not isinstance(sequence, list) or len(sequence) < 400:
        raise RuntimeError("Constitution provision registry is incomplete; expected the full official index.")
    ids = [str(x.get("id", "")).strip() for x in sequence if isinstance(x, dict)]
    if len(ids) != len(sequence) or not all(ids) or len(ids) != len(set(ids)):
        raise RuntimeError("Constitution provision registry has missing or duplicate provision IDs.")
    if ids[0] != "1" or ids[-1] != "395":
        raise RuntimeError("Constitution registry has unexpected first/last Article.")
    positions = {value: index for index, value in enumerate(ids)}
    ordered_groups = [("21", "21A", "22"), ("243", "243A", "243B"),
                      ("330", "330A", "331"), ("332", "332A", "333"),
                      ("334", "334A", "335")]
    for before, inserted, after in ordered_groups:
        if not (positions.get(before, -1) < positions.get(inserted, -1) < positions.get(after, -1)):
            raise RuntimeError("Constitution registry has incorrect inserted-provision order around " + inserted)
    by_id = {str(x["id"]): x for x in sequence}
    if "2A" not in by_id or by_id["2A"].get("status") != "omitted":
        raise RuntimeError("Constitution registry did not retain Article 2A as an omitted historical record.")
    if not any(x.get("status") == "omitted" for x in sequence):
        raise RuntimeError("Constitution registry omitted historical provisions.")
    return registry


def choose_next_action(latest, progress, registry, skipped_articles=None):
    """Resume the furthest QA-approved provision/part without confusing QA with publication."""
    sequence = registry.get("sequence") or []
    skipped = set(map(str, skipped_articles or []))
    active_ids = [
        str(x["id"]) for x in sequence
        if str(x.get("status", "")).lower() in {"present", "active"}
    ]
    current = str(progress.get("current_article", "1"))
    episodes = progress.get("episodes", []) if isinstance(progress.get("episodes"), list) else []
    approved_articles = {
        str(item.get("article")) for item in episodes
        if isinstance(item, dict) and item.get("status") in {"qa_approved", "published"}
    }

    # A user-directed quality-test skip is never represented as a publication.
    if latest is None and current in skipped:
        if current not in set(map(str, progress.get("completed_articles", []))):
            raise RuntimeError("A provision can only be skipped after its QA-complete checkpoint exists.")
        try:
            next_index = active_ids.index(current) + 1
        except ValueError:
            raise RuntimeError("Skipped provision is omitted or not active in the current registry.")
        if next_index >= len(active_ids):
            return {"action": "series_complete", "article": current,
                    "reason": "Explicit quality-test skip at final provision."}
        return {"action": "next_article", "article": active_ids[next_index],
                "reason": "Explicit quality-test skip; no social publication is claimed."}

    rendered = progress.get("rendered_episodes", []) if isinstance(progress.get("rendered_episodes"), list) else []
    last_rendered = next((item for item in reversed(rendered)
                          if isinstance(item, dict) and str(item.get("article")) == current), None)
    latest_episode_id = str(latest.get("episode_id") or "") if isinstance(latest, dict) else ""
    if last_rendered and str(last_rendered.get("episode_id") or "") != latest_episode_id:
        if current not in set(map(str, progress.get("completed_articles", []))):
            return {"action": "continue_article", "article": current, "based_on": last_rendered,
                    "reason": "A newer local render exists than the latest publication; continue this Article with its next Part."}
        try:
            next_index = active_ids.index(current) + 1
        except ValueError:
            raise RuntimeError("Rendered provision is omitted or not active in the current registry.")
        if next_index >= len(active_ids):
            return {"action": "series_complete", "article": current, "based_on": last_rendered}
        return {"action": "next_article", "article": active_ids[next_index], "based_on": last_rendered,
                "reason": "A newer local render completed the current Article; advance to the next Article."}

    rendered = progress.get("rendered_episodes", []) if isinstance(progress.get("rendered_episodes"), list) else []
    last_rendered = next((item for item in reversed(rendered)
                          if isinstance(item, dict) and str(item.get("article")) == current), None)
    latest_episode_id = str(latest.get("episode_id") or "") if isinstance(latest, dict) else ""
    if last_rendered and str(last_rendered.get("episode_id") or "") != latest_episode_id:
        if current not in set(map(str, progress.get("completed_articles", []))):
            return {"action": "continue_article", "article": current, "based_on": last_rendered,
                    "reason": "A newer local render exists than the latest publication; continue this Article with its next Part."}
        try:
            next_index = active_ids.index(current) + 1
        except ValueError:
            raise RuntimeError("Rendered provision is omitted or not active in the current registry.")
        if next_index >= len(active_ids):
            return {"action": "series_complete", "article": current, "based_on": last_rendered}
        return {"action": "next_article", "article": active_ids[next_index], "based_on": last_rendered,
                "reason": "A newer local render completed the current Article; advance to the next Article."}

    if latest is None:
        rendered = progress.get("rendered_episodes", []) if isinstance(progress.get("rendered_episodes"), list) else []
        last_rendered = next((item for item in reversed(rendered)
                              if isinstance(item, dict) and str(item.get("article")) == current), None)
        if last_rendered:
            if current not in set(map(str, progress.get("completed_articles", []))):
                return {"action": "continue_article", "article": current, "based_on": last_rendered,
                        "reason": "The previous Part rendered successfully; continue this Article with its next Part."}
            try:
                next_index = active_ids.index(current) + 1
            except ValueError:
                raise RuntimeError("Rendered provision is omitted or not active in the current registry.")
            if next_index >= len(active_ids):
                return {"action": "series_complete", "article": current, "based_on": last_rendered}
            return {"action": "next_article", "article": active_ids[next_index], "based_on": last_rendered,
                    "reason": "The current Article is complete and its final Part rendered; advance to the next Article."}
        return {"action": "resume_progress", "article": current,
                "reason": "No completed render is recorded; resume the saved Part and finish its render first."}

    published_article = str(latest.get("article_number") or current)
    if published_article not in {str(x["id"]) for x in sequence}:
        raise RuntimeError("Latest published Article is absent from the verified registry; refusing to advance.")

    # A later QA-approved Article in progress is the real resume target. This handles
    # the prior failure where Article 3 was QA-complete while the ledger ended at Article 2.
    try:
        published_index = active_ids.index(published_article)
        current_index = active_ids.index(current)
    except ValueError:
        raise RuntimeError("Published/current provision is omitted or not active in the current registry.")
    if current_index > published_index and current in approved_articles:
        return {"action": "resume_progress", "article": current,
                "reason": "A later Article already has a QA-approved saved episode; resume it instead of rebuilding it."}

    # A published part with article_complete=false means more Parts are required for this same Article.
    if latest.get("article_complete") is not True:
        return {"action": "continue_article", "article": published_article, "based_on": latest,
                "reason": "The published Part explicitly leaves learning objectives or required coverage unfinished."}
    # Publication metadata cannot override the QA/cumulative-coverage state. If progress
    # does not mark this Article complete, continue it instead of advancing to the next one.
    completed = set(map(str, progress.get("completed_articles", [])))
    if published_article not in completed:
        return {"action": "continue_article", "article": published_article, "based_on": latest,
                "reason": "The ledger says a Part was published, but cumulative QA progress does not confirm Article completion."}

    if published_article in skipped:
        pass
    try:
        next_index = active_ids.index(published_article) + 1
    except ValueError:
        raise RuntimeError("Latest published provision is omitted or not active in the current registry.")
    if next_index >= len(active_ids):
        return {"action": "series_complete", "article": published_article, "based_on": latest}
    next_article = active_ids[next_index]
    if current == next_article and current in approved_articles:
        return {"action": "resume_progress", "article": current,
                "reason": "Next Article already has a QA-approved saved episode; resume publication."}
    return {"action": "next_article", "article": next_article, "based_on": latest}
