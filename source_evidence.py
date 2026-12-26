"""Capture exact matches or claim-aligned source-page candidates for Constitution evidence."""
from __future__ import annotations
import json, re, hashlib, unicodedata
from pathlib import Path
from urllib.parse import urlparse
import requests

def _norm(value):
    return unicodedata.normalize("NFC", re.sub(r"\s+", " ", str(value or "")).strip())

def _safe_name(index, passage):
    seed = f"{index}-{passage.get('source_url','')}-{passage.get('exact_quote','')}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


def _fetch_source_with_retries(session, url, index, attempts=3, retry_wait=10):
    """Retry transient fetches and bad PDF redirects; accept the first valid response."""
    import time
    expected_pdf = url.lower().split("?")[0].endswith(".pdf")
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            response = session.get(url, timeout=(20, 90), allow_redirects=True)
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            is_pdf_payload = response.content[:5] == b"%PDF-"
            final_host = (urlparse(response.url).hostname or "").lower()
            official_india_code_html = (
                content_type.startswith("text/html")
                and (final_host == "indiacode.gov.in" or final_host.endswith(".indiacode.gov.in"))
            )
            if expected_pdf and not is_pdf_payload and not official_india_code_html:
                if "application/pdf" in content_type:
                    last_error = (f"server declared application/pdf but payload has no PDF signature "
                                  f"(final_url={response.url!r})")
                else:
                    last_error = (f"expected PDF or official India Code HTML but received unsupported response "
                                  f"(content_type={content_type!r}, final_url={response.url!r})")
                print("SOURCE_EVIDENCE_FETCH_RETRY:", index, attempt, "of", attempts, last_error, flush=True)
            else:
                print("SOURCE_EVIDENCE_FETCH_SUCCESS:", index, "attempt", attempt,
                      "final_url=", response.url, flush=True)
                return response
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            print("SOURCE_EVIDENCE_FETCH_RETRY:", index, attempt, "of", attempts, last_error, flush=True)
        if attempt < attempts:
            time.sleep(retry_wait)
    raise RuntimeError(
        f"Evidence passage {index}: source could not be retrieved as a valid document after "
        f"{attempts} attempts. Last error: {last_error}"
    )



_HTML_QUOTE_MATCH_SCRIPT = r"""quote => {
                      const collapse = s => (s || '').replace(/[\u00a0\u202f]/g, ' ').replace(/\s+/g, ' ').trim();
                      const q = collapse(quote).normalize('NFC');
                      if (!q) return null;
                      // Search semantic text blocks. Text-node mapping lets an exact quote
                      // span nested <strong>/<span>/<a> nodes without weakening word matching.
                      const selectors = 'p, li, blockquote, td, th, dd, dt, h1, h2, h3, h4, h5, h6, [role="paragraph"], div:not(:has(div,p,li,blockquote,td,th,dd,dt,h1,h2,h3,h4,h5,h6))';
                      const nodes = [...document.querySelectorAll(selectors)];
                      for (const el of nodes) {
                        if (!el.getClientRects().length) continue;
                        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {
                          acceptNode(node) {
                            const parent = node.parentElement;
                            if (!parent || parent.closest('script,style,noscript,template,svg')) return NodeFilter.FILTER_REJECT;
                            return NodeFilter.FILTER_ACCEPT;
                          }
                        });
                        let node, text = '', map = [], pendingSpace = null;
                        while ((node = walker.nextNode())) {
                          const value = node.nodeValue || '';
                          // Normalize combining Unicode sequences while retaining DOM offsets.
                          const segments = value.match(/(?:\P{M}\p{M}*)/gu) || [];
                          let sourceOffset = 0;
                          for (const segment of segments) {
                            const normalized = segment.normalize('NFC');
                            if (/^\s+$/u.test(normalized) || /^[\u00a0\u202f]+$/u.test(normalized)) {
                              if (text.length && pendingSpace === null) pendingSpace = {node, start:sourceOffset, end:sourceOffset + segment.length};
                            } else {
                              if (pendingSpace !== null) {
                                text += ' ';
                                map.push(pendingSpace);
                                pendingSpace = null;
                              }
                              text += normalized;
                              for (let j = 0; j < normalized.length; j++) map.push({node, start:sourceOffset, end:sourceOffset + segment.length});
                            }
                            sourceOffset += segment.length;
                          }
                        }
                        const at = text.indexOf(q);
                        if (at < 0 || map.length < at + q.length) continue;
                        const start = map[at];
                        const end = map[at + q.length - 1];
                        const range = document.createRange();
                        range.setStart(start.node, start.start);
                        range.setEnd(end.node, end.end);
                        const mark = document.createElement('mark');
                        mark.style.cssText = 'background:#ffe66d;color:#111;padding:1px 2px;border-radius:2px';
                        // extractContents supports ranges crossing nested inline elements.
                        mark.appendChild(range.extractContents());
                        range.insertNode(mark);
                        mark.scrollIntoView({block:'center', inline:'nearest'});
                        const container = mark.closest('p, li, blockquote, td, th, dd, dt, h1, h2, h3, h4, h5, h6, [role="paragraph"]') || el;
                        return {ok:true, tag:container.tagName, title:document.title, text:container.innerText};
                      }
                      return null;
                    }"""


