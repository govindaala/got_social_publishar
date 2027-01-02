#!/usr/bin/env python3
"""Publish one already-rendered MP4 to the configured Facebook Page and Instagram account."""
import json, os, pathlib, sys, time, uuid
import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
TARGETS = json.loads((ROOT / "config/targets.json").read_text(encoding="utf-8"))
GRAPH = "https://graph.facebook.com/" + TARGETS["graph_api_version"]
PAGE_ID = str(TARGETS["facebook_page"]["id"])
IG_ID = str(TARGETS["instagram"]["id"])
IG_USERNAME = TARGETS["instagram"]["username"].lower()
BUCKET = TARGETS["supabase_bucket"]
OUT = ROOT / "diagnostics"
OUT.mkdir(exist_ok=True)
session = requests.Session()
session.headers.update({"User-Agent": "GOT-Social-Publisher/1.0"})

def checked(resp, label):
    try: data = resp.json()
    except Exception: data = {"raw": resp.text[:1200]}
    if not resp.ok:
        raise RuntimeError(f"{label}: HTTP {resp.status_code}: {json.dumps(data, ensure_ascii=False)[:1600]}")
    return data

def graph_get(path, token, **params):
    params["access_token"] = token
    return checked(session.get(GRAPH + path, params=params, timeout=(20, 90)), "Meta GET " + path)

def graph_post(path, **data):
    return checked(session.post(GRAPH + path, data=data, timeout=(30, 1800)), "Meta POST " + path)

