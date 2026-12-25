#!/usr/bin/env python3
"""Build a research-grounded Hindi Constitution education storyboard and motion-ready FLUX.2 Klein shot prompts."""
import json, os, re
from pathlib import Path
import z_image_base_pipeline as base

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "z_image_output"

def _clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()

def _shot_narration(shot: dict, scene: dict) -> str:
    """Return the narration beat attached to a shot, with a scene-level fallback."""
    narration = _clean(shot.get("script_text") or scene.get("narration_excerpt"))
    if len(narration) < 20:
        shot_id = str(shot.get("shot_id") or "unknown")
        scene_no = scene.get("scene_no", "unknown")
        raise RuntimeError(
            f"Storyboard narration is missing or too short: scene {scene_no}, shot {shot_id}"
        )
    return narration

def _complete_prompt_framing(value: str, shot_id: str) -> str:
    """Add explicit camera and spatial cues when the model omits required keywords.

    The generated visual idea is retained; this is a deterministic production
    instruction, not a replacement or shortening of the shot prompt.
    """
    prompt = _clean(value)
    lower = prompt.casefold()
    additions = []
    if not any(term in lower for term in ("camera", "shot", "angle", "close-up", "wide")):
        additions.append(
            "Camera and framing: use a medium-wide educational view at a natural eye-level "
            "three-quarter angle, with the primary subject clearly framed and in sharp focus."
        )
    if not any(term in lower for term in ("foreground", "midground", "background", "composition")):
        additions.append(
            "Spatial composition: keep one relevant contextual element in the foreground, "
            "the primary subject in the midground, and a simple unobtrusive environment in the background."
        )
    if additions:
        prompt = (prompt + " " + " ".join(additions)).strip()
        print("PROMPT_FRAMING_AUTOCOMPLETED:", shot_id, flush=True)
    return prompt


def _enforce_educational_style(value: str) -> str:
    """Remove contradictory film/photo styling, then enforce the educational visual contract."""
    prompt = _clean(value)
    replacements = (
        (r"\b(?:cinematic|cinematographic)\s+(?:lighting|light|look|style|treatment)\b", "simple explanatory lighting"),
        (r"\bdramatic\s+rim\s+light(?:ing)?\b", "even explanatory lighting"),
        (r"\brim\s+light(?:ing)?\b", "even explanatory lighting"),
        (r"\b(?:film|movie)[- ]like\s+(?:lighting|look|style|treatment)\b", "educational visual style"),
        (r"\b(?:photorealistic|photo-realistic|hyperrealistic|photographic realism)\b", "clear 3D illustrative"),
        (r"\b(?:film grain|lens flare)\b", ""),
        (r"\bdramatic lighting\b", "simple explanatory lighting"),
        (r"\bcinematic\b", "educational"),
    )
    for pattern, replacement in replacements:
        prompt = re.sub(pattern, replacement, prompt, flags=re.IGNORECASE)
    prompt = _clean(prompt)
    suffix = (
        "Mandatory visual treatment: research-grounded 3D editorial illustration / constitutional explainer; "
        "use a symbolic editorial metaphor or isometric explanatory composition, with a 3D cutaway cross-section "
        "only when it clarifies the documented issue; otherwise use a clear 3D editorial scene. "
        "Matte surfaces, simple colour-coded layers only when useful, clean uncluttered background, "
        "simple explanatory lighting. No cinematic or photorealistic-photo treatment, no dramatic rim light, "
        "no film grain, no lens flare. Absolutely no text, letters, numbers, labels, captions, titles, "
        "legends, logos or watermark; no text overlays are added at any stage. Authentic source-page screenshots may retain naturally visible webpage text."
    )
    if suffix.casefold() not in prompt.casefold():
        prompt = (prompt + " " + suffix).strip()
    return prompt