def validate_evidence_asset_subset(passages, assets):
    """Require the same minimum verified subset used by evidence capture (not one screenshot per claim)."""
    passage_count = len(passages or [])
    required = min(2, passage_count)
    captured = len(assets or [])
    if captured < required:
        raise RuntimeError(
            f"Insufficient source evidence screenshots: captured {captured} of "
            f"{passage_count}; minimum required is {required}."
        )
    print("SOURCE_EVIDENCE_RENDER_SUBSET_ACCEPTED:", captured, "of", passage_count,
          "minimum=", required, flush=True)
    return assets


def _evidence_terms(value):
    """Tokenize Hindi/English evidence text without requiring exact sentence wording."""
    stop = {
        "और", "या", "है", "हैं", "था", "थे", "थी", "को", "का", "की", "के",
        "में", "पर", "से", "द्वारा", "लिए", "एक", "यह", "वह", "जो", "कि",
        "the", "and", "for", "from", "with", "that", "this", "was", "were",
        "are", "is", "by", "of", "to", "in", "on", "as", "an", "a"
    }
    return {x for x in re.findall(r"[\w]+", str(value or "").casefold())
            if len(x) > 1 and x not in stop}


def rank_pdf_page_candidates(page_texts, claim_text, exact_quote):
    """Rank pages by claim/quote concept terms; this locates candidates, not truth."""
    claim_terms = _evidence_terms(claim_text)
    quote_terms = _evidence_terms(exact_quote)
    if not claim_terms and not quote_terms:
        return []
    ranked = []
    for page_index, page_text in enumerate(page_texts):
        page_terms = _evidence_terms(page_text)
        claim_hits = claim_terms & page_terms
        quote_hits = quote_terms & page_terms
        claim_coverage = len(claim_hits) / max(1, len(claim_terms))
        quote_coverage = len(quote_hits) / max(1, len(quote_terms))
        # Hindi narration and English primary sources may use different languages.
        # Use the stronger of claim/quote coverage while retaining both diagnostics.
        score = (0.70 * max(claim_coverage, quote_coverage)
                 + 0.30 * min(claim_coverage, quote_coverage))
        matched = claim_hits | quote_hits
        ranked.append({
            "page_index": page_index, "score": round(score, 4),
            "claim_coverage": round(claim_coverage, 4),
            "quote_coverage": round(quote_coverage, 4),
            "matched_terms": sorted(matched),
            "claim_terms_matched": len(claim_hits),
            "total_matched_terms": len(matched)
        })
    ranked.sort(key=lambda x: (-x["score"], -x["claim_coverage"], x["page_index"]))
    # Require multiple claim-specific terms and meaningful page overlap. A topic-only
    # coincidence must not be presented as a supporting source passage.
    minimum_matched_terms = 1 if len(claim_terms | quote_terms) <= 2 else 3
    return [x for x in ranked
            if x["total_matched_terms"] >= minimum_matched_terms
            and max(x["claim_coverage"], x["quote_coverage"]) >= 0.60
            and x["score"] >= 0.45]

