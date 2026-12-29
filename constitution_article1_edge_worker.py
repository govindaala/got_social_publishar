#!/usr/bin/env python3
"""Fresh Article 1 Constitution worker: Gemini research, original-source media, Edge Hindi TTS."""
from __future__ import annotations
import asyncio, json, re, subprocess, sys, time
from pathlib import Path
import edge_tts
import constitution_series
import z_image_base_pipeline as base

ROOT = Path(__file__).resolve().parent
OUT = base.OUT
VOICE = "hi-IN-MadhurNeural"

# Gemini and Exa use their own bounded, sequential retry policies. Do not wrap them in
# unbounded loops: hard quota/billing exhaustion must not be hammered repeatedly.
def write_json(name, value):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")

def record_worker_warning(code, message, details=None):
    OUT.mkdir(parents=True, exist_ok=True)
    record = {"code": code, "message": message, "details": details or {}}
    with (OUT / "constitution_validation_warnings.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    print("ARTICLE1_VALIDATION_WARNING:", json.dumps(record, ensure_ascii=False), flush=True)

# Convert numeric forms only in the private TTS copy. The article/script and
# on-screen text remain untouched so pronunciation fixes cannot alter facts.
_HINDI_SMALL_NUMBERS = [
    "शून्य", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ",
    "दस", "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह", "सोलह", "सत्रह",
    "अठारह", "उन्नीस", "बीस", "इक्कीस", "बाईस", "तेईस", "चौबीस", "पच्चीस",
    "छब्बीस", "सत्ताईस", "अट्ठाईस", "उनतीस", "तीस", "इकतीस", "बत्तीस",
    "तैंतीस", "चौंतीस", "पैंतीस", "छत्तीस", "सैंतीस", "अड़तीस", "उनतालीस",
    "चालीस", "इकतालीस", "बयालीस", "तैंतालीस", "चवालीस", "पैंतालीस",
    "छियालीस", "सैंतालीस", "अड़तालीस", "उनचास", "पचास", "इक्यावन",
    "बावन", "तिरपन", "चौवन", "पचपन", "छप्पन", "सत्तावन", "अट्ठावन",
    "उनसठ", "साठ", "इकसठ", "बासठ", "तिरसठ", "चौंसठ", "पैंसठ",
    "छियासठ", "सड़सठ", "अड़सठ", "उनहत्तर", "सत्तर", "इकहत्तर",
    "बहत्तर", "तिहत्तर", "चौहत्तर", "पचहत्तर", "छिहत्तर", "सतहत्तर",
    "अठहत्तर", "उन्नासी", "अस्सी", "इक्यासी", "बयासी", "तिरासी",
    "चौरासी", "पचासी", "छियासी", "सत्तासी", "अट्ठासी", "नवासी",
    "नब्बे", "इक्यानवे", "बानवे", "तिरानवे", "चौरानवे", "पचानवे",
    "छियानवे", "सत्तानवे", "अट्ठानवे", "निन्यानवे",
]

def hindi_number_to_words(number):
    number = int(number)
    if number < 0:
        return "माइनस " + hindi_number_to_words(-number)
    if number < 100:
        return _HINDI_SMALL_NUMBERS[number]
    if number < 1000:
        hundreds, remainder = divmod(number, 100)
        prefix = hindi_number_to_words(hundreds) + " सौ"
        return prefix if not remainder else prefix + " " + hindi_number_to_words(remainder)
    if number < 10000:
        thousands, remainder = divmod(number, 1000)
        prefix = hindi_number_to_words(thousands) + " हज़ार"
        return prefix if not remainder else prefix + " " + hindi_number_to_words(remainder)
    return str(number)

def hindi_year_to_words(year):
    year = int(year)
    if 1000 <= year <= 1999:
        century, remainder = divmod(year, 100)
        prefix = hindi_number_to_words(century) + " सौ"
        return prefix if not remainder else prefix + " " + hindi_number_to_words(remainder)
    if 2000 <= year <= 2099:
        remainder = year - 2000
        return "दो हज़ार" if not remainder else "दो हज़ार " + hindi_number_to_words(remainder)
    return hindi_number_to_words(year)

def normalize_hindi_tts_numbers(value):
    text = str(value or "")
    # Normalize Devanagari digits before applying the same rules as ASCII digits.
    devanagari_digits = "०१२३४५६७८९"
    text = text.translate(str.maketrans(devanagari_digits, "0123456789"))
    months = (
        "जनवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|सितम्बर|"
        "अक्टूबर|नवंबर|नवम्बर|दिसंबर|दिसम्बर"
    )
    # Full dates first: day is cardinal, year is spoken in Indian year style.
    text = re.sub(
        rf"(?<!\d)(\d{{1,2}})\s+({months})\s+(\d{{4}})(?!\d)",
        lambda m: hindi_number_to_words(m.group(1)) + " " + m.group(2) + " " + hindi_year_to_words(m.group(3)),
        text,
        flags=re.IGNORECASE,
    )
    # Numeric dates such as 17/11/1949 become an unambiguous spoken date.
    text = re.sub(
        r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?!\d)",
        lambda m: hindi_number_to_words(m.group(1)) + " " + {"1":"जनवरी","2":"फरवरी","3":"मार्च","4":"अप्रैल","5":"मई","6":"जून","7":"जुलाई","8":"अगस्त","9":"सितंबर","10":"अक्टूबर","11":"नवंबर","12":"दिसंबर"}.get(str(int(m.group(2))), hindi_number_to_words(m.group(2))) + " " + hindi_year_to_words(m.group(3)),
        text,
    )
    # Ordinals and legal alphanumeric labels need context-aware readings.
    text = re.sub(
        r"(?<!\w)(\d+)(वाँ|वां|वीं|वा|वाँ|मा)(?!\w)",
        lambda m: hindi_number_to_words(m.group(1)) + {"वाँ":"वाँ","वां":"वाँ","वीं":"वीं","वा":"वाँ","मा":"वाँ"}[m.group(2)],
        text,
    )
    text = re.sub(
        r"(?<!\w)(\d+)\s*([A-Za-z])(?!\w)",
        lambda m: hindi_number_to_words(m.group(1)) + " " + {"A":"ए","B":"बी","C":"सी","D":"डी","E":"ई","F":"एफ","a":"ए","b":"बी","c":"सी","d":"डी","e":"ई","f":"एफ"}.get(m.group(2), m.group(2)),
        text,
    )
    # Numeric ranges and percentages are spoken naturally in Hindi.
    text = re.sub(
        r"(?<!\d)(\d+)\s*[–—-]\s*(\d+)(?!\d)",
        lambda m: hindi_number_to_words(m.group(1)) + " से " + hindi_number_to_words(m.group(2)),
        text,
    )
    text = re.sub(
        r"(?<!\d)(\d{4})(?!\d)",
        lambda m: hindi_year_to_words(m.group(1)) if 1000 <= int(m.group(1)) <= 2099 else m.group(1),
        text,
    )
    text = re.sub(
        r"(?<!\d)(\d+)(?:\s*)%",
        lambda m: hindi_number_to_words(m.group(1)) + " प्रतिशत",
        text,
    )
    text = re.sub(
        r"(?<!\w)(\d+)(?!\w)",
        lambda m: hindi_number_to_words(m.group(1)),
        text,
    )
    return re.sub(r"\s+", " ", text).strip()


