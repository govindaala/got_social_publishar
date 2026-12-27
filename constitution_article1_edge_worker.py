#!/usr/bin/env python3
"""Fresh Article 1 Constitution worker: Gemini research, original-source media, Edge Hindi TTS."""
from __future__ import annotations
import asyncio, json, re, sys
from pathlib import Path
import edge_tts
from num2words import num2words
import constitution_series
import z_image_base_pipeline as base

ROOT = Path(__file__).resolve().parent
OUT = base.OUT
VOICE = "hi-IN-MadhurNeural"

def write_json(name, value):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")

def hindi_speech_text(text):
    def convert(match):
        try: return num2words(int(match.group(0)), lang="hi")
        except Exception: return match.group(0)
    return re.sub(r"(?<![\w])\d{1,9}(?![\w])", convert, str(text or ""))

def build_source_media_plan(script, research):
    prompt = (
        "आप भारतीय संविधान की शैक्षिक डॉक्यूमेंट्री के दृश्य-संपादक हैं। स्वीकृत हिंदी narration को बिना तथ्य बदले 9:16 scenes में बाँटें। "
        "केवल इंटरनेट पर उपलब्ध वास्तविक मूल स्रोत-मीडिया: सरकारी/अभिलेखीय दस्तावेज़, वास्तविक ऐतिहासिक फोटो, संसद/संविधान सभा के रिकॉर्ड, "
        "वास्तविक वीडियो, न्यायालय के मूल दस्तावेज़ और संबंधित संस्थाओं के वास्तविक दृश्य। कोई FLUX/AI-generated image, काल्पनिक दृश्य, "
        "procedural illustration, logo, विज्ञापन या generic stock photo नहीं। हर scene में 1-3 shots; हर shot में 2-4 छोटे English "
        "search_queries, कम-से-कम 2 fallback_queries, asset_type image/video, script_text, visual_description, duration_seconds, motion "
        "और overlay_text खाली string। स्क्रीन पर कोई text overlay नहीं। स्रोत-मीडिया न मिले तो invented visual न बनाएं। JSON object में scenes दें। "
        "SCRIPT: " + json.dumps(script, ensure_ascii=False) + " RESEARCH: " + json.dumps(research, ensure_ascii=False)
    )
    plan, model = base._generate_json(prompt, "ARTICLE1_SOURCE_MEDIA_PLAN", task="visual")
    scenes = plan.get("scenes")
    if not isinstance(scenes, list) or not scenes: raise RuntimeError("Gemini source-media plan did not contain scenes.")
    for n, scene in enumerate(scenes, 1):
        scene["scene_no"] = int(scene.get("scene_no") or n)
        shots = scene.get("shots")
        if not isinstance(shots, list) or not shots: raise RuntimeError(f"Scene {n} has no shots.")
        for j, shot in enumerate(shots, 1):
            shot["shot_id"] = str(shot.get("shot_id") or f"{n:02d}{chr(64+j)}")
            shot["asset_type"] = shot.get("asset_type") if shot.get("asset_type") in {"image", "video"} else "image"
            shot["search_queries"] = [str(x).strip() for x in shot.get("search_queries", []) if str(x).strip()][:4]
            shot["fallback_queries"] = [str(x).strip() for x in shot.get("fallback_queries", []) if str(x).strip()][:4]
            shot["overlay_text"] = ""
            if not shot["search_queries"]: shot["search_queries"] = [str(scene.get("visual_description") or script.get("title") or "Indian Constitution archive")]
    plan["media_policy"] = "original internet-sourced media only; no generated visuals"
    plan["model_used"] = model
    return plan

async def make_edge_voice(text, target):
    spoken = hindi_speech_text(text)
    if not spoken.strip(): raise RuntimeError("Narration is empty.")
    await edge_tts.Communicate(spoken, VOICE, rate="-5%", volume="+0%", pitch="-2Hz").save(str(target))
    if not target.is_file() or target.stat().st_size < 1000: raise RuntimeError("Edge TTS output is missing or empty.")
    write_json("edge_tts_manifest.json", {"provider":"Microsoft Edge TTS","voice":VOICE,"source_text":text,
        "spoken_text":spoken,"audio_file":str(target.relative_to(ROOT)),"bytes":target.stat().st_size})

def run():
    OUT.mkdir(parents=True, exist_ok=True)
    print("ARTICLE1_FRESH_WORKER_START", flush=True)
    research, script = constitution_series.build_article_episode([])
    article = str(script.get("article_number") or script.get("article") or "")
    if article != "1": raise RuntimeError("Fresh Article 1 invariant failed: " + article)
    write_json("article1_research.json", research)
    write_json("article1_approved_script.json", script)
    plan = build_source_media_plan(script, research)
    script["visual_plan"] = plan
    write_json("article1_source_media_plan.json", plan)
    media = base.collect_media_for_scenes(script, research)
    write_json("article1_media_manifest.json", media)
    if not media: raise RuntimeError("No original source media retrieved; diagnostics retained.")
    for scene in plan["scenes"]:
        number = int(scene["scene_no"])
        items = [x for x in media if int(x.get("scene_no") or -1) == number and
                 x.get("media_type") in {"image","video"} and (ROOT / str(x.get("file",""))).is_file()]
        if not items:
            raise RuntimeError(f"Scene {number} has no downloaded original media; no invented visual will be substituted.")
    # Fail closed rather than allowing the legacy renderer to insert a procedural image.
    def no_synthetic_fallback(*args, **kwargs):
        raise RuntimeError("Original-source media is missing for this shot; no generated/procedural fallback is allowed.")
    base._create_procedural_documentary_fallback = no_synthetic_fallback
    audio = OUT / "article1_edge_hindi.mp3"
    asyncio.run(make_edge_voice(str(script.get("narration") or ""), audio))
    video = base.render(script, media, audio)
    write_json("article1_worker_result.json", {"status":"rendered","article":"1","video":str(video),
        "media_count":len(media),"voice":VOICE,"published":False,
        "facebook_target":{"name":"न्यायिक ज्ञान न्यूज","page_id":"594991824177930"},"instagram":False})
    print("ARTICLE1_EDGE_WORKER_RENDERED:", video, flush=True)

if __name__ == "__main__":
    try: run()
    except Exception as exc:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "article1_worker_failure.txt").write_text(type(exc).__name__ + ": " + str(exc), encoding="utf-8")
        print("ARTICLE1_EDGE_WORKER_FAILED:", type(exc).__name__, str(exc), file=sys.stderr, flush=True)
        raise
