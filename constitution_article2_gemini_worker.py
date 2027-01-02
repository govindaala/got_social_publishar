#!/usr/bin/env python3
"""Isolated Gemini-only Article 2 research, Hindi narration and video worker."""
from __future__ import annotations
import asyncio, hashlib, json, re, subprocess
from pathlib import Path
import requests, fitz, edge_tts
import z_image_base_pipeline as base

ROOT = Path(__file__).resolve().parent
OUT = base.OUT
ARTICLE = "2"
SOURCE_URL = "https://www.legislative.gov.in/static/uploads/2025/08/b9a933fb88c0a5afba254256bc55a3f0.pdf"
VOICE = "hi-IN-MadhurNeural"

def save(name, value):
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path

def log(event, **data):
    print("ARTICLE2_" + event + ":", json.dumps(data, ensure_ascii=False), flush=True)

def acquire_official_source():
    OUT.mkdir(parents=True, exist_ok=True)
    pdf_path = OUT / "constitution_official_legislative_department.pdf"
    if not pdf_path.is_file() or pdf_path.stat().st_size < 100000:
        response = requests.get(SOURCE_URL, timeout=(30, 180))
        response.raise_for_status()
        if not response.content.startswith(b"%PDF"):
            raise RuntimeError("Official Legislative Department source did not return a PDF.")
        pdf_path.write_bytes(response.content)
    doc = fitz.open(pdf_path)
    matches = []
    # Prefer the page containing the operative clause, not the earlier Contents entry.
    for index, page in enumerate(doc):
        page_text = page.get_text("text")
        normalized = re.sub(r"\\s+", " ", page_text)
        if re.search(r"Parliament\\s+may\\s+by\\s+law\\s+admit\\s+into\\s+the\\s+Union", normalized, re.I):
            matches.append((index, page_text))
    if not matches:
        for index, page in enumerate(doc):
            page_text = page.get_text("text")
            if re.search(r"Admission or establishment of new States", page_text, re.I):
                matches.append((index, page_text))
    if not matches:
        raise RuntimeError("Article 2 operative text was not located in the official Constitution PDF.")
    page_index, article_page_text = matches[0]
    context_pages = [{"page": i+1, "text": doc[i].get_text("text")[:9000]}
                     for i in range(max(0, page_index-1), min(len(doc), page_index+3))]
    pix = doc[page_index].get_pixmap(matrix=fitz.Matrix(2.0, 2.0), alpha=False)
    raw = OUT / "article2_official_page.png"
    pix.save(raw)
    from PIL import Image
    with Image.open(raw) as opened:
        im = opened.convert("RGB")
        w, h = im.size
        crops = [(0, 0, w, h), (0, 0, w, int(h*0.68)), (0, int(h*0.22), w, h)]
        media = []
        for n, crop in enumerate(crops, 1):
            target = OUT / f"article2_official_source_view_{n}.jpg"
            im.crop(crop).save(target, quality=94, optimize=True)
            media.append({
                "scene_no": n, "shot_id": f"{n:02d}A", "media_type": "image",
                "file": str(target.relative_to(ROOT)),
                "source": "Government of India, Legislative Department — Constitution of India",
                "title": "Official Constitution of India — Article 2 page",
                "description": "Original page image from the official Constitution PDF",
                "url": SOURCE_URL, "ai_generated": False, "is_source_evidence": True,
            })
    doc.close()
    return {
        "article": ARTICLE, "source_url": SOURCE_URL,
        "source_title": "The Constitution of India — Legislative Department, Government of India",
        "pdf_sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
        "article_pdf_page": page_index + 1, "article_text": article_page_text[:12000],
        "context_pages": context_pages, "media": media,
    }