def main():
    token = os.getenv("FB_TOKEN", "").strip()
    publish_instagram = os.getenv("PUBLISH_INSTAGRAM", "true").strip().lower() in {"1", "true", "yes"}
    supabase = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_API_KEY", "").strip()
    video = pathlib.Path(os.getenv("VIDEO_PATH", "input/reel.mp4"))
    caption = (os.getenv("CAPTION", "").strip() + "\n\n" + os.getenv("HASHTAGS", "").strip()).strip()
    if not token: raise RuntimeError("FB_TOKEN secret is missing.")
    if publish_instagram and (not supabase or not key): raise RuntimeError("SUPABASE_URL or SUPABASE_API_KEY secret is missing.")
    if not video.is_file() or video.stat().st_size < 100_000: raise RuntimeError("Input MP4 is missing or smaller than 100 KB.")
    if not caption or len(caption) > 2200: raise RuntimeError("Caption is empty or exceeds Instagram's 2200-character limit.")
    # Resolve and validate the exact Page and its linked Instagram account before uploading.
    accounts = graph_get("/me/accounts", token, fields="id,name,access_token,tasks", limit=100)
    pages = [p for p in accounts.get("data", []) if str(p.get("id")) == PAGE_ID]
    if len(pages) != 1: raise RuntimeError(f"Expected one configured Facebook Page {PAGE_ID}; found {len(pages)}.")
    page = pages[0]
    page_token = str(page.get("access_token", "")).strip()
    if not page_token: raise RuntimeError("Meta did not return a Page Access Token.")
    tasks = page.get("tasks") or []
    if tasks and not any(str(t).upper() in {"CREATE_CONTENT", "MANAGE"} for t in tasks):
        raise RuntimeError("Configured Page lacks CREATE_CONTENT/MANAGE task: " + str(tasks))
    if publish_instagram:
        linked = None
        for edge in ("instagram_business_account", "connected_instagram_account"):
            info = graph_get("/" + PAGE_ID, page_token, fields=f"{edge}{{id,username}}").get(edge) or {}
            if str(info.get("id", "")) == IG_ID and str(info.get("username", "")).lower() == IG_USERNAME:
                linked = info
                break
        if linked is None: raise RuntimeError(f"Page is not linked to expected Instagram account @{IG_USERNAME}.")
        print("TARGETS_CONFIRMED", page.get("name"), PAGE_ID, "@" + IG_USERNAME, IG_ID, flush=True)
    else:
        print("TARGETS_CONFIRMED_FACEBOOK_ONLY", page.get("name"), PAGE_ID, flush=True)

    # Facebook Reels binary upload.
    started = graph_post("/" + PAGE_ID + "/video_reels", upload_phase="start", access_token=page_token)
    video_id = str(started.get("video_id", "")).strip()
    upload_url = started.get("upload_url") or (f"https://rupload.facebook.com/video-upload/{TARGETS['graph_api_version']}/{video_id}" if video_id else "")
    if not video_id or not upload_url: raise RuntimeError("Meta did not return a Facebook Reel upload session.")
    with video.open("rb") as stream:
        uploaded = session.post(upload_url, data=stream, headers={
            "Authorization": "OAuth " + page_token, "offset": "0",
            "file_size": str(video.stat().st_size), "Content-Type": "application/octet-stream"
        }, timeout=(30, 1800))
    checked(uploaded, "Facebook binary upload")
    finished = graph_post("/" + PAGE_ID + "/video_reels", upload_phase="finish",
                          video_id=video_id, video_state="PUBLISHED",
                          description=caption, access_token=page_token)
    report = {"facebook": {"published": True, "video_id": video_id}, "instagram": {"published": False}}
    (OUT / "publication-result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("FACEBOOK_REEL_PUBLISHED", video_id, json.dumps(finished)[:800], flush=True)
    if os.getenv("PUBLISH_INSTAGRAM", "true").strip().lower() not in {"1", "true", "yes"}:
        report["instagram"] = {"published": False, "skipped": "disabled for Article 2 test"}
        (OUT / "publication-result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("INSTAGRAM_PUBLICATION_SKIPPED_BY_WORKFLOW", flush=True)
        return

    # Instagram requires a fetchable video URL. Keep the Supabase object private and short-lived.
    storage_headers = {"apikey": key, "Authorization": "Bearer " + key}
    created = session.post(supabase + "/storage/v1/bucket", headers={**storage_headers, "Content-Type":"application/json"},
                           json={"id": BUCKET, "name": BUCKET, "public": False,
                                 "file_size_limit": 524288000, "allowed_mime_types":["video/mp4"]}, timeout=(20,60))
    if created.status_code not in (200, 201, 409):
        verify = session.get(supabase + "/storage/v1/bucket/" + BUCKET, headers=storage_headers, timeout=(20,60))
        if not verify.ok: raise RuntimeError("Could not create or verify private Supabase bucket: " + created.text[:800])
    elif created.status_code == 409:
        verify = session.get(supabase + "/storage/v1/bucket/" + BUCKET, headers=storage_headers, timeout=(20,60))
        if not verify.ok: raise RuntimeError("Existing Supabase bucket could not be verified.")
    object_path = "instagram/" + time.strftime("%Y/%m/%d") + "/" + uuid.uuid4().hex + ".mp4"
    encoded = "/".join(requests.utils.quote(p, safe="") for p in object_path.split("/"))
    object_url = f"{supabase}/storage/v1/object/{BUCKET}/{encoded}"
    try:
        with video.open("rb") as stream:
            checked(session.post(object_url, headers={**storage_headers, "Content-Type":"video/mp4", "x-upsert":"false"},
                                 data=stream, timeout=(30,1800)), "Supabase upload")
        signed = checked(session.post(f"{supabase}/storage/v1/object/sign/{BUCKET}/{encoded}",
                         headers={**storage_headers, "Content-Type":"application/json"},
                         json={"expiresIn":3600}, timeout=(20,60)), "Supabase signed URL")
        raw = signed.get("signedURL") or signed.get("signedUrl")
        if not raw: raise RuntimeError("Supabase did not return a signed URL.")
        if raw.startswith("https://"):
            signed_url = raw
        elif raw.startswith("/storage/v1/"):
            signed_url = supabase + raw
        elif raw.startswith("/"):
            signed_url = supabase + "/storage/v1" + raw
        else:
            signed_url = supabase + "/storage/v1/" + raw
        print("SUPABASE_SIGNED_URL_PATH_NORMALIZED", "path_prefix=", signed_url.split(supabase,1)[-1].split("?",1)[0][:100], flush=True)
        probe = session.get(signed_url, stream=True, timeout=(20,90))
        if not probe.ok: raise RuntimeError(f"Signed video URL fetch test failed: HTTP {probe.status_code}")
        if not next(probe.iter_content(1024), b""): raise RuntimeError("Signed URL returned an empty file.")
        probe.close()
        container = checked(session.post(GRAPH + "/" + IG_ID + "/media", data={
            "media_type":"REELS", "video_url":signed_url, "caption":caption,
            "share_to_feed":"true", "access_token":page_token
        }, timeout=(30,180)), "Instagram container creation")
        creation_id = str(container.get("id", "")).strip()
        if not creation_id: raise RuntimeError("Instagram returned no container ID.")
        status = "UNKNOWN"
        for attempt in range(1, 61):
            state = graph_get("/" + creation_id, page_token, fields="status_code,status")
            status = str(state.get("status_code", "UNKNOWN")).upper()
            print(f"INSTAGRAM_PROCESSING {attempt}/60 {status} {state.get('status','')}", flush=True)
            if status == "FINISHED": break
            if status in {"ERROR", "EXPIRED"}: raise RuntimeError("Instagram container " + status + ": " + str(state.get("status",""))[:800])
            if attempt < 60: time.sleep(10)
        if status != "FINISHED": raise RuntimeError("Instagram container did not finish within 10 minutes.")
        published = graph_post("/" + IG_ID + "/media_publish", creation_id=creation_id, access_token=page_token)
        media_id = str(published.get("id", "")).strip()
        if not media_id: raise RuntimeError("Instagram publish returned no media ID.")
        report["instagram"] = {"published": True, "media_id": media_id, "username": IG_USERNAME}
        (OUT / "publication-result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        (ROOT / "data/published_reels.json").write_text(json.dumps({"published":[{
            "facebook_video_id":video_id, "instagram_media_id":media_id,
            "instagram_username":IG_USERNAME, "published_at_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        }]}, indent=2), encoding="utf-8")
    finally:
        deleted = session.delete(object_url, headers=storage_headers, timeout=(20,90))
        report["supabase_cleanup"] = {"success": deleted.status_code in (200,204,404), "http_status": deleted.status_code}
        (OUT / "publication-result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        if deleted.status_code not in (200,204,404):
            raise RuntimeError(f"Instagram step ended but Supabase cleanup failed: HTTP {deleted.status_code} {deleted.text[:800]}")
        print("SUPABASE_TEMP_VIDEO_CLEANUP_OK", flush=True)

if __name__ == "__main__":
    try: main()
    except Exception as exc:
        print("PUBLISH_FAILED", type(exc).__name__, str(exc)[:2500], file=sys.stderr)
        raise