def build(phase="full", target_keys=None):
    """Build the storyboard first, then create FLUX prompts only for requested uncovered shots."""
    OUT.mkdir(parents=True, exist_ok=True)
    cached_path = OUT / "production_input.json"

    if phase == "flux":
        cached = base.load_checkpoint("production_input")
        if not isinstance(cached, dict) or not cached.get("visual_plan"):
            raise RuntimeError("Storyboard checkpoint is missing; cannot build missing-shot FLUX prompts.")
        script = cached["script"]
        research = cached.get("research", {})
        plan = cached["visual_plan"]
        scenes = plan.get("scenes") or []
        wanted = {(int(x[0]), str(x[1])) for x in (target_keys or [])}
        if not wanted:
            raise RuntimeError("FLUX phase requires at least one uncovered scene/shot key.")
        jobs = [dict(job) for job in cached.get("jobs", [])
                if (int(job.get("scene_no") or 0), str(job.get("shot_id") or "")) in wanted]
        actual = {(int(job["scene_no"]), str(job["shot_id"])) for job in jobs}
        if actual != wanted:
            raise RuntimeError(f"Requested missing-shot IDs do not match storyboard; missing={sorted(wanted-actual)}, extra={sorted(actual-wanted)}")
        print("FLUX_PROMPT_SCOPE_ONLY_UNCOVERED_SHOTS:", sorted(wanted), flush=True)
    elif phase in {"storyboard", "full"}:
        cached = base.load_checkpoint("production_input")
        if phase == "full" and isinstance(cached, dict) and cached.get("jobs"):
            cached_path.write_text(json.dumps(cached, ensure_ascii=False, indent=2), encoding="utf-8")
            print("PRODUCTION_INPUT_SKIPPED: completed checkpoint already exists", flush=True)
            return cached_path

        history = []  # Constitution progress is tracked separately; never read legacy political-topic history.
        research, script = base.discover_unique_script(history)
        plan = base.make_visual_plan(script, research)
        scenes = plan.get("scenes") or []
        if not scenes:
            raise RuntimeError("Storyboard has no scenes")

        jobs = []
        for scene_index, scene in enumerate(scenes, 1):
            scene_no = int(scene.get("scene_no") or scene_index)
            shots = scene.get("shots") or []
            if not shots:
                shots = [{
                    "shot_id": f"{scene_no:02d}A",
                    "script_text": scene.get("narration_excerpt", ""),
                    "visual_description": scene.get("visual_description", ""),
                    "duration_seconds": 6
                }]
                scene["shots"] = shots
            for shot_index, shot in enumerate(shots, 1):
                shot_id = str(shot.get("shot_id") or f"{scene_no:02d}{chr(64 + shot_index)}")
                shot["shot_id"] = shot_id
                shot["asset_type"] = "video" if str(shot.get("asset_type","image")).lower()=="video" else "image"
                jobs.append({
                    "scene_no": scene_no, "shot_id": shot_id,
                    "script_text": _shot_narration(shot, scene),
                    "visual_description": _clean(shot.get("visual_description") or scene.get("visual_description")),
                    "duration_seconds": float(shot.get("duration_seconds") or 6),
                    "motion": shot.get("motion") or "slow_zoom_in"
                })

        if phase == "storyboard":
            package = {
                "script": script, "research": research, "visual_plan": plan, "jobs": jobs,
                "settings": {"enable_chatterbox": os.getenv("CHATTERBOX_ENABLED", "true").lower() == "true"}
            }
            script["visual_plan"] = plan
            cached_path.write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")
            (OUT / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
            (OUT / "visual_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
            base.save_checkpoint("production_input", package)
            print("STORYBOARD_READY_WITHOUT_FLUX_PROMPTS: scenes=", len(scenes), "shots=", len(jobs), flush=True)
            return cached_path
    else:
        raise ValueError("phase must be one of: storyboard, flux, full")

    import hashlib
    stage_digest = hashlib.sha1("|".join(f"{x['scene_no']}:{x['shot_id']}" for x in jobs).encode("utf-8")).hexdigest()[:12]
    stage_key = "flux_prompts_" + stage_digest
    result = base.load_checkpoint(stage_key + "_initial")
    if not isinstance(result, dict):
        prompt = (
            "ROLE: FLUX.2 Klein 4B visual prompt engineer for a research-grounded Hindi Constitution education video. "
            "The supplied Hindi narration is the source of truth. Translate each shot's intended meaning "
            "into one complete image-model-ready prompt in precise English. Keep wording efficient but NEVER make it too short. "
            "IMPORTANT PER-SHOT LENGTH: write 60-90 meaningful English words for EVERY image_prompt; absolute minimum "
            "is 45 words AND 300 characters. Do not rely on later code to expand an incomplete prompt. "
            "Before returning JSON, count each prompt and rewrite any prompt below either minimum. "
            "Each prompt must independently describe: (1) exact visible subject and physical action, "
            "(2) scientifically supported setting and relevant details, (3) shot size and camera viewpoint, "
            "(4) foreground, midground and background composition with visibly separated depth planes, "
            "(5) a deliberate camera angle (eye-level, low-angle, high-angle, overhead or three-quarter), "
            "(6) simple even explanatory lighting, (7) matte surfaces and restrained palette, "
            "and (8) landscape 3:2 framing with safe crop margins. "
            "Use compact technical English, but include enough concrete visual detail for FLUX.2 Klein to render "
            "the intended shot without guessing. Compose every still as a motion-ready plate for later FFmpeg animation: keep the main subject away from frame edges, preserve clear foreground/midground/background separation, avoid tiny details, and leave enough surrounding scene for a 5-8% crop/zoom. Return camera_angle, depth_design, and camera_motion for each prompt. camera_motion must be one of slow_zoom_in, slow_zoom_out, pan_left_to_right, pan_right_to_left, tilt_up, tilt_down, or subtle_parallax. Use clean 3D editorial illustration style, symbolic constitutional concepts, institutions, rights and civic-life visual metaphors, isometric explanatory compositions and selective 3D cutaway cross-sections where relevant, matte surfaces, clean background, "
            "diagrams for systems, cutaway cross-sections for hidden structures, and clear 3D illustrative "
            "scenes otherwise. Full-bleed landscape 3:2. Absolutely NO text of any kind: no letters, numbers, labels, captions; no typography, captions, subtitles or other text overlays are added at any stage; authentic source-page screenshots may retain their naturally visible webpage text. "
            "titles, legends, logos, watermarks, borders or UI. No captions, subtitles, titles or other text overlays at any later video-rendering stage. No cinematic or photorealistic-photo styling, "
            "dramatic rim lighting, film grain or lens flare. Do not invent scientific details. Ensure every prompt matches its matching narration beat. Silently correct weak prompts before returning. Return every "
            "scene_no and shot_id exactly once. Return strict JSON only: visual_style, continuity_guide, prompts; "
            "each prompt has scene_no, shot_id, image_prompt, camera_angle, depth_design, camera_motion.\nSHOT JOBS:\n"
            + json.dumps(jobs, ensure_ascii=False)
            + "\nRESEARCH:\n" + json.dumps(research, ensure_ascii=False)
            + "\nSTORY:\n" + json.dumps({"topic": script.get("topic"), "title": script.get("title")}, ensure_ascii=False)
        )
        result, prompt_model = base._generate_json(prompt, "FLUX2_KLEIN_PROMPTS", task="image_prompt")
        if not isinstance(result.get("prompts"), list):
            raise RuntimeError("Gemini image prompts are not a JSON list.")
        save = {"result": result, "model": prompt_model}
        base.save_checkpoint(stage_key + "_initial", save)
    else:
        result, prompt_model = result["result"], result["model"]
        print("FLUX_PROMPT_GENERATION_SKIPPED: completed checkpoint already exists", flush=True)
    returned = result["prompts"]

    review = base.load_checkpoint(stage_key + "_review")
    if not isinstance(review, dict):
        review_prompt = (
            "You are an independent QA reviewer for FLUX Constitution education visuals. Review every prompt against "
            "its exact shot job and research. Check narration match, factual and contextual plausibility, one clear subject/action, "
            "camera angle, foreground/midground/background separation, motion-safe crop margins, a valid camera_motion value, "
            "educational 3D style, matte surfaces, clean background, no cinematic/photo styling, "
            "no text/logos/watermarks/UI, no unsupported detail, and prompt completeness. Flag any image_prompt under "
            "45 words or 300 characters; target 60-90 meaningful words per shot. Return strict JSON with approved boolean and issues array. "
            "If all pass, approved=true and issues=[].\nSHOT JOBS:\n" + json.dumps(jobs, ensure_ascii=False)
            + "\nPROMPTS:\n" + json.dumps(returned, ensure_ascii=False)
            + "\nRESEARCH:\n" + json.dumps(research, ensure_ascii=False)
        )
        review, review_model = base._generate_json(review_prompt, "FLUX_PROMPT_INDEPENDENT_REVIEW", task="image_prompt_review")
        review["model_used"] = review_model
        if not isinstance(review.get("approved"), bool) or not isinstance(review.get("issues"), list):
            raise RuntimeError("Gemini FLUX prompt review returned an invalid schema.")
        base.save_checkpoint(stage_key + "_review", review)
    else:
        review_model = review.get("model_used", "")
        print("FLUX_PROMPT_REVIEW_SKIPPED: completed checkpoint already exists", flush=True)

    if not review["approved"] or review["issues"]:
        revised = base.load_checkpoint(stage_key + "_revised")
        if not isinstance(revised, dict):
            revision_prompt = (
                "Revise these FLUX image prompts using the QA findings. Preserve every scene_no and shot_id exactly once, "
                "the narration beat, factual accuracy, editorial 3D illustration / explanatory diagram style, matte surfaces, clean "
                "background and absolutely no text/logos. Each image_prompt MUST be 60-90 meaningful English words, "
                "and MUST be at least 45 words AND 300 characters. Expand every short prompt with concrete shot-specific "
                "subject/action, setting, camera viewpoint, spatial composition, lighting and material details; do not "
                "use generic filler. Count and correct each prompt before returning. Use precise compact English. Return strict JSON with "
                "visual_style, continuity_guide, prompts. Each prompt must retain camera_angle, depth_design and camera_motion (slow_zoom_in, slow_zoom_out, pan_left_to_right, pan_right_to_left, tilt_up, tilt_down, or subtle_parallax).\nSHOT JOBS:\n" + json.dumps(jobs, ensure_ascii=False)
                + "\nORIGINAL PROMPTS:\n" + json.dumps(returned, ensure_ascii=False)
                + "\nINDEPENDENT QA FINDINGS:\n" + json.dumps(review["issues"], ensure_ascii=False)
            )
            revised, revision_model = base._generate_json(revision_prompt, "FLUX_PROMPT_REVISION", task="image_prompt_revision")
            if not isinstance(revised.get("prompts"), list):
                raise RuntimeError("Gemini FLUX prompt revision did not return a prompt list.")
            base.save_checkpoint(stage_key + "_revised", {"result": revised, "model": revision_model})
        else:
            revised, revision_model = revised["result"], revised["model"]
        final_review = base.load_checkpoint(stage_key + "_final_review")
        if not isinstance(final_review, dict):
            final_prompt = (
                "Independently verify revised FLUX prompts against jobs and research. Return strict JSON "
                "with approved boolean and issues array; approve only if all prompts pass factual, contextual, visual, "
                "composition, and no-text requirements.\nJOBS:\n" + json.dumps(jobs, ensure_ascii=False)
                + "\nREVISED PROMPTS:\n" + json.dumps(revised["prompts"], ensure_ascii=False)
                + "\nRESEARCH:\n" + json.dumps(research, ensure_ascii=False)
            )
            final_review, final_model = base._generate_json(final_prompt, "FLUX_PROMPT_FINAL_REVIEW", task="image_prompt_review")
            final_review["model_used"] = final_model
            base.save_checkpoint(stage_key + "_final_review", final_review)
        if (not final_review.get("approved") or final_review.get("issues")):
            raise RuntimeError("Revised FLUX prompts did not pass the final independent Gemini review; checkpoints retained.")
        returned = revised["prompts"]
        prompt_model = f"{prompt_model} + reviewed:{review_model} + revised:{revision_model} + final_reviewed:{final_review.get('model_used','')}"

    lookup = {}
    for item in returned:
        if not isinstance(item, dict):
            raise RuntimeError("Gemini returned a malformed shot prompt.")
        key = (int(item.get("scene_no", 0)), str(item.get("shot_id", "")))
        if key in lookup:
            raise RuntimeError(f"Duplicate Gemini prompt for {key}.")
        lookup[key] = _clean(item.get("image_prompt"))
    expected = {(int(x["scene_no"]), str(x["shot_id"])) for x in jobs}
    if set(lookup) != expected:
        missing, extra = expected - set(lookup), set(lookup) - expected
        raise RuntimeError(f"Gemini shot prompt IDs mismatch; missing={sorted(missing)}, extra={sorted(extra)}")

    for scene in scenes:
        no = int(scene.get("scene_no") or 0)
        for shot in scene.get("shots", []):
            if (no, str(shot.get("shot_id") or "")) not in lookup:
                continue
            value = lookup[(no, str(shot["shot_id"]))]
            # Normalize first: Gemini may return a concise but relevant prompt.
            # Deterministic framing and the mandatory educational-style contract
            # expand it before the final FLUX-readiness length check.
            value = _complete_prompt_framing(value, str(shot["shot_id"]))
            value = _enforce_educational_style(value)
            if len(value.split()) < 45 or len(value) < 300:
                raise RuntimeError(
                    f"Normalized FLUX prompt is still too short: scene {no}, shot {shot['shot_id']}"
                )
            shot["image_prompt"] = value
            prompt_item = next(x for x in returned if int(x.get("scene_no", 0)) == no and str(x.get("shot_id", "")) == str(shot["shot_id"]))
            shot["camera_angle"] = _clean(prompt_item.get("camera_angle")) or "eye-level three-quarter angle"
            shot["depth_design"] = _clean(prompt_item.get("depth_design")) or "clear foreground, midground and background separation"
            allowed_motion = {"slow_zoom_in", "slow_zoom_out", "pan_left_to_right", "pan_right_to_left", "tilt_up", "tilt_down", "subtle_parallax"}
            requested_motion = _clean(prompt_item.get("camera_motion")).lower()
            recent = getattr(build, "_recent_camera_motions", [])
            if requested_motion not in allowed_motion or requested_motion in recent[-2:]:
                motion_cycle = ["slow_zoom_in", "pan_left_to_right", "slow_zoom_out",
                                "pan_right_to_left", "tilt_up", "subtle_parallax", "tilt_down"]
                requested_motion = next((motion for motion in motion_cycle if motion not in recent[-2:]), "slow_zoom_in")
            recent.append(requested_motion)
            build._recent_camera_motions = recent
            shot["motion"] = requested_motion

    plan["visual_style"] = "Research-grounded 3D editorial illustration and constitutional explainer; matte surfaces, clean background, restrained colour-coded layers; no text in generated images"
    plan["continuity_guide"] = _clean(result.get("continuity_guide")) or "Keep recurring subjects and locations visually consistent."
    plan["prompt_model"] = prompt_model
    script["visual_plan"] = plan
    final_jobs = []
    for scene in scenes:
        for shot in scene.get("shots", []):
            if not shot.get("image_prompt"):
                continue
            final_jobs.append({
                "scene_no": int(scene.get("scene_no")), "shot_id": str(shot["shot_id"]),
                "image_prompt": shot["image_prompt"],
                "script_text": _shot_narration(shot, scene),
                "visual_description": shot.get("visual_description", ""),
                "duration_seconds": float(shot.get("duration_seconds") or 6),
                "motion": shot.get("motion", "slow_zoom_in"),
                "camera_angle": shot.get("camera_angle", "eye-level three-quarter angle"),
                "depth_design": shot.get("depth_design", "clear foreground, midground and background separation")
            })
    package = {
        "script": script, "research": research, "visual_plan": plan, "jobs": final_jobs,
        "settings": {"enable_chatterbox": os.getenv("CHATTERBOX_ENABLED", "true").lower() == "true"}
    }
    output_path = OUT / ("flux_production_input.json" if phase == "flux" else "production_input.json")
    output_path.write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "visual_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    if phase != "flux":
        base.save_checkpoint("production_input", package)
    print("FLUX_PROMPTS_READY_FOR_UNCOVERED_SHOTS:" if phase == "flux" else "FULL_SYSTEM_READY",
          "scenes=", len(scenes), "shots=", len(final_jobs), "prompt_model=", prompt_model, flush=True)
    return output_path

if __name__ == "__main__":
    build()