def generate_research(source):
    prompt = (
        "You are a constitutional law researcher. Research ONLY Indian Constitution Article 2. "
        "Use the supplied official Government of India Constitution text as the primary legal source. "
        "Explain the exact operative clause, its legal scope, Parliament's role, what 'admit into the Union' "
        "and 'establish new States' mean, and carefully distinguish Article 2 from Article 3 and Article 4. "
        "Do not invent cases, dates, examples, quotations or amendment history. If the supplied text does not "
        "establish a historical claim, mark it as a research gap and omit it from factual narration. "
        "Separate constitutional text, legal interpretation and historical context. Return JSON with "
        "article_number, exact_text, plain_language_meaning, key_legal_points, article_3_comparison, "
        "article_4_context, historical_context, misconceptions, limitations, source_registry, open_gaps. "
        "Every legal proposition must be linked to the supplied source URL.\nSOURCE BUNDLE:\n"
        + json.dumps({k:v for k,v in source.items() if k != "media"}, ensure_ascii=False)
    )
    cached = base.load_checkpoint("constitution_article_2_gemini_research")
    if isinstance(cached, dict) and str(cached.get("article_number")) == "2" and cached.get("exact_text"):
        log("RESEARCH_CHECKPOINT_REUSED", article="2")
        return cached
    result, model = base._generate_json(prompt, "ARTICLE2_GEMINI_RESEARCH", task="legal_research")
    result.update({"model_used": model, "source_url": SOURCE_URL, "article_number": ARTICLE})
    save("article2_research.json", result)
    base.save_checkpoint("constitution_article_2_gemini_research", result)
    log("RESEARCH_COMPLETE", model=model, source_page=source["article_pdf_page"])
    return result

def generate_script(research):
    prompt = (
        "Write a complete, compelling Hindi educational documentary narration about ONLY Article 2 "
        "of the Constitution of India. Article 2 concerns admission or establishment of new States; "
        "do not confuse it with Article 3's alteration of existing State areas, boundaries or names. "
        "Explain the actual constitutional text, plain meaning, Parliament's law-making role, Article 3 "
        "and Article 4 relationship, practical implications, limits and common misconceptions. "
        "Use a strong opening, coherent story arc and clear conclusion. Be accurate, balanced and accessible. "
        "Do not claim that Article 2 alone governs every state reorganisation. Do not invent examples, "
        "case law or historical facts. Hindi narration must be natural and detailed, approximately 5–7 minutes. "
        "Return JSON with article_number='2', title, topic, learning_objective, editorial_intent, "
        "narration, caption, hashtags, source_urls, evidence_passages, key_takeaways. "
        "Evidence passages should cite the supplied official source URL; exact_quote must be the exact "
        "operative text only if copied verbatim.\nRESEARCH:\n"
        + json.dumps(research, ensure_ascii=False)
    )
    cached = base.load_checkpoint("constitution_article_2_gemini_script")
    if isinstance(cached, dict) and str(cached.get("article_number")) == "2" and len(str(cached.get("narration") or "")) >= 1200:
        log("SCRIPT_CHECKPOINT_REUSED", article="2")
        return cached
    script, model = base._generate_json(prompt, "ARTICLE2_GEMINI_HINDI_SCRIPT", task="script")
    if not isinstance(script, dict) or str(script.get("article_number")) != "2":
        raise RuntimeError("Gemini script did not identify Article 2 explicitly.")
    if len(str(script.get("narration") or "").strip()) < 1200:
        raise RuntimeError("Article 2 narration is too short or missing; refusing to render an incomplete script.")
    script.update({"article_number":"2", "episode_id":"constitution-article-2",
                   "part_number":1, "article_complete":True, "writer_model":model})
    save("article2_script_draft.json", script)
    base.save_checkpoint("constitution_article_2_gemini_script", script)
    log("SCRIPT_COMPLETE", model=model, narration_chars=len(script["narration"]))
    return script

def review_script(script, research):
    prompt = (
        "Independently fact-check this Hindi narration about Indian Constitution Article 2. "
        "Review meaning in context, not exact wording. Verify every material claim against the supplied "
        "official text and research. Check especially Article 2 versus Article 3, Article 4, Parliament's "
        "role, scope, dates, actors, negation and legal effect. Identify unsupported or misleading claims. "
        "Return JSON: approved (boolean), issues (array), unsupported_claims (array), corrections_required "
        "(array), article_number='2', concise_verdict. Do not invent citations.\nRESEARCH:\n"
        + json.dumps(research, ensure_ascii=False) + "\nSCRIPT:\n" + json.dumps(script, ensure_ascii=False)
    )
    cached = base.load_checkpoint("constitution_article_2_gemini_qa")
    if isinstance(cached, dict) and str(cached.get("article_number") or "2") == "2" and isinstance(cached.get("approved"), bool):
        qa = cached
        model = str(cached.get("review_model") or "checkpoint")
        log("QA_CHECKPOINT_REUSED", article="2")
    else:
        qa, model = base._generate_json(prompt, "ARTICLE2_GEMINI_FACT_REVIEW", task="qa")
    qa["review_model"] = model
    if str(qa.get("article_number") or "2") != "2":
        raise RuntimeError("QA response reviewed a different Article.")
    qa["approved"] = qa.get("approved") is True and not qa.get("unsupported_claims")
    script["final_qa"] = qa
    script["review_status"] = "approved" if qa["approved"] else "needs_review"
    save("article2_fact_review.json", qa)
    save("article2_script_for_render.json", script)
    base.save_checkpoint("constitution_article_2_gemini_qa", qa)
    log("FACT_REVIEW_COMPLETE", model=model, approved=qa["approved"], issues=len(qa.get("issues", [])))
    return script

