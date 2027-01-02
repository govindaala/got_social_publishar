#!/usr/bin/env python3
"""Sequential Gemini-cookie Article 2 production worker; GitHub performs the final render."""
from __future__ import annotations
import asyncio, base64, hashlib, json, os, re, subprocess, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "space_reels_output" / "article2_gemini"
OUT.mkdir(parents=True, exist_ok=True)
LOG = OUT / "gemini_conversation.jsonl"
BASE = "https://gemini.google.com/app"
VOICE = "hi-IN-MadhurNeural"

def log_event(event, **data):
    record = {"time_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": event, **data}
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(event, json.dumps(data, ensure_ascii=False), flush=True)

def save_text(name, value):
    (OUT / name).write_text(str(value), encoding="utf-8")

def parse_netscape(raw):
    cookies = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or (line.startswith("#") and not line.startswith("#HttpOnly_")):
            continue
        http_only = line.startswith("#HttpOnly_")
        if http_only:
            line = line[len("#HttpOnly_"):]
        parts = line.split("\t")
        if len(parts) != 7:
            continue
        domain, include, path, secure, expires, name, value = parts
        host = domain.lstrip(".")
        if not name or not value or not (host == "google.com" or host.endswith(".google.com")):
            continue
        item = {"name": name, "value": value, "domain": domain, "path": path or "/",
                "secure": secure.upper() == "TRUE", "httpOnly": http_only, "sameSite": "Lax"}
        try:
            if int(expires) > 0:
                item["expires"] = int(expires)
        except ValueError:
            pass
        cookies.append(item)
    if not cookies:
        raise RuntimeError("GEMINI_COOKIES has no usable Google-domain Netscape cookies.")
    return cookies

def page_text(page):
    try:
        return page.locator("main").inner_text(timeout=15000)
    except Exception:
        return page.locator("body").inner_text(timeout=15000)

def input_box(page):
    selectors = ['div[contenteditable="true"]', 'rich-textarea [contenteditable="true"]',
                 'textarea', 'div[role="textbox"]']
    for selector in selectors:
        loc = page.locator(selector).last
        try:
            if loc.is_visible(timeout=1500):
                return loc
        except Exception:
            pass
    raise RuntimeError("Gemini composer was not visible; UI layout may have changed.")

def send_text_prompt(page, label, prompt, timeout=360):
    before = page_text(page)
    log_event("GEMINI_PROMPT_SENT", stage=label, prompt=prompt)
    box = input_box(page)
    box.fill(prompt)
    box.press("Enter")
    started = time.time()
    last = ""
    stable = 0
    while time.time() - started < timeout:
        page.wait_for_timeout(10000)
        current = page_text(page)
        delta = current[len(before):] if current.startswith(before) else current[-50000:]
        if len(delta.strip()) > 160 and delta.strip() != last.strip():
            last = delta
            stable = 0
        elif len(last.strip()) > 160:
            stable += 1
            if stable >= 2:
                response = last.strip()
                save_text(label.lower() + "_response.txt", response)
                log_event("GEMINI_RESPONSE_RECEIVED", stage=label, elapsed_seconds=round(time.time()-started,1),
                          response_characters=len(response), response=response)
                return response
        log_event("GEMINI_WAIT", stage=label, elapsed_seconds=round(time.time()-started,1),
                  response_characters=len(last))
    raise RuntimeError("Gemini text response timed out at stage " + label)

def media_sources(page, tag):
    try:
        return page.locator("main " + tag).evaluate_all(
            "(els) => els.map(e => ({src:e.currentSrc || e.src || '', w:e.naturalWidth || e.videoWidth || 0, h:e.naturalHeight || e.videoHeight || 0}))"
        )
    except Exception:
        return []

