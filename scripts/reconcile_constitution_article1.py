#!/usr/bin/env python3
"""Safely reconcile the already-published Article 1 Facebook video into the series ledger."""
import base64
import json
import os
import requests

API = "https://api.github.com"
GRAPH = "https://graph.facebook.com/v27.0"

def required(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(name + " is required")
    return value

def main():
    media_id = required("ARTICLE1_FACEBOOK_MEDIA_ID")
    page_id = required("FB_PAGE_ID")
    token = required("FB_TOKEN")
    gh_token = required("GH_HISTORY_TOKEN")
    repo = required("GITHUB_REPOSITORY")
    branch = os.getenv("GITHUB_HISTORY_BRANCH", "constitution-series-progress")

    headers = {"Authorization": "Bearer " + token}
    accounts = requests.get(GRAPH + "/me/accounts",
        params={"fields": "id,name,access_token", "limit": 100, "access_token": token},
        timeout=(20, 60))
    accounts.raise_for_status()
    pages = [x for x in accounts.json().get("data", []) if str(x.get("id")) == page_id]
    if len(pages) != 1 or not pages[0].get("access_token"):
        raise RuntimeError("Configured Facebook Page access could not be verified")
    page_token = pages[0]["access_token"]

    post = requests.get(GRAPH + "/" + media_id,
        params={"fields": "id,from,permalink_url,created_time", "access_token": page_token},
        timeout=(20, 60))
    if not post.ok:
        raise RuntimeError("Meta could not verify supplied Article 1 media ID: " + post.text[:1000])
    post_data = post.json()
    if str(post_data.get("id")) != media_id:
        raise RuntimeError("Meta returned a different media ID; refusing reconciliation")
    if str((post_data.get("from") or {}).get("id", "")) != page_id:
        raise RuntimeError("The supplied Facebook video does not belong to the configured Page")
    if not post_data.get("permalink_url"):
        raise RuntimeError("Meta did not return a permalink for this Facebook video")

    url = f"{API}/repos/{repo}/contents/data/constitution_progress.json"
    progress_response = requests.get(url,
        headers={"Authorization": "Bearer " + gh_token, "Accept": "application/vnd.github+json"},
        params={"ref": branch}, timeout=30)
    progress_response.raise_for_status()
    progress = json.loads(base64.b64decode(progress_response.json()["content"]).decode("utf-8"))
    if "1" not in set(map(str, progress.get("completed_articles", []))):
        raise RuntimeError("Progress branch does not confirm Article 1 QA completion")
    episodes = [x for x in progress.get("episodes", []) if str(x.get("article")) == "1"]
    if not episodes:
        raise RuntimeError("No saved Article 1 episode metadata exists on the progress branch")
    episode = episodes[-1]
    script = {
        "article_number": "1",
        "episode_number": episode.get("episode_number"),
        "title": episode.get("title", "Constitution Article 1"),
        "topic": episode.get("topic", ""),
        "learning_objective": episode.get("learning_objective", ""),
        "article_complete": True,
    }
    os.environ["GITHUB_REPOSITORY"] = repo
    from series_publication import record_publication
    record_publication("facebook", media_id, script, artifact_name="reconciled-existing-article-1")
    print("ARTICLE1_PUBLICATION_RECONCILED",
          json.dumps({"media_id": media_id, "permalink": post_data["permalink_url"],
                      "created_time": post_data.get("created_time")}, ensure_ascii=False), flush=True)

if __name__ == "__main__":
    main()