def build_visual_plan(script):
    sentences = [x.strip() for x in re.split(r"(?<=[।!?])\s+", script["narration"]) if x.strip()]
    groups = [sentences[i::3] for i in range(3)]
    scenes = []
    for i, group in enumerate(groups, 1):
        scenes.append({"scene_no":i, "visual_description":"Official Constitution of India Article 2 source page",
          "shots":[{"shot_id":f"{i:02d}A", "asset_type":"image",
            "search_queries":["Official Government of India Constitution Article 2 source page"],
            "fallback_queries":[SOURCE_URL], "script_text":" ".join(group),
            "visual_description":"Authentic official Constitution page, Article 2", "duration_seconds":8,
            "motion":["slow_zoom_in","pan_left_to_right","slow_zoom_out"][i-1], "overlay_text":""}]})
    return {"scenes":scenes,"media_policy":"official source page images only; no generated or stock media"}

def normalize_numbers(text):
    text = str(text).translate(str.maketrans("०१२३४५६७८९","0123456789"))
    words = ["शून्य","एक","दो","तीन","चार","पाँच","छह","सात","आठ","नौ","दस","ग्यारह","बारह","तेरह","चौदह","पंद्रह","सोलह","सत्रह","अठारह","उन्नीस","बीस","इक्कीस","बाईस","तेईस","चौबीस","पच्चीस","छब्बीस","सत्ताईस","अट्ठाईस","उनतीस","तीस","इकतीस","बत्तीस","तैंतीस","चौंतीस","पैंतीस","छत्तीस","सैंतीस","अड़तीस","उनतालीस","चालीस","इकतालीस","बयालीस","तैंतालीस","चवालीस","पैंतालीस","छियालीस","सैंतालीस","अड़तालीस","उनचास","पचास","इक्यावन","बावन","तिरपन","चौवन","पचपन","छप्पन","सत्तावन","अट्ठावन","उनसठ","साठ","इकसठ","बासठ","तिरसठ","चौंसठ","पैंसठ","छियासठ","सड़सठ","अड़सठ","उनहत्तर","सत्तर","इकहत्तर","बहत्तर","तिहत्तर","चौहत्तर","पचहत्तर","छिहत्तर","सतहत्तर","अठहत्तर","उन्नासी","अस्सी","इक्यासी","बयासी","तिरासी","चौरासी","पचासी","छियासी","सत्तासी","अट्ठासी","नवासी","नब्बे","इक्यानवे","बानवे","तिरानवे","चौरानवे","पचानवे","छियानवे","सत्तानवे","अट्ठानवे","निन्यानवे"]
    def number(n):
        n=int(n)
        if n<100: return words[n]
        if n<1000:
            a,b=divmod(n,100); return number(a)+" सौ"+((" "+number(b)) if b else "")
        if n<10000:
            a,b=divmod(n,1000); return number(a)+" हज़ार"+((" "+number(b)) if b else "")
        return str(n)
    def year(n):
        n=int(n)
        if 1000<=n<2000:
            a,b=divmod(n,100); return number(a)+" सौ"+((" "+number(b)) if b else "")
        if 2000<=n<2100:
            b=n-2000; return "दो हज़ार"+((" "+number(b)) if b else "")
        return number(n)
    text = re.sub(r"(?<!\d)(\d{1,2})\s+(जनवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|अक्टूबर|नवंबर|दिसंबर)\s+(\d{4})(?!\d)",lambda m:number(m.group(1))+" "+m.group(2)+" "+year(m.group(3)),text)
    text = re.sub(r"(?<!\d)(\d{4})(?!\d)",lambda m:year(m.group(1)) if 1000<=int(m.group(1))<=2099 else m.group(1),text)
    return re.sub(r"(?<!\w)(\d+)(?!\w)",lambda m:number(m.group(1)) if int(m.group(1))<10000 else m.group(1),text)

