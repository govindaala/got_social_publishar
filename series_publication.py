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
API = "https://api.github.com"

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
    url = f"{API}/repos/{repo}/contents/{LEDGER_PATH}"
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
    url = f"{API}/repos/{repo}/contents/{LEDGER_PATH}"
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
    # Same rendered artifact posted on both platforms counts as one episode.
    entries.sort(key=lambda x: (x.get("published_at", ""), int(x.get("run_number") or 0)))
    return entries[-1]

def choose_next_action(latest, progress):
    """Publication is the resume anchor; completion is accepted only from QA progress."""
    if latest is None:
        return {"action": "resume_progress", "reason": "No confirmed social publication exists."}
    article = str(latest.get("article_number") or progress.get("current_article") or "1")
    if latest.get("article_complete") is True and article in set(map(str, progress.get("completed_articles", []))):
        return {"action": "next_article", "article": str(int(article) + 1), "based_on": latest}
    return {"action": "continue_article", "article": article, "based_on": latest}
