#!/usr/bin/env python3
"""Article 2 experimental Gemini browser worker. Uses the signed-in website UI only."""
from __future__ import annotations
import json, os, re, sys, time
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"space_reels_output"/"article2_gemini"
OUT.mkdir(parents=True,exist_ok=True)
COOKIE_FILE=OUT/"cookies.txt"
BASE="https://gemini.google.com/app"

def parse_netscape(raw):
    cookies=[]
    for line in raw.splitlines():
        line=line.strip()
        if not line or line.startswith("#") and not line.startswith("#HttpOnly_"): continue
        http_only=line.startswith("#HttpOnly_")
        if http_only: line=line[len("#HttpOnly_"):]
        parts=line.split("\t")
        if len(parts)!=7: continue
        domain,include_subdomains,path,secure,expires,name,value=parts
        if not name or not value: continue
        host=domain.lstrip(".")
        if not (host=="google.com" or host.endswith(".google.com")): continue
        c={"name":name,"value":value,"domain":domain,"path":path or "/",
           "secure":secure.upper()=="TRUE","httpOnly":http_only,"sameSite":"Lax"}
        try:
            if int(expires)>0: c["expires"]=int(expires)
        except ValueError: pass
        cookies.append(c)
    if not cookies: raise RuntimeError("GEMINI_COOKIES contains no usable Google-domain Netscape cookies.")
    return cookies