async def make_voice(text, target):
    spoken = normalize_numbers(text)
    chunks, current = [], ""
    for sentence in re.split(r"(?<=[।!?])\s+", spoken):
        if not sentence.strip(): continue
        if current and len(current)+len(sentence)>1100:
            chunks.append(current); current=sentence
        else: current=(current+" "+sentence).strip()
    if current: chunks.append(current)
    files=[]
    digest = hashlib.sha256(spoken.encode("utf-8")).hexdigest()[:14]
    chunk_dir=OUT/("article2_tts_chunks_"+digest); chunk_dir.mkdir(parents=True,exist_ok=True)
    for i,chunk in enumerate(chunks,1):
        path=chunk_dir/f"chunk_{i:03d}.mp3"
        if not path.is_file() or path.stat().st_size<1000:
            last=None
            for attempt in range(1,4):
                try:
                    await asyncio.wait_for(edge_tts.Communicate(chunk,VOICE,rate="+20%",pitch="-2Hz").save(str(path)),timeout=120)
                    if path.stat().st_size<1000: raise RuntimeError("Empty Edge TTS chunk")
                    last=None; break
                except Exception as exc:
                    last=exc
                    if path.exists(): path.unlink()
                    if attempt<3: await asyncio.sleep(8*attempt)
            if last: raise RuntimeError(f"Edge TTS failed on chunk {i}/{len(chunks)}") from last
        files.append(path); log("TTS_CHUNK_DONE",chunk=i,total=len(chunks))
    concat=chunk_dir/"concat.txt"
    concat.write_text("".join(f"file '{p.resolve()}'\n" for p in files),encoding="utf-8")
    tmp=target.with_name(target.stem+".tmp.mp3")
    subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(concat),"-c","copy",str(tmp)],check=True)
    tmp.replace(target)
    save("article2_voice_manifest.json",{"provider":"Microsoft Edge TTS","voice":VOICE,"rate":"1.2x",
      "spoken_text":spoken,"chunks":len(files),"file":str(target.relative_to(ROOT))})

def portrait(video):
    temp=video.with_name("article2_portrait.tmp.mp4")
    cmd=["ffmpeg","-y","-i",str(video),"-filter_complex",
      "[0:v]split=2[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:12[blur];[fg]scale=1080:1920:force_original_aspect_ratio=decrease[front];[blur][front]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30[v]",
      "-map","[v]","-map","0:a?","-c:v","libx264","-preset","veryfast","-crf","21","-c:a","aac","-b:a","192k","-movflags","+faststart",str(temp)]
    subprocess.run(cmd,check=True)
    probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries","stream=codec_type,width,height","-of","json",str(temp)],text=True))
    stream=next(x for x in probe["streams"] if x["codec_type"]=="video")
    if (stream.get("width"),stream.get("height"))!=(1080,1920): raise RuntimeError("Article 2 video is not 1080x1920.")
    temp.replace(video); return video

def run():
    OUT.mkdir(parents=True,exist_ok=True)
    log("WORKER_START",article=ARTICLE,mode="Gemini-only; no Exa; no Kaggle")
    source=acquire_official_source()
    research=generate_research(source)
    script=review_script(generate_script(research),research)
    plan=build_visual_plan(script); script["visual_plan"]=plan
    save("article2_visual_plan.json",plan)
    audio=OUT/"article2_hindi_voice.mp3"
    asyncio.run(make_voice(script["narration"],audio))
    video=portrait(base.render(script,source["media"],audio))
    save("article2_worker_result.json",{"status":"rendered","article":"2","episode_id":script["episode_id"],
      "video":str(video.relative_to(ROOT)),"dimensions":"1080x1920","qa_approved":script["final_qa"]["approved"],
      "published":False,"source_url":SOURCE_URL,"voice":VOICE,"ai_research_model":research.get("model_used"),
      "writer_model":script.get("writer_model"),"review_model":script["final_qa"].get("review_model")})
    log("VIDEO_RENDERED",video=str(video),qa_approved=script["final_qa"]["approved"],bytes=video.stat().st_size)

if __name__=="__main__":
    try: run()
    except Exception as exc:
        OUT.mkdir(parents=True,exist_ok=True)
        (OUT/"article2_worker_failure.txt").write_text(type(exc).__name__+": "+str(exc),encoding="utf-8")
        log("FAILED",error=type(exc).__name__,detail=str(exc)[:600])
        raise