def download_media(page, src, target):
    if src.startswith("data:"):
        head, payload = src.split(",", 1)
        data = base64.b64decode(payload) if ";base64" in head else payload.encode()
    elif src.startswith("http"):
        response = page.request.get(src, timeout=120000)
        if not response.ok:
            raise RuntimeError("Gemini media download HTTP " + str(response.status))
        data = response.body()
    else:
        raise RuntimeError("Gemini exposed no directly downloadable media URL.")
    if len(data) < 12000:
        raise RuntimeError("Gemini media payload is unexpectedly small.")
    target.write_bytes(data)
    return len(data), hashlib.sha256(data).hexdigest()

def send_visual_prompt(page, prompt, mode, index, seen_hashes):
    old_videos = {x["src"] for x in media_sources(page, "video") if x.get("src")}
    old_images = {x["src"] for x in media_sources(page, "img") if x.get("src")}
    log_event("GEMINI_PROMPT_SENT", stage=f"{mode}_{index:03d}", prompt=prompt)
    box = input_box(page)
    box.fill(prompt)
    box.press("Enter")
    started = time.time()
    deadline = started + (180 if mode == "video" else 90)
    while time.time() < deadline:
        page.wait_for_timeout(10000)
        items = media_sources(page, "video" if mode == "video" else "img")
        for item in reversed(items):
            src = item.get("src", "")
            if not src or src in (old_videos if mode == "video" else old_images):
                continue
            if mode == "image" and (item.get("w", 0) < 400 or item.get("h", 0) < 400):
                continue
            ext = ".mp4" if mode == "video" else ".png"
            target = OUT / f"{mode}_{index:03d}{ext}"
            try:
                size, digest = download_media(page, src, target)
                if digest in seen_hashes:
                    target.unlink(missing_ok=True)
                    log_event("GEMINI_DUPLICATE_MEDIA_REJECTED", stage=f"{mode}_{index:03d}", sha256=digest)
                    continue
                seen_hashes.add(digest)
                log_event("GEMINI_MEDIA_SAVED", stage=f"{mode}_{index:03d}", file=str(target),
                          bytes=size, sha256=digest, elapsed_seconds=round(time.time()-started,1))
                return target
            except Exception as exc:
                log_event("GEMINI_MEDIA_DOWNLOAD_RETRY", stage=f"{mode}_{index:03d}",
                          error=type(exc).__name__, detail=str(exc)[:500])
        log_event("GEMINI_WAIT", stage=f"{mode}_{index:03d}", elapsed_seconds=round(time.time()-started,1),
                  media_mode=mode, new_media_found=False)
    raise TimeoutError("No new unique " + mode + " asset appeared within 300 seconds.")

def make_voice(text, target):
    import edge_tts
    from pydub import AudioSegment
    async def build():
        chunks = []
        sentences = re.split(r"(?<=[।!?])\s+", text)
        current = ""
        for sentence in sentences:
            if current and len(current) + len(sentence) > 1100:
                chunks.append(current); current = sentence
            else:
                current = (current + " " + sentence).strip()
        if current:
            chunks.append(current)
        if not chunks:
            raise RuntimeError("Narration produced no TTS chunks.")
        joined = AudioSegment.empty()
        for i, chunk in enumerate(chunks, 1):
            temp = OUT / f"voice_chunk_{i:03d}.mp3"
            last = None
            for attempt in range(1, 4):
                try:
                    await edge_tts.Communicate(chunk, VOICE, rate="+18%", pitch="-2Hz").save(str(temp))
                    if temp.stat().st_size < 1000:
                        raise RuntimeError("TTS chunk is empty.")
                    last = None
                    log_event("VOICE_CHUNK_SAVED", chunk=i, total=len(chunks), bytes=temp.stat().st_size)
                    break
                except Exception as exc:
                    last = exc
                    log_event("VOICE_CHUNK_RETRY", chunk=i, attempt=attempt, error=str(exc)[:300])
                    await asyncio.sleep(5)
            if last:
                raise last
            joined += AudioSegment.from_file(temp)
        joined.export(target, format="mp3", bitrate="192k")
        log_event("VOICE_RENDERED", voice=VOICE, chunks=len(chunks), bytes=target.stat().st_size)
    asyncio.run(build())