def save_json(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")

def main():
    raw=os.getenv("GEMINI_COOKIES","").strip()
    if not raw: raise RuntimeError("GEMINI_COOKIES secret is empty or unavailable in YT_TOKEN_ID.")
    cookies=parse_netscape(raw)
    # Never persist cookie values or include them in logs/artifacts.
    del raw
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        context=browser.new_context(accept_downloads=True,viewport={"width":1440,"height":1000})
        context.add_cookies(cookies)
        page=context.new_page()
        print("GEMINI_BROWSER_OPEN",flush=True)
        page.goto(BASE,wait_until="domcontentloaded",timeout=90000)
        page.wait_for_timeout(7000)
        if "accounts.google.com" in page.url or page.get_by_text(re.compile("sign in|साइन इन",re.I)).count():
            raise RuntimeError("Gemini session is not authenticated. Refresh GEMINI_COOKIES; no login challenge will be bypassed.")
        print("GEMINI_SESSION_READY",flush=True)
        # Ask Gemini to prepare a narration and a six-part visual plan for Article 2.
        research_prompt=("भारतीय संविधान के अनुच्छेद 2 पर हिंदी में तथ्य-जाँचा हुआ, विस्तृत वीडियो नैरेशन लिखो। "
          "अनुच्छेद 2 संसद को संघ में नए राज्यों को प्रवेश देने या स्थापित करने की शक्ति देता है। "
          "अनुच्छेद 3 से इसका अंतर स्पष्ट करो; ऐतिहासिक संदर्भ, संवैधानिक प्रक्रिया, सीमाएँ और वर्तमान उदाहरणों को "
          "सावधानी से समझाओ। तथ्य और कानूनी निष्कर्ष अलग रखो, कोई काल्पनिक केस/तारीख न बनाओ। "
          "अंत में 6 क्रमिक 8-10 सेकंड के दृश्य-प्रॉम्प्ट दो। केवल हिंदी नैरेशन और दृश्य योजना लौटाओ।")
        box=page.locator('div[contenteditable="true"]').first
        box.wait_for(state="visible",timeout=60000)
        box.fill(research_prompt)
        box.press("Enter")
        page.wait_for_timeout(120000)
        # Capture the latest substantial model response, not the user's prompt.
        response=""
        candidates=page.locator("main").inner_text(timeout=30000)
        response=candidates[-30000:]
        if len(response)<1200: raise RuntimeError("Gemini did not return a usable Article 2 narration/scene plan.")
        (OUT/"article2_narration_and_scene_plan.txt").write_text(response,encoding="utf-8")
        print("ARTICLE2_NARRATION_RECEIVED chars="+str(len(response)),flush=True)
        # Generate each clip through a separate sequential UI request.
        prompts=[
          "Create an 8-10 second vertical 9:16 educational documentary video, no text or subtitles. Visual: a clean animated map of the Indian subcontinent transitioning into the Union of India, neutral constitutional explainer style. Topic: Article 2, admission or establishment of new states. No logos.",
          "Create an 8-10 second vertical 9:16 educational documentary video, no text or subtitles. Visual: a historic constitutional assembly and parliamentary chamber, dignified archival-inspired educational animation. Topic: Parliament's constitutional authority under Article 2. No logos.",
          "Create an 8-10 second vertical 9:16 educational documentary video, no text or subtitles. Visual: a new region joining the Indian Union represented by a clear map transition and administrative integration, non-partisan. Topic: admission of a new state. No logos.",
          "Create an 8-10 second vertical 9:16 educational documentary video, no text or subtitles. Visual: side-by-side map concept showing admission of a new state versus alteration of an existing state's boundaries, clear educational visual. Topic: distinction between Articles 2 and 3. No logos.",
          "Create an 8-10 second vertical 9:16 educational documentary video, no text or subtitles. Visual: constitutional document, Parliament, state assembly buildings and citizens in a calm explanatory montage. Topic: constitutional process and safeguards. No logos.",
          "Create an 8-10 second vertical 9:16 educational documentary video, no text or subtitles. Visual: unified map of India with diverse regions connected, respectful civic documentary ending. Topic: Article 2 and the Union of India. No logos."
        ]
        clips=[]
        for idx,prompt in enumerate(prompts,1):
            print(f"CLIP_REQUEST_START {idx}/6",flush=True)
            box=page.locator('div[contenteditable="true"]').first
            box.wait_for(state="visible",timeout=60000)
            box.fill(prompt)
            box.press("Enter")
            # Gemini UI may expose the generated asset as a video element or download.
            deadline=time.time()+240
            found=None
            while time.time()<deadline:
                page.wait_for_timeout(5000)
                videos=page.locator("video")
                for j in range(videos.count()):
                    src=videos.nth(j).get_attribute("src")
                    if src and src.startswith("http"):
                        found=src
                if found: break
                # Keep the browser UI responsive and wait for the model's generation.
            if not found:
                raise RuntimeError(f"Gemini did not expose a downloadable video for clip {idx}; preserving prior outputs for resume.")
            # Download only the media URL exposed by Gemini's visible video element in this authenticated browser context.
            response=page.request.get(found,timeout=120000)
            if not response.ok: raise RuntimeError(f"Gemini clip {idx} download failed: HTTP {response.status}")
            data=response.body()
            if len(data)<50000: raise RuntimeError(f"Gemini clip {idx} payload is unexpectedly small.")
            path=OUT/f"clip_{idx:02d}.mp4"
            path.write_bytes(data)
            clips.append(path)
            print(f"CLIP_SAVED {idx}/6 bytes={len(data)}",flush=True)
        browser.close()
    # Concatenate the six generated clips; retain original clip audio.
    import subprocess
    listing=OUT/"concat.txt"
    listing.write_text("".join(f"file '{p.resolve()}'\n" for p in clips),encoding="utf-8")
    final=ROOT/"space_reels_output"/"article2_final.mp4"
    subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(listing),"-c","copy",str(final)],check=True)
    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=nw=1:nk=1",str(final)],capture_output=True,text=True,check=True)
    duration=float(probe.stdout.strip())
    if duration<30: raise RuntimeError(f"Final video is too short ({duration:.1f}s); refusing publication.")
    print("ARTICLE2_RENDER_OK",final,"duration_seconds",round(duration,1),flush=True)

if __name__=="__main__":
    try: main()
    except Exception as e:
        print("ARTICLE2_WORKER_FAILED",type(e).__name__,str(e)[:1600],file=sys.stderr,flush=True)
        raise
