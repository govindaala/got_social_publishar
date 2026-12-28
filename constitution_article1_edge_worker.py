#!/usr/bin/env python3
"""Fresh Article 1 Constitution worker: Gemini research, original-source media, Edge Hindi TTS."""
from __future__ import annotations
import asyncio, json, re, subprocess, sys, time
from pathlib import Path
import edge_tts
from num2words import num2words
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

def _hindi_spoken_number(value, year=False):
    number = int(value)
    if year and 1800 <= number <= 1999:
        century, remainder = divmod(number, 100)
        return num2words(century, lang="hi") + " सौ" + ((" " + num2words(remainder, lang="hi")) if remainder else "")
    if year and 2000 <= number <= 2099:
        remainder = number - 2000
        return "दो हज़ार" + ((" " + num2words(remainder, lang="hi")) if remainder else "")
    return num2words(number, lang="hi")


def hindi_speech_text(text):
    value = str(text or "")
    months = {
        1:"जनवरी", 2:"फ़रवरी", 3:"मार्च", 4:"अप्रैल", 5:"मई", 6:"जून",
        7:"जुलाई", 8:"अगस्त", 9:"सितंबर", 10:"अक्टूबर", 11:"नवंबर", 12:"दिसंबर"
    }
    def convert_date(match):
        day, month, year = (int(x) for x in match.groups())
        if not 1 <= day <= 31 or month not in months:
            return match.group(0)
        return (_hindi_spoken_number(day) + " " + months[month] + " "
                + _hindi_spoken_number(year, year=True))
    value = re.sub(r"(?<!\\d)(\\d{1,2})[./-](\\d{1,2})[./-](\\d{4})(?!\\d)", convert_date, value)
    def convert_year(match):
        number = int(match.group(0))
        return _hindi_spoken_number(number, year=True) if 1800 <= number <= 2099 else match.group(0)
    value = re.sub(r"(?<!\\d)(?:18|19|20)\\d{2}(?!\\d)", convert_year, value)
    def convert_number(match):
        try: return _hindi_spoken_number(match.group(0))
        except Exception: return match.group(0)
    # Do not leave Hindi ordinal suffixes such as 42वाँ as Arabic numerals.
    return re.sub(r"(?<![0-9A-Za-z])\\d{1,9}(?![0-9A-Za-z])", convert_number, value)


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