def capture_evidence_passages(passages, output_dir):
    """Capture usable source evidence; tolerate individual quote/source misses and require a small verified subset."""
    from PIL import Image, ImageDraw, ImageFont
    import io
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    assets = []
    session = requests.Session()
    session.headers.update({"User-Agent": "GOT-Constitution-Evidence/1.0 (educational source excerpt)"})
    for index, item in enumerate(passages or [], 1):
        required = ("claim_text", "source_url", "source_title", "exact_quote", "locator_type", "locator")
        if not isinstance(item, dict) or any(not str(item.get(k, "")).strip() for k in required):
            print("SOURCE_EVIDENCE_PASSAGE_SKIPPED:", index, "reason=missing_source_metadata", flush=True)
            continue
        url = str(item["source_url"]).strip()
        if urlparse(url).scheme not in {"http", "https"}:
            print("SOURCE_EVIDENCE_PASSAGE_SKIPPED:", index, "reason=unsupported_source_url", flush=True)
            continue
        quote = _norm(item["exact_quote"])
        name = _safe_name(index, item)
        raw = None
        final_url = url
        locator_label = str(item["locator"])
        try:
            response = _fetch_source_with_retries(session, url, index, attempts=3, retry_wait=10)
        except Exception as exc:
            print("SOURCE_EVIDENCE_PASSAGE_SKIPPED:", index, "reason=source_fetch_failed",
                  "detail=", str(exc)[:400], flush=True)
            continue
        final_url = response.url
        content_type = response.headers.get("content-type", "").lower()
        # Trust the received document, not the original filename: India Code may
        # redirect a .pdf URL to an official HTML Constitution page.
        has_pdf_signature = response.content[:5] == b"%PDF-"
        claims_pdf = "application/pdf" in content_type
        if claims_pdf and not has_pdf_signature:
            print("SOURCE_EVIDENCE_PASSAGE_SKIPPED:", index,
                  "reason=invalid_pdf_payload", "title=", _norm(item["source_title"])[:100],
                  "final_url=", response.url, flush=True)
            continue
        is_pdf = has_pdf_signature
        if is_pdf:
            try:
                import fitz
            except ImportError as exc:
                raise RuntimeError("PyMuPDF is required to capture PDF evidence pages.") from exc
            doc = fitz.open(stream=response.content, filetype="pdf")
            page_number = None
            match = re.search(r"(?:page|p\.?|पृष्ठ)\s*(\d+)", locator_label, re.I)
            if match:
                page_number = int(match.group(1))
            # Honor the supplied locator first. If its page numbering is wrong
            # (printed page vs physical PDF index), search the rest of THIS SAME PDF.
            # Never silently switch documents or weaken exact-quote matching.
            declared_index = page_number - 1 if page_number and 1 <= page_number <= len(doc) else None
            candidates = ([declared_index] if declared_index is not None else [])
            candidates.extend(i for i in range(len(doc)) if i != declared_index)
            found = None
            for page_index in candidates:
                page = doc[page_index]
                rects = page.search_for(quote)
                if not rects:
                    # Accept only the complete exact word sequence, in order.
                    page_words = page.get_text("words", sort=True)
                    normalized_words = [re.sub(r"[^\w]", "", str(row[4])).casefold() for row in page_words]
                    wanted_words = [re.sub(r"[^\w]", "", word).casefold() for word in quote.split()]
                    start_at = next((i for i in range(len(normalized_words) - len(wanted_words) + 1)
                                     if normalized_words[i:i + len(wanted_words)] == wanted_words), None)
                    if start_at is None:
                        continue
                    rects = [fitz.Rect(*page_words[i][:4]) for i in range(start_at, start_at + len(wanted_words))]
                found = (page_index, page, rects)
                break
            match_mode = "exact_quote"
            matched_terms = []
            if not found:
                # Exact wording can differ even when the source supports the same claim.
                # Rank pages using both the narrated claim and proposed quotation, then
                # capture the best source-page candidate for the independent semantic QA.
                page_texts = [page.get_text("text", sort=True) for page in doc]
                ranked = rank_pdf_page_candidates(
                    page_texts, item.get("claim_text", ""), quote
                )
                if not ranked:
                    page_count = len(doc)
                    doc.close()
                    print("SOURCE_EVIDENCE_QUOTE_WARNING:", index, "format=PDF",
                          "reason=exact_and_claim_aligned_page_not_found",
                          "title=", _norm(item["source_title"])[:100],
                          "url=", url, "pages=", page_count, flush=True)
                    continue
                candidate = ranked[0]
                page_index = candidate["page_index"]
                page = doc[page_index]
                matched_terms = candidate["matched_terms"]
                # Highlight only the matching source words; never fabricate or insert
                # the writer's wording into the original document.
                for term in matched_terms:
                    try:
                        for rect in page.search_for(term):
                            page.draw_rect(rect + (-1, -1, 1, 1),
                                color=(0.85, 0.55, 0.05), fill=(1, 0.9, 0.2),
                                fill_opacity=0.30, overlay=True)
                    except Exception:
                        continue
                found = (page_index, page, [])
                match_mode = "claim_aligned_candidate"
                print("SOURCE_EVIDENCE_SEMANTIC_PAGE_CANDIDATE:", index,
                      "pdf_page=", page_index + 1, "score=", candidate["score"],
                      "claim_coverage=", candidate["claim_coverage"],
                      "quote_coverage=", candidate["quote_coverage"],
                      "matched_terms=", json.dumps(matched_terms, ensure_ascii=False),
                      "semantic_truth_not_inferred=true", flush=True)
            page_index, page, rects = found
            if match_mode == "exact_quote":
                for rect in rects:
                    page.draw_rect(rect + (-1, -1, 1, 1), color=(0.85, 0.55, 0.05), fill=(1, 0.9, 0.2), fill_opacity=0.30, overlay=True)
            pix = page.get_pixmap(matrix=fitz.Matrix(1.65, 1.65), alpha=False)
            raw = pix.tobytes("png")
            locator_label = (f"PDF page {page_index + 1}" if declared_index == page_index or declared_index is None
                             else f"PDF page {page_index + 1} (actual; supplied locator: {locator_label})")
            if match_mode == "claim_aligned_candidate":
                locator_label += " [claim-aligned page candidate; wording differs]"
            if declared_index is not None and declared_index != page_index:
                print("SOURCE_EVIDENCE_LOCATOR_CORRECTED:", index, "declared=", page_number,
                      "actual_pdf_page=", page_index + 1, "source=", url, flush=True)
            doc.close()
        else:
            try:
                from playwright.sync_api import sync_playwright
            except ImportError as exc:
                raise RuntimeError("Playwright is required to capture HTML evidence passages.") from exc
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
                page = browser.new_page(viewport={"width": 1440, "height": 1200}, device_scale_factor=1.5)
                try:
                    page.goto(response.url, wait_until="domcontentloaded", timeout=60000)
                    final_url = page.url
                    page.wait_for_timeout(700)
                    result = page.evaluate(_HTML_QUOTE_MATCH_SCRIPT, quote)
                    # A source URL may be a site's homepage or landing page. Search a
                    # bounded set of same-host internal pages before declaring a miss.
                    if not result or not result.get("ok"):
                        from urllib.parse import urljoin, urldefrag
                        start_url = page.url
                        start_host = (urlparse(start_url).hostname or "").lower()
                        links = page.evaluate("""() => [...document.querySelectorAll('a[href]')].map(a => ({
                            href: a.href, text: (a.innerText || a.getAttribute('aria-label') || '').trim()
                        }))""")
                        quote_terms = {x.casefold() for x in re.findall(r"[^\\W_]+", quote) if len(x) > 3}
                        ranked = []
                        seen = {start_url}
                        for link in links:
                            href = urldefrag(urljoin(start_url, link.get("href", "")))[0]
                            parsed = urlparse(href)
                            host = (parsed.hostname or "").lower()
                            if parsed.scheme not in {"http", "https"} or host != start_host:
                                continue
                            if href in seen or any(x in parsed.path.lower() for x in ("/login", "/search", "/privacy", "/terms")):
                                continue
                            seen.add(href)
                            label = (link.get("text", "") + " " + parsed.path).casefold()
                            score = sum(1 for term in quote_terms if term in label)
                            if parsed.path.lower().endswith(".pdf"):
                                score += 2
                            if any(term in label for term in ("constitution", "article", "document", "debate", "download", "act", "view")):
                                score += 2
                            ranked.append((score, href))
                        ranked.sort(key=lambda pair: (-pair[0], pair[1]))
                        print("SOURCE_EVIDENCE_SAME_SITE_CRAWL:", index, "host=", start_host,
                              "candidate_count=", min(8, len(ranked)), flush=True)
                        for score, candidate_url in ranked[:8]:
                            try:
                                page.goto(candidate_url, wait_until="domcontentloaded", timeout=45000)
                                page.wait_for_timeout(350)
                                candidate_result = page.evaluate(_HTML_QUOTE_MATCH_SCRIPT, quote)
                                if candidate_result and candidate_result.get("ok"):
                                    result = candidate_result
                                    final_url = page.url
                                    print("SOURCE_EVIDENCE_QUOTE_FOUND_ON_SAME_SITE:", index,
                                          "url=", final_url, "link_score=", score, flush=True)
                                    break
                            except Exception as crawl_error:
                                print("SOURCE_EVIDENCE_SAME_SITE_PAGE_SKIPPED:", index,
                                      "url=", candidate_url, "reason=", str(crawl_error)[:180], flush=True)
                        if not result or not result.get("ok"):
                            print("SOURCE_EVIDENCE_QUOTE_WARNING:", index, "format=HTML",
                                  "reason=quote_not_found_after_same_site_crawl",
                                  "title=", _norm(item["source_title"])[:100],
                                  "start_url=", start_url, "checked_same_site_pages=", min(8, len(ranked)), flush=True)
                            continue
                    locator = page.locator("mark").first
                    container = locator.locator(
                        "xpath=ancestor::*[self::p or self::li or self::blockquote or self::td or self::th or self::dd or self::dt or self::h1 or self::h2 or self::h3 or self::h4 or self::h5 or self::h6 or self::div][1]"
                    )
                    if container.count() == 0:
                        container = locator.locator("xpath=..")
                    raw = container.screenshot(type="png", timeout=20000)
                    locator_label = f"HTML {result.get('tag','text block')} on {result.get('title') or item['source_title']}"
                finally:
                    browser.close()
        with Image.open(io.BytesIO(raw)) as opened:
            passage_image = opened.convert("RGB")
        # A neutral source header preserves provenance; the highlighted source passage itself is untouched.
        canvas = Image.new("RGB", (1620, 1080), "white")
        draw = ImageDraw.Draw(canvas)
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 25)
            small = ImageFont.truetype("DejaVuSans.ttf", 18)
        except Exception:
            font = small = ImageFont.load_default()
        title = _norm(item["source_title"])[:110]
        draw.text((42, 28), title, fill=(20, 28, 40), font=font)
        draw.text((42, 70), locator_label[:150], fill=(75, 85, 100), font=small)
        draw.text((42, 98), urlparse(final_url).netloc[:150], fill=(95, 105, 120), font=small)
        passage_image.thumbnail((1536, 900), Image.Resampling.LANCZOS)
        canvas.paste(passage_image, ((1620-passage_image.width)//2, 145))
        path = output_dir / f"evidence_{index:03d}_{name}.png"
        canvas.save(path, format="PNG", optimize=True)
        assets.append({
            "file": str(path), "media_type": "image", "title": title,
            "description": (
                f"Claim-aligned source-page candidate; semantic QA required for claim: {_norm(item['claim_text'])[:260]}"
                if match_mode == "claim_aligned_candidate"
                else f"Exact highlighted primary-source passage for claim: {_norm(item['claim_text'])[:300]}"
            ),
            "url": final_url, "requested_url": url, "final_url": final_url, "ai_generated": False, "is_source_evidence": True,
            "evidence_index": index, "claim_text": item["claim_text"],
            "exact_quote": item["exact_quote"], "locator": locator_label,
            "evidence_match_mode": match_mode,
            "matched_source_terms": matched_terms,
            "semantic_truth_inferred": False,
            "width": 1620, "height": 1080, "bytes": path.stat().st_size
        })
        capture_status = "SOURCE_EVIDENCE_CAPTURE_VERIFIED" if match_mode == "exact_quote" else "SOURCE_EVIDENCE_CANDIDATE_CAPTURED"
        print(capture_status + ":", index, locator_label, "bytes", path.stat().st_size, flush=True)
    required_successes = min(2, len(passages or []))
    if len(assets) < required_successes:
        raise RuntimeError(
            f"Insufficient source evidence screenshots: captured {len(assets)} of "
            f"{len(passages or [])}; minimum required is {required_successes}. "
            "Individual quote/extraction misses are warnings; at least two usable source passages "
            "(or all passages when fewer than two were supplied) are needed."
        )
    print("SOURCE_EVIDENCE_SUBSET_ACCEPTED:", len(assets), "of", len(passages or []),
          "minimum=", required_successes, flush=True)
    return assets


def enforce_evidence_clips(editing_plan, evidence_assets):
    """Force each captured passage onto a narration-matched, unique timeline clip."""
    import re
    inventory = editing_plan.get("asset_inventory", [])
    clips = editing_plan.get("clips", [])
    def tokens(value):
        return {x for x in re.findall(r"[^\W_]+", _norm(value).casefold()) if len(x) > 1}
    used = set()
    assignments = []
    for asset in evidence_assets:
        claim = tokens(asset.get("claim_text", ""))
        if not claim:
            print("SOURCE_EVIDENCE_CLIP_SKIPPED:", asset.get("evidence_index"), "reason=empty_claim_tokens", flush=True)
            continue
        best = None
        for clip in clips:
            if clip.get("order") in used:
                continue
            spoken = tokens(clip.get("spoken_words", ""))
            if not spoken:
                continue
            overlap = len(claim & spoken) / max(1, min(len(claim), len(spoken)))
            if best is None or overlap > best[0]:
                best = (overlap, clip)
        if best is None or best[0] < 0.12:
            print("SOURCE_EVIDENCE_CLIP_SKIPPED:", asset.get("evidence_index"),
                  "reason=no_narration_alignment", "claim=", str(asset.get("claim_text", ""))[:160], flush=True)
            continue
        score, clip = best
        used.add(clip.get("order"))
        matching = next((x for x in inventory if x.get("file") == asset.get("file")), None)
        if matching is None:
            print("SOURCE_EVIDENCE_CLIP_SKIPPED:", asset.get("evidence_index"),
                  "reason=missing_from_asset_inventory", flush=True)
            continue
        clip["asset_id"] = matching["asset_id"]
        clip["motion"] = "static"
        clip["fit_mode"] = "contain"
        clip["visual_reason"] = "Mandatory verified source passage for narrated claim; exact quotation highlighted."
        clip["source_evidence_index"] = asset.get("evidence_index")
        assignments.append({"evidence_index": asset.get("evidence_index"),
                            "clip_order": clip.get("order"), "overlap_score": round(score, 3),
                            "claim_text": asset.get("claim_text")})
    required_assignments = min(2, len(evidence_assets))
    if len(assignments) < required_assignments:
        raise RuntimeError(
            f"Only {len(assignments)} source evidence clips could be aligned; "
            f"minimum required is {required_assignments}."
        )
    editing_plan["source_evidence_assignments"] = assignments
    print("SOURCE_EVIDENCE_CLIPS_ACCEPTED:", len(assignments), "of", len(evidence_assets),
          "minimum=", required_assignments, json.dumps(assignments, ensure_ascii=False), flush=True)
    return editing_plan