def probe_duration(path):
    value = subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration",
                                     "-of","default=nw=1:nk=1",str(path)], text=True).strip()
    return float(value)

def render_on_github(assets, narration, final):
    audio_seconds = probe_duration(narration)
    if not assets:
        raise RuntimeError("No unique Gemini visual assets are available for final render.")
    segment_dir = OUT / "render_segments"
    segment_dir.mkdir(exist_ok=True)
    each = audio_seconds / len(assets)
    segments = []
    for index, asset in enumerate(assets, 1):
        segment = segment_dir / f"segment_{index:03d}.mp4"
        common = ["ffmpeg","-y","-hide_banner","-loglevel","error"]
        if asset.suffix.lower() == ".mp4":
            cmd = common + ["-stream_loop","-1","-i",str(asset),"-t",f"{each:.3f}",
                "-vf","scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30",
                "-an","-c:v","libx264","-preset","veryfast","-crf","23","-pix_fmt","yuv420p",str(segment)]
        else:
            cmd = common + ["-loop","1","-framerate","30","-i",str(asset),"-t",f"{each:.3f}",
                "-vf","scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30",
                "-an","-c:v","libx264","-preset","veryfast","-crf","23","-pix_fmt","yuv420p",str(segment)]
        log_event("GITHUB_RENDER_SEGMENT_START", index=index, total=len(assets), asset=str(asset),
                  duration_seconds=round(each,2))
        subprocess.run(cmd, check=True)
        segments.append(segment)
        log_event("GITHUB_RENDER_SEGMENT_DONE", index=index, total=len(assets), bytes=segment.stat().st_size)
    listing = OUT / "render_concat.txt"
    listing.write_text("".join("file '" + str(x.resolve()) + "'\n" for x in segments), encoding="utf-8")
    silent = OUT / "visual_track.mp4"
    subprocess.run(["ffmpeg","-y","-hide_banner","-loglevel","error","-f","concat","-safe","0",
                    "-i",str(listing),"-c","copy",str(silent)], check=True)
    subprocess.run(["ffmpeg","-y","-hide_banner","-loglevel","error","-i",str(silent),"-i",str(narration),
                    "-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac","-b:a","192k",
                    "-shortest","-movflags","+faststart",str(final)], check=True)
    duration = probe_duration(final)
    streams = json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(final)],text=True))
    video = next(x for x in streams["streams"] if x.get("codec_type") == "video")
    if (video.get("width"), video.get("height")) != (1080,1920):
        raise RuntimeError("GitHub render did not produce 1080x1920 portrait video.")
    if duration < 120:
        raise RuntimeError("Final narration render is shorter than two minutes; refusing publication.")
    log_event("GITHUB_FINAL_RENDER_OK", file=str(final), duration_seconds=round(duration,1),
              visual_assets=len(assets), dimensions="1080x1920", bytes=final.stat().st_size)