def hindi_speech_text(text):
    return normalize_hindi_tts_numbers(text)


def _split_narration_into_batches(text, max_batches=3):
    """Split narration at sentence boundaries into at most three balanced, lossless batches."""
    value = str(text or "").strip()
    if not value:
        raise ValueError("Narration is empty; cannot plan source media.")
    sentences = [part.strip() for part in re.split(r"(?<=[।.!?])\s+", value) if part.strip()]
    if len(sentences) < 2:
        words = value.split()
        if len(words) < 2:
            return [value]
        midpoint = len(words) // 2
        sentences = [" ".join(words[:midpoint]), " ".join(words[midpoint:])]
    batch_count = min(max_batches, len(sentences))
    batches = [[] for _ in range(batch_count)]
    # Contiguous partitions preserve the original narration order.
    for index, sentence in enumerate(sentences):
        target = min(batch_count - 1, (index * batch_count) // len(sentences))
        batches[target].append(sentence)
    result = [" ".join(items) for items in batches if items]
    if " ".join(result).replace("  ", " ") != " ".join(sentences).replace("  ", " "):
        raise RuntimeError("Narration batch split did not preserve all source text.")
    return result


def build_source_media_plan(script, research):
    narration_batches = _split_narration_into_batches(script.get("narration", ""), 3)
    script_context = {
        "title": script.get("title", ""),
        "topic": script.get("topic", ""),
        "learning_objective": script.get("learning_objective", ""),
        "article_number": script.get("article_number", "1"),
    }
    digest = research.get("gemini_evidence_digest") or {
        "source_registry": [
            {"title": str(item.get("title") or "")[:180], "url": str(item.get("url") or "")}
            for item in research.get("results", []) if isinstance(item, dict) and item.get("url")
        ]
    }
    all_scenes = []
    models = []
    for batch_index, narration_part in enumerate(narration_batches, 1):
        prompt = (
            "आप भारतीय संविधान की शैक्षिक डॉक्यूमेंट्री के दृश्य-संपादक हैं। नीचे दिए narration segment के लिए "
            "केवल उसी segment के दृश्य बनाएं; दूसरे segments का अनुमान न लगाएं। इसे बिना तथ्य बदले 9:16 scenes में बाँटें। "
            "केवल इंटरनेट पर उपलब्ध वास्तविक मूल स्रोत-मीडिया: सरकारी/अभिलेखीय दस्तावेज़, वास्तविक ऐतिहासिक फोटो, "
            "संसद/संविधान सभा के रिकॉर्ड, वास्तविक वीडियो, न्यायालय के मूल दस्तावेज़ और संबंधित संस्थाओं के वास्तविक दृश्य। "
            "कोई AI-generated image, काल्पनिक दृश्य, procedural illustration, logo, विज्ञापन या generic stock photo नहीं। "
            "हर scene में 1-3 shots; हर shot में 2-4 छोटे English search_queries, कम-से-कम 2 fallback_queries, "
            "asset_type image/video, script_text, visual_description, duration_seconds, motion और overlay_text खाली string। "
            "स्क्रीन पर कोई text overlay नहीं। स्रोत-मीडिया न मिले तो invented visual न बनाएं। JSON object में scenes दें। "
            f"SEGMENT {batch_index}/{len(narration_batches)}\\nSCRIPT CONTEXT: "
            + json.dumps(script_context, ensure_ascii=False)
            + "\\nNARRATION SEGMENT: " + narration_part
            + "\\nCOMPACT VERIFIED SOURCE DIGEST: " + json.dumps(digest, ensure_ascii=False)
        )
        try:
            plan, model = base._generate_json(
                prompt, f"ARTICLE1_SOURCE_MEDIA_PLAN_{batch_index}_OF_{len(narration_batches)}",
                task="visual"
            )
        except Exception as exc:
            record_worker_warning("media_plan_model_unavailable", "Media-plan model request failed after bounded retries; use original-source search fallback.", {"batch": batch_index, "error": type(exc).__name__, "detail": str(exc)[:300]})
            plan, model = {}, "local_source_search_fallback"
        scenes = plan.get("scenes") if isinstance(plan, dict) else None
        if not isinstance(scenes, list) or not scenes:
            record_worker_warning("media_plan_schema", "Gemini media plan batch had no usable scenes; generated a source-search fallback from the narration segment.", {"batch": batch_index})
            scenes = [{
                "visual_description": script_context.get("title") or "Indian Constitution official archival records",
                "shots": [{
                    "asset_type": "image",
                    "search_queries": ["Indian Constitution Article 1 official government document", "Constitution of India archival official text"],
                    "fallback_queries": ["India Code Constitution of India PDF", "Legislative Department Constitution of India Article 1"],
                    "script_text": narration_part,
                    "visual_description": "Official Constitution of India text or relevant original archival record",
                    "duration_seconds": 8,
                    "motion": "slow pan"
                }]
            }]
        models.append(model)
        all_scenes.extend(scenes)
        print("ARTICLE1_MEDIA_PLAN_BATCH_COMPLETE:",
              f"{batch_index}/{len(narration_batches)}", "scenes=", len(scenes), flush=True)
    for n, scene in enumerate(all_scenes, 1):
        if not isinstance(scene, dict):
            record_worker_warning("media_scene_schema", "Malformed media scene replaced with a source-search fallback.", {"scene": n})
            scene = {"visual_description": script_context.get("title") or "Indian Constitution", "shots": []}
            all_scenes[n - 1] = scene
        scene["scene_no"] = n
        shots = scene.get("shots")
        if not isinstance(shots, list) or not shots:
            record_worker_warning("media_shot_schema", "Scene had no usable shots; a source-search fallback shot was added.", {"scene": n})
            scene["shots"] = [{
                "asset_type": "image",
                "search_queries": [str(scene.get("visual_description") or script_context.get("title") or "Indian Constitution official document")],
                "fallback_queries": ["India Code Constitution of India", "Legislative Department Constitution of India"],
                "script_text": "",
                "visual_description": str(scene.get("visual_description") or "Official Constitution source"),
                "duration_seconds": 8,
                "motion": "slow pan"
            }]
            shots = scene["shots"]
        for j, shot in enumerate(shots, 1):
            if not isinstance(shot, dict):
                record_worker_warning("media_shot_invalid", "Malformed media shot replaced with a source-search fallback.", {"scene": n, "shot": j})
                shot = {
                    "asset_type": "image",
                    "search_queries": [str(scene.get("visual_description") or script_context.get("title") or "Indian Constitution official document")],
                    "fallback_queries": ["India Code Constitution of India", "Legislative Department Constitution of India"],
                    "script_text": "",
                    "visual_description": str(scene.get("visual_description") or "Official Constitution source"),
                    "duration_seconds": 8,
                    "motion": "slow pan"
                }
                shots[j - 1] = shot
            shot["shot_id"] = f"{n:02d}{chr(64+j)}"
            shot["asset_type"] = shot.get("asset_type") if shot.get("asset_type") in {"image", "video"} else "image"
            shot["search_queries"] = [str(x).strip() for x in shot.get("search_queries", []) if str(x).strip()][:4]
            shot["fallback_queries"] = [str(x).strip() for x in shot.get("fallback_queries", []) if str(x).strip()][:4]
            shot["overlay_text"] = ""
            if not shot["search_queries"]:
                shot["search_queries"] = [str(scene.get("visual_description") or script.get("title") or "Indian Constitution archive")]
    return {
        "scenes": all_scenes,
        "media_policy": "original internet-sourced media only; no generated visuals",
        "model_used": models,
        "batch_count": len(narration_batches),
        "batching_policy": "up to three sequential narration segments; no full research JSON sent to media planner"
    }

def _split_hindi_narration(text, max_chars=1200):
    """Split narration at paragraph/sentence boundaries for reliable short TTS requests."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    sentences = []
    for paragraph in paragraphs:
        parts = re.split(r"(?<=[।!?])\s+", paragraph)
        sentences.extend(part.strip() for part in parts if part.strip())
    chunks, current = [], ""
    for sentence in sentences:
        while len(sentence) > max_chars:
            cut = max(sentence.rfind(" ", 0, max_chars), sentence.rfind(",", 0, max_chars))
            if cut < max_chars // 2:
                cut = max_chars
            chunks.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        candidate = (current + " " + sentence).strip()
        if current and len(candidate) > max_chars:
            chunks.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


async def make_edge_voice(text, target):
    spoken = hindi_speech_text(text)
    if not spoken.strip():
        raise RuntimeError("Narration is empty.")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    import hashlib
    chunk_fingerprint = hashlib.sha256(spoken.encode("utf-8")).hexdigest()[:12]
    chunk_dir = target.parent / (target.stem + "_tts_chunks_" + chunk_fingerprint)
    chunk_dir.mkdir(parents=True, exist_ok=True)
    chunks = _split_hindi_narration(spoken, max_chars=1200)
    if not chunks:
        raise RuntimeError("Narration produced no TTS chunks.")
    chunk_files = []
    for index, chunk in enumerate(chunks, start=1):
        chunk_path = chunk_dir / f"chunk_{index:04d}.mp3"
        if chunk_path.is_file() and chunk_path.stat().st_size > 1000:
            chunk_files.append(chunk_path)
            print(f"EDGE_TTS_CHUNK_REUSED: {index}/{len(chunks)}", flush=True)
            continue
        last_error = None
        for attempt in range(1, 5):
            try:
                await asyncio.wait_for(
                    edge_tts.Communicate(chunk, VOICE, rate="+20%", volume="+0%", pitch="-2Hz").save(str(chunk_path)),
                    timeout=120
                )
                if not chunk_path.is_file() or chunk_path.stat().st_size < 1000:
                    raise RuntimeError("Edge TTS chunk is missing or empty.")
                last_error = None
                print(f"EDGE_TTS_CHUNK_DONE: {index}/{len(chunks)} attempt={attempt}", flush=True)
                break
            except Exception as exc:
                last_error = exc
                print("EDGE_TTS_CHUNK_RETRY:", index, len(chunks), attempt, type(exc).__name__, str(exc)[:200], flush=True)
                if chunk_path.exists():
                    chunk_path.unlink()
                if attempt < 4:
                    await asyncio.sleep(8 * attempt)
        if last_error is not None:
            raise RuntimeError(f"Microsoft Edge TTS failed on chunk {index}/{len(chunks)} after four attempts.") from last_error
        chunk_files.append(chunk_path)

    concat_list = chunk_dir / "concat.txt"
    concat_list.write_text("".join(f"file '{p.resolve()}'\n" for p in chunk_files), encoding="utf-8")
    temp_target = target.with_name(target.stem + ".joined.tmp" + target.suffix)
    result = subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(temp_target)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True
    )
    if result.returncode != 0:
        raise RuntimeError("FFmpeg could not join Edge TTS chunks: " + (result.stderr or "")[-2500:])
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
    )
    if not temp_target.is_file() or temp_target.stat().st_size < 1000:
        raise RuntimeError("Joined Edge TTS audio is missing or empty.")
    temp_target.replace(target)
    write_json("edge_tts_manifest.json", {
        "provider": "Microsoft Edge TTS", "voice": VOICE, "source_text": text,
        "spoken_text": spoken, "audio_file": str(target.relative_to(ROOT)),
        "bytes": target.stat().st_size, "chunk_count": len(chunks),
        "chunk_max_chars": 1200, "playback_rate": "1.2x",
        "chunk_files": [str(p.relative_to(ROOT)) for p in chunk_files]
    })
    print(f"EDGE_TTS_ALL_CHUNKS_JOINED: {len(chunks)} chunks at 1.2x", flush=True)

def convert_to_portrait(video):
    temp = video.with_name("final_space_reel_portrait.tmp.mp4")
    command = [
        "ffmpeg","-y","-i",str(video),"-filter_complex",
        "[0:v]split=2[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:12[blur];"
        "[fg]scale=1080:1920:force_original_aspect_ratio=decrease[front];"
        "[blur][front]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30[v]",
        "-map","[v]","-map","0:a?","-c:v","libx264","-preset","medium","-crf","21",
        "-c:a","aac","-b:a","192k","-movflags","+faststart",str(temp)
    ]
    subprocess.run(command, check=True)
    if not temp.is_file() or temp.stat().st_size < 100000: raise RuntimeError("Portrait transcode failed.")
    temp.replace(video)
    probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries","stream=codec_type,width,height","-of","json",str(video)],text=True))
    streams=[x for x in probe.get("streams",[]) if x.get("codec_type")=="video"]
    if len(streams)!=1 or (int(streams[0].get("width",0)),int(streams[0].get("height",0)))!=(1080,1920):
        raise RuntimeError("Rendered output is not exactly 1080x1920.")
    return video

def run():
    OUT.mkdir(parents=True, exist_ok=True)
    print("CONSTITUTION_SERIES_EDGE_WORKER_START", flush=True)
    current_state, _ = constitution_series.load_state()
    requested_article = str(current_state.get("current_article") or "1")
    article_prefix = f"article{requested_article}"
    try:
        research, script = constitution_series.build_article_episode([])
    except Exception as exc:
        current_state, _ = constitution_series.load_state()
        requested_article = str(current_state.get("current_article") or requested_article)
        article_prefix = f"article{requested_article}"
        # Recover only when a complete, narration-bearing Constitution checkpoint exists.
        # This covers model/network/QA exceptions after the draft was safely checkpointed;
        # with no complete draft, preserve the original technical failure.
        # Keep the best corrected draft and QA memo instead of discarding it.
        research = base.load_checkpoint(f"constitution_article_{requested_article}_research") or {}
        script = None
        # The episode checkpoint is updated after each accepted writer correction,
        # so prefer it over the per-QA-cycle snapshots (which may be one revision older).
        latest_episode = base.load_checkpoint(f"constitution_article_{requested_article}_episode")
        if isinstance(latest_episode, dict) and str(latest_episode.get("narration") or "").strip():
            script = latest_episode
        if script is None:
            for cycle in range(4, 0, -1):
                candidate = base.load_checkpoint(f"constitution_article_{requested_article}_content_v{cycle:02d}")
                if isinstance(candidate, dict) and candidate.get("narration"):
                    script = candidate
                    break
        qa_note = None
        for cycle in range(4, 0, -1):
            candidate = base.load_checkpoint(f"constitution_article_{requested_article}_qa_note_{cycle:02d}")
            if isinstance(candidate, dict):
                qa_note = candidate
                break
        if not isinstance(script, dict):
            raise
        if not str(script.get("narration") or "").strip():
            raise RuntimeError("A recoverable checkpoint exists but contains no complete narration; preserving the original failure: " + type(exc).__name__ + ": " + str(exc)) from exc
        script["article_number"] = requested_article
        script["final_qa"] = {"approved": False, "verdict": "retained_for_improvement",
                              "issues": (qa_note or {}).get("issues", []),
                              "unsupported_claims": (qa_note or {}).get("unsupported_claims", []),
                              "source_qa_memo": qa_note}
        script["review_status"] = "needs_review"
        write_json(f"{article_prefix}_research.json", research)
        write_json(f"{article_prefix}_retained_draft_needs_review.json", script)
        # A complete recovered narration remains eligible for media, Edge TTS and
        # rendering. Its QA state is preserved as a warning, never upgraded to approved.
        record_worker_warning("draft_recovered_after_model_failure",
            "A previously saved complete draft was recovered after bounded model retries; continuing through media, TTS and rendering.",
            {"reason": str(exc)[:300], "qa_memo_available": isinstance(qa_note, dict)})
        print("ARTICLE1_DRAFT_RETAINED_WITH_WARNINGS_CONTINUING_TO_RENDER:", flush=True)
    article = str(script.get("article_number") or script.get("article") or "")
    if not article: raise RuntimeError("Constitution provision number is missing from the generated episode.")
    article_prefix = f"article{article}"
    write_json(f"{article_prefix}_research.json", research)
    final_qa_state = script.get("final_qa") if isinstance(script.get("final_qa"), dict) else {}
    if final_qa_state.get("approved") is True:
        write_json(f"{article_prefix}_approved_script.json", script)
    else:
        # Do not label a draft as approved; keep a separate renderable copy for
        # the explicit user opt-in publishing step, with its QA warning intact.
        write_json(f"{article_prefix}_retained_draft_needs_review.json", script)
        write_json(f"{article_prefix}_script_for_render.json", script)
    if not str(script.get("narration") or "").strip():
        record_worker_warning("narration_missing", "No usable narration was returned after bounded writer/QA recovery; research and draft shell retained for continuation.")
        write_json(f"{article_prefix}_retained_draft_needs_review.json", script)
        write_json(f"{article_prefix}_worker_result.json", {
            "status": "draft_retained_incomplete", "article": article, "rendered": False,
            "published": False, "reason": "narration_missing",
            "qa_status": (script.get("final_qa") or {}).get("verdict", "not_available")
        })
        return
    plan = build_source_media_plan(script, research)
    script["visual_plan"] = plan
    write_json(f"{article_prefix}_source_media_plan.json", plan)
    try:
        media = base.collect_media_for_scenes(script, research)
    except Exception as exc:
        record_worker_warning("media_collection_failed", "Original-media retrieval raised an error; continue with neutral renderer fallbacks and retain the diagnostic.", {"error": type(exc).__name__, "detail": str(exc)[:300]})
        media = []
    write_json(f"{article_prefix}_media_manifest.json", media)
    if not media:
        record_worker_warning(
            "original_media_not_found",
            "No original source media was retrieved; continue to render with the renderer's neutral visual fallback rather than stopping the pipeline."
        )
    missing=[]
    for scene in plan["scenes"]:
        number=int(scene["scene_no"])
        for shot in scene["shots"]:
            shot_id=str(shot["shot_id"])
            items=[x for x in media if int(x.get("scene_no") or -1)==number and
                   str(x.get("shot_id") or "")==shot_id and x.get("media_type") in {"image","video"} and
                   (ROOT/str(x.get("file",""))).is_file() and not x.get("ai_generated")]
            if not items: missing.append(f"{number}/{shot_id}")
    if missing:
        write_json(f"{article_prefix}_media_gaps.json", {"missing_shots":missing,"policy":"retain; do not invent replacement visuals"})
        record_worker_warning("partial_original_media", "Some planned shots have no original source media; continue with available original assets.", {"missing_shots": missing, "available_media_count": len(media)})
    audio = OUT / f"{article_prefix}_edge_hindi.mp3"
    asyncio.run(make_edge_voice(str(script.get("narration") or ""), audio))
    video = base.render(script, media, audio)
    video = convert_to_portrait(video)
    constitution_series.record_rendered_episode(script)
    write_json("script.json", script)
    final_qa = script.get("final_qa") if isinstance(script.get("final_qa"), dict) else {}
    warning_file = OUT / "constitution_validation_warnings.jsonl"
    warning_count = sum(1 for line in warning_file.read_text(encoding="utf-8").splitlines() if line.strip()) if warning_file.is_file() else 0
    write_json(f"{article_prefix}_worker_result.json", {"status":"rendered","article":article,"video":str(video),
        "media_count":len(media),"voice":VOICE,"published":False,
        "qa_approved": final_qa.get("approved") is True,
        "qa_verdict": final_qa.get("verdict", "not_available"),
        "validation_warning_count": warning_count,
        "facebook_target":{"name":"न्यायिक ज्ञान न्यूज","page_id":"594991824177930"},"instagram":False,
        "dimensions":"1080x1920"})
    print("CONSTITUTION_EDGE_WORKER_RENDERED:", article, script.get("episode_id"), video, flush=True)

if __name__ == "__main__":
    try: run()
    except Exception as exc:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "constitution_worker_failure.txt").write_text(type(exc).__name__ + ": " + str(exc), encoding="utf-8")
        print("CONSTITUTION_EDGE_WORKER_FAILED:", type(exc).__name__, str(exc), file=sys.stderr, flush=True)
        raise