async def make_edge_voice(text, target):
    spoken = hindi_speech_text(text)
    if not spoken.strip(): raise RuntimeError("Narration is empty.")
    target = Path(target)
    last_error = None
    for attempt in range(1, 4):
        try:
            await asyncio.wait_for(
                edge_tts.Communicate(spoken, VOICE, rate="-5%", volume="+0%", pitch="-2Hz").save(str(target)),
                timeout=180
            )
            if not target.is_file() or target.stat().st_size < 1000:
                raise RuntimeError("Edge TTS output is missing or empty.")
            write_json("edge_tts_manifest.json", {"provider":"Microsoft Edge TTS","voice":VOICE,"source_text":text,
                "spoken_text":spoken,"audio_file":str(target.relative_to(ROOT)),"bytes":target.stat().st_size,
                "attempts":attempt})
            return
        except Exception as exc:
            last_error = exc
            print("EDGE_TTS_RETRY:", attempt, type(exc).__name__, str(exc)[:240], flush=True)
            if target.exists():
                target.unlink()
            if attempt < 3:
                await asyncio.sleep(10)
    raise RuntimeError("Microsoft Edge TTS failed after three bounded attempts.") from last_error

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
    print("ARTICLE1_FRESH_WORKER_START", flush=True)
    try:
        research, script = constitution_series.build_article_episode([])
    except Exception as exc:
        # Recover only when a complete, narration-bearing Article 1 checkpoint exists.
        # This covers model/network/QA exceptions after the draft was safely checkpointed;
        # with no complete draft, preserve the original technical failure.
        # Keep the best corrected draft and QA memo instead of discarding it.
        research = base.load_checkpoint("constitution_article_1_research") or {}
        script = None
        # The episode checkpoint is updated after each accepted writer correction,
        # so prefer it over the per-QA-cycle snapshots (which may be one revision older).
        latest_episode = base.load_checkpoint("constitution_article_1_episode")
        if isinstance(latest_episode, dict) and str(latest_episode.get("narration") or "").strip():
            script = latest_episode
        if script is None:
            for cycle in range(4, 0, -1):
                candidate = base.load_checkpoint(f"constitution_article_1_content_v{cycle:02d}")
                if isinstance(candidate, dict) and candidate.get("narration"):
                    script = candidate
                    break
        qa_note = None
        for cycle in range(4, 0, -1):
            candidate = base.load_checkpoint(f"constitution_article_1_qa_note_{cycle:02d}")
            if isinstance(candidate, dict):
                qa_note = candidate
                break
        if not isinstance(script, dict):
            raise
        if not str(script.get("narration") or "").strip():
            raise RuntimeError("A recoverable checkpoint exists but contains no complete narration; preserving the original failure: " + type(exc).__name__ + ": " + str(exc)) from exc
        script["article_number"] = "1"
        script["final_qa"] = {"approved": False, "verdict": "retained_for_improvement",
                              "issues": (qa_note or {}).get("issues", []),
                              "unsupported_claims": (qa_note or {}).get("unsupported_claims", []),
                              "source_qa_memo": qa_note}
        script["review_status"] = "needs_review"
        write_json("article1_research.json", research)
        write_json("article1_retained_draft_needs_review.json", script)
        # A complete recovered narration remains eligible for media, Edge TTS and
        # rendering. Its QA state is preserved as a warning, never upgraded to approved.
        record_worker_warning("draft_recovered_after_model_failure",
            "A previously saved complete draft was recovered after bounded model retries; continuing through media, TTS and rendering.",
            {"reason": str(exc)[:300], "qa_memo_available": isinstance(qa_note, dict)})
        print("ARTICLE1_DRAFT_RETAINED_WITH_WARNINGS_CONTINUING_TO_RENDER:", flush=True)
    article = str(script.get("article_number") or script.get("article") or "")
    if article != "1": raise RuntimeError("Fresh Article 1 invariant failed: " + article)
    write_json("article1_research.json", research)
    final_qa_state = script.get("final_qa") if isinstance(script.get("final_qa"), dict) else {}
    if final_qa_state.get("approved") is True:
        write_json("article1_approved_script.json", script)
    else:
        # Do not label a draft as approved; keep a separate renderable copy for
        # the explicit user opt-in publishing step, with its QA warning intact.
        write_json("article1_retained_draft_needs_review.json", script)
        write_json("article1_script_for_render.json", script)
    if not str(script.get("narration") or "").strip():
        record_worker_warning("narration_missing", "No usable narration was returned after bounded writer/QA recovery; research and draft shell retained for continuation.")
        write_json("article1_retained_draft_needs_review.json", script)
        write_json("article1_worker_result.json", {
            "status": "draft_retained_incomplete", "article": "1", "rendered": False,
            "published": False, "reason": "narration_missing",
            "qa_status": (script.get("final_qa") or {}).get("verdict", "not_available")
        })
        return
    plan = build_source_media_plan(script, research)
    script["visual_plan"] = plan
    write_json("article1_source_media_plan.json", plan)
    try:
        media = base.collect_media_for_scenes(script, research)
    except Exception as exc:
        record_worker_warning("media_collection_failed", "Original-media retrieval raised an error; continue with neutral renderer fallbacks and retain the diagnostic.", {"error": type(exc).__name__, "detail": str(exc)[:300]})
        media = []
    write_json("article1_media_manifest.json", media)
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
        write_json("article1_media_gaps.json", {"missing_shots":missing,"policy":"retain; do not invent replacement visuals"})
        record_worker_warning("partial_original_media", "Some planned shots have no original source media; continue with available original assets.", {"missing_shots": missing, "available_media_count": len(media)})
    audio = OUT / "article1_edge_hindi.mp3"
    asyncio.run(make_edge_voice(str(script.get("narration") or ""), audio))
    video = base.render(script, media, audio)
    video = convert_to_portrait(video)
    write_json("script.json", script)
    final_qa = script.get("final_qa") if isinstance(script.get("final_qa"), dict) else {}
    warning_file = OUT / "constitution_validation_warnings.jsonl"
    warning_count = sum(1 for line in warning_file.read_text(encoding="utf-8").splitlines() if line.strip()) if warning_file.is_file() else 0
    write_json("article1_worker_result.json", {"status":"rendered","article":"1","video":str(video),
        "media_count":len(media),"voice":VOICE,"published":False,
        "qa_approved": final_qa.get("approved") is True,
        "qa_verdict": final_qa.get("verdict", "not_available"),
        "validation_warning_count": warning_count,
        "facebook_target":{"name":"न्यायिक ज्ञान न्यूज","page_id":"594991824177930"},"instagram":False,
        "dimensions":"1080x1920"})
    print("ARTICLE1_EDGE_WORKER_RENDERED:", video, flush=True)

if __name__ == "__main__":
    try: run()
    except Exception as exc:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "article1_worker_failure.txt").write_text(type(exc).__name__ + ": " + str(exc), encoding="utf-8")
        print("ARTICLE1_EDGE_WORKER_FAILED:", type(exc).__name__, str(exc), file=sys.stderr, flush=True)
        raise