def main():
    raw = os.getenv("GEMINI_COOKIES", "").strip()
    if not raw:
        raise RuntimeError("GEMINI_COOKIES secret is empty or unavailable.")
    cookies = parse_netscape(raw)
    del raw
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(accept_downloads=True, viewport={"width":1440,"height":1000})
        context.add_cookies(cookies)
        page = context.new_page()
        log_event("GEMINI_BROWSER_OPEN", url=BASE)
        page.goto(BASE, wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(7000)
        if "accounts.google.com" in page.url or page.get_by_text(re.compile("sign in|साइन इन",re.I)).count():
            raise RuntimeError("Gemini session is not authenticated; refresh the cookie secret.")
        log_event("GEMINI_SESSION_READY", url=page.url)

        research_parts = []
        research_tasks = [
            ("RESEARCH_TEXT", "भारतीय संविधान के अनुच्छेद 2 का मूल आधिकारिक पाठ, इसके प्रत्येक खंड का अर्थ, अनुच्छेद 3 से अंतर, और संविधान सभा/संसदीय इतिहास खोजो। प्राथमिक स्रोतों को प्राथमिकता दो। प्रत्येक तथ्य के साथ स्रोत का नाम और उपलब्ध URL लिखो। केवल शोध नोट्स दो, अभी स्क्रिप्ट मत लिखो।"),
            ("RESEARCH_CASES", "अनुच्छेद 2 के वास्तविक उपयोग/प्रासंगिक ऐतिहासिक उदाहरण, संवैधानिक संशोधन/कानून, संसद की शक्ति और उसकी सीमाएँ जाँचो। अनुच्छेद 3 से तुलना में कोई कानूनी गलती न हो। अपुष्ट दावे स्पष्ट रूप से अपुष्ट लिखो। स्रोत और URLs दो।"),
            ("RESEARCH_CONTEXT", "अनुच्छेद 2 के संदर्भ में नागरिकों के लिए महत्व, संघीय ढाँचा, नए राज्य के प्रवेश और स्थापना के बीच अंतर, तथा आज के संदर्भ की सावधान व्याख्या दो। तथ्य, कानूनी व्याख्या और राय अलग रखो।")
        ]
        for label, prompt in research_tasks:
            research_parts.append(send_text_prompt(page,label,prompt))
        research = "\n\n".join(research_parts)
        save_text("article2_research_notes.txt", research)

        outline = send_text_prompt(page,"OUTLINE",
            "ऊपर के शोध नोट्स के आधार पर अनुच्छेद 2 पर एक विस्तृत हिंदी डॉक्यूमेंट्री की क्रमबद्ध रूपरेखा बनाओ। शुरुआत मजबूत प्रश्न से हो; फिर मूल पाठ, ऐतिहासिक संदर्भ, प्रक्रिया, अनुच्छेद 3 से अंतर, उदाहरण, सीमाएँ, आम गलतफहमियाँ और निष्कर्ष। 8 से 12 अध्याय रखो। अभी पूरा नैरेशन नहीं लिखना।")
        save_text("article2_outline.txt",outline)

        script_parts = []
        for i in range(1,5):
            prompt = ("अब इसी रूपरेखा और शोध के आधार पर हिंदी में डॉक्यूमेंट्री नैरेशन का भाग " + str(i) +
                "/4 लिखो। हर भाग लगभग 350-450 शब्द का हो, पिछले भाग से स्वाभाविक रूप से जुड़े, दोहराव न हो। "
                "सरल लेकिन गंभीर हिंदी, तथ्यात्मक विस्तार, उदाहरण और दर्शक को समझाने वाली व्याख्या रखो। "
                "कोई काल्पनिक तथ्य/मामला/तारीख न जोड़ो। केवल इस भाग का बोलने योग्य नैरेशन दो; headings या bullet points नहीं।")
            script_parts.append(send_text_prompt(page,"SCRIPT_PART_"+str(i),prompt))
        narration = "\n\n".join(script_parts)
        save_text("article2_narration_draft.txt",narration)

        review1 = send_text_prompt(page,"FACT_CHECK_1",
            "इस पूरे Article 2 नैरेशन का स्वतंत्र तथ्य-जाँच करो। हर गलत/अतिरंजित/असमर्थित वाक्य उद्धृत करो, सही कानूनी स्थिति और सुधार बताओ। Article 2 बनाम Article 3, संसद की शक्ति, प्रक्रिया और उदाहरणों को विशेष रूप से जाँचो।")
        review2 = send_text_prompt(page,"FACT_CHECK_2",
            "अब अपने पिछले fact-check के आधार पर संशोधित अंतिम नैरेशन तैयार करो। अर्थ और प्रवाह बनाए रखो, गलत/असमर्थित दावे हटाओ या सावधानी से लिखो। लगभग वही विस्तार रखो। केवल पूरा संशोधित नैरेशन दो।")
        if len(review2.strip()) < 7000:
            review2 = send_text_prompt(page,"SCRIPT_EXPANSION",
                "पिछला संशोधित नैरेशन अभी पर्याप्त विस्तार में नहीं है। उसी तथ्य-जाँचे हुए नैरेशन को 1400 से 1800 हिंदी शब्दों में विस्तार दो। "
                "हर संवैधानिक बिंदु, ऐतिहासिक संदर्भ, Article 2 और Article 3 का अंतर, प्रक्रिया, उदाहरण, सीमाएँ और निष्कर्ष शामिल रखो। "
                "कोई नया अपुष्ट तथ्य न जोड़ो। केवल पूरा बोलने योग्य नैरेशन लौटाओ।")
        if len(review2.strip()) < 7000:
            raise RuntimeError("Gemini final narration remained below the required long-form length after expansion.")
        narration = review2.strip()
        save_text("article2_narration_final.txt",narration)
        log_event("ARTICLE2_SCRIPT_ACCEPTED", words=len(narration.split()), characters=len(narration))

        words = len(narration.split())
        target_assets = max(30,min(60,(words + 29)//30))
        sentences = [x.strip() for x in re.split(r"(?<=[।!?])\s+", narration) if x.strip()]
        scene_texts = []
        for i in range(target_assets):
            start = (i * len(sentences)) // target_assets
            end = max(start + 1, ((i + 1) * len(sentences)) // target_assets)
            scene_texts.append(" ".join(sentences[start:end]))
        manifest_path = OUT / "asset_manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else []
        assets = [ROOT / x["file"] for x in manifest if (ROOT / x["file"]).is_file()]
        seen_hashes = {x.get("sha256") for x in manifest if x.get("sha256")}
        video_mode = True
        video_count = sum(1 for x in assets if x.suffix == ".mp4")
        image_count = sum(1 for x in assets if x.suffix != ".mp4")
        log_event("VISUAL_PLAN_STARTED", target_assets=target_assets, narration_words=words,
                  estimated_minutes=round(words/130,1), existing_assets=len(assets))
        for i in range(len(assets)+1,target_assets+1):
            excerpt = scene_texts[i-1][:700]
            if video_mode:
                prompt = ("Create one original 8-10 second vertical 9:16 educational documentary video. "
                    "No text, no subtitles, no logos, no watermark. Show only this exact narration idea, "
                    "with a fresh composition and clear visual meaning: " + excerpt)
                try:
                    asset = send_visual_prompt(page,prompt,"video",i,seen_hashes)
                    video_count += 1
                except Exception as exc:
                    video_mode = False
                    log_event("VIDEO_LIMIT_OR_GENERATION_FAILURE_SWITCH_TO_IMAGES", scene=i,
                              error=type(exc).__name__, detail=str(exc)[:700],
                              unique_video_assets=video_count)
            if not video_mode:
                prompt = ("Create one high-quality original educational documentary still image in vertical 9:16. "
                    "No text, no captions, no logos, no watermark. Use a clear constitutional/history visual "
                    "directly illustrating this narration idea; avoid generic decoration: " + excerpt)
                asset = send_visual_prompt(page,prompt,"image",i,seen_hashes)
                image_count += 1
            relative = str(asset.relative_to(ROOT))
            manifest.append({"file":relative,"sha256":hashlib.sha256(asset.read_bytes()).hexdigest(),
                             "kind":"video" if asset.suffix==".mp4" else "image","scene":i})
            assets.append(asset)
            manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
            log_event("VISUAL_ASSET_CHECKPOINT", scene=i, total=target_assets, video_count=video_count,
                      image_count=image_count, saved=relative)
        browser.close()

    voice = OUT / "article2_hindi_voice.mp3"
    make_voice(narration,voice)
    final = ROOT / "space_reels_output" / "article2_final.mp4"
    render_on_github(assets,voice,final)
    log_event("ARTICLE2_WORKER_COMPLETE", final_video=str(final), videos=video_count,
              images=image_count, assets=len(assets), duration_seconds=round(probe_duration(final),1))

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        log_event("ARTICLE2_WORKER_FAILED", error=type(exc).__name__, detail=str(exc)[:1800])
        print("ARTICLE2_WORKER_FAILED",type(exc).__name__,str(exc)[:1800],file=sys.stderr,flush=True)
        raise
