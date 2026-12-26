"""Browser-assisted retrieval of source text from Exa-discovered URLs.

Exa discovers candidate pages; this module opens only those URLs, extracts their
actual HTML/PDF text, and records retrieval status. It does not certify legal
authority. Gemini and the legal QA stage must classify and verify each source.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import time
from urllib.parse import urlparse

import requests


MAX_TEXT = 18000
TIMEOUT_MS = 25000
JINA_READER_PREFIX = "https://r.jina.ai/"
JINA_MIN_INTERVAL_SECONDS = 3.1
_last_jina_request_at = 0.0


def _jina_reader_text(url: str) -> str:
    """Read a previously discovered public URL as Markdown through Jina Reader."""
    global _last_jina_request_at
    if not _public_http_url(url):
        raise ValueError("Jina Reader URL rejected by public-URL safety policy.")
    wait = JINA_MIN_INTERVAL_SECONDS - (time.monotonic() - _last_jina_request_at)
    if wait > 0:
        time.sleep(wait)
    endpoint = JINA_READER_PREFIX + url
    last_error = None
    for attempt in range(1, 4):
        try:
            response = requests.get(
                endpoint,
                headers={"Accept": "text/plain", "X-Return-Format": "markdown",
                         "User-Agent": "GOT-Constitution-Research/1.0"},
                timeout=(12, 45),
            )
            _last_jina_request_at = time.monotonic()
            if response.status_code == 429:
                try:
                    delay = min(30.0, max(3.1, float(response.headers.get("Retry-After", ""))))
                except (TypeError, ValueError):
                    delay = 10.0
                if attempt < 3:
                    time.sleep(delay)
                    continue
            response.raise_for_status()
            text = re.sub(r"\x00", "", response.text or "").strip()
            if not text:
                raise RuntimeError("Jina Reader returned an empty page.")
            return text[:MAX_TEXT]
        except Exception as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(3.1 * attempt)
    raise RuntimeError("Jina Reader failed after three attempts.") from last_error


def _public_http_url(value: str) -> bool:
    try:
        parsed = urlparse(str(value or ""))
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return False
        if parsed.username or parsed.password:
            return False
        if parsed.port not in (None, 80, 443):
            return False
        host = parsed.hostname.lower().rstrip(".")
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            return False
        addresses = {item[4][0] for item in socket.getaddrinfo(host, None)}
        return bool(addresses) and all(ipaddress.ip_address(addr).is_global for addr in addresses)
    except Exception:
        return False


def _classify_source(url: str, title: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    label = (title or "").lower()
    if any(x in host for x in ("sci.gov.in", "main.sci.gov.in", "highcourt", "hcservices")):
        return "judicial_primary_candidate"
    if any(x in host for x in ("legislative.gov.in", "indiacode.nic.in", "egazette.nic.in", "egazette.gov.in", "sansad.in", "loksabha.nic.in", "rajyasabha.nic.in")):
        return "government_primary_candidate"
    if host == "wikipedia.org" or host.endswith(".wikipedia.org"):
        return "encyclopedia_secondary_candidate"
    if any(x in host for x in ("livelaw.in", "barandbench.com", "lawbeat.in", "verdictum.in")):
        return "legal_news_secondary"
    if any(x in host for x in (".edu", "ac.in")) or any(x in label for x in ("journal", "research paper", "law review")):
        return "academic_secondary_candidate"
    return "other_secondary_or_unclassified"


def extract_source_texts(results):
    """Enrich Exa results with actual browser/PDF text; never trust model-supplied URLs."""
    from playwright.sync_api import sync_playwright
    import fitz

    session = requests.Session()
    session.headers.update({"User-Agent": "GOT-Constitution-Research/1.0 (educational research)"})
    enriched = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        context = browser.new_context(java_script_enabled=True)
        page = context.new_page()
        page.set_default_navigation_timeout(TIMEOUT_MS)

        def guard(route):
            request = route.request
            if request.resource_type in {"image", "media", "font"}:
                route.abort("blockedbyclient")
                return
            target = request.url
            if _public_http_url(target):
                route.continue_()
            else:
                route.abort("blockedbyclient")

        page.route("**/*", guard)
        try:
            for original in results or []:
                item = dict(original)
                url = str(item.get("url") or "").strip()
                item["source_type"] = _classify_source(url, str(item.get("title") or ""))
                item["browser_text"] = ""
                item["browser_status"] = "not_attempted"
                if not _public_http_url(url):
                    item["browser_status"] = "blocked_unsafe_url"
                    enriched.append(item)
                    continue
                try:
                    response = session.get(url, timeout=(12, 25), allow_redirects=False)
                    redirects = 0
                    while response.is_redirect and redirects < 5:
                        target = response.headers.get("location", "")
                        from urllib.parse import urljoin
                        target = urljoin(response.url, target)
                        if not _public_http_url(target):
                            raise RuntimeError("redirect target blocked by URL safety policy")
                        response = session.get(target, timeout=(12, 25), allow_redirects=False)
                        redirects += 1
                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "").lower()
                    final_url = response.url
                    if "application/pdf" in content_type or final_url.lower().split("?")[0].endswith(".pdf"):
                        doc = fitz.open(stream=response.content, filetype="pdf")
                        text = "\n".join(page_obj.get_text("text", sort=True) for page_obj in doc)
                        item["browser_text"] = re.sub(r"\x00", "", text)[:MAX_TEXT]
                        item["browser_status"] = "pdf_extracted" if item["browser_text"].strip() else "pdf_empty"
                        item["browser_page_count"] = len(doc)
                        doc.close()
                    else:
                        # Jina Reader converts the discovered page URL to clean Markdown.
                        # If it is unavailable, retain the existing browser extractor.
                        try:
                            item["browser_text"] = _jina_reader_text(final_url)
                            item["browser_status"] = "jina_markdown_extracted"
                            item["reader_provider"] = "jina_reader"
                        except Exception as jina_exc:
                            item["jina_reader_error"] = (type(jina_exc).__name__ + ": " + str(jina_exc))[:240]
                            page.goto(final_url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
                            page.wait_for_timeout(250)
                            extracted = page.evaluate("""() => {
                              const root = document.querySelector('main, article, [role="main"]') || document.body;
                              return {title: document.title || '', text: root ? root.innerText : ''};
                            }""")
                            text_value = re.sub(r"\s+", " ", str(extracted.get("text") or "")).strip()
                            item["title"] = extracted.get("title") or item.get("title") or ""
                            item["browser_text"] = text_value[:MAX_TEXT]
                            item["browser_status"] = "html_extracted" if text_value else "html_empty"
                            item["reader_provider"] = "playwright_fallback"
                    item["fetched_url"] = final_url
                except Exception as exc:
                    item["browser_status"] = "failed"
                    item["browser_error"] = (type(exc).__name__ + ": " + str(exc))[:300]
                enriched.append(item)
                print("CONSTITUTION_BROWSER_SOURCE:", item.get("browser_status"), item.get("source_type"), url[:180], flush=True)
        finally:
            context.close()
            browser.close()
    return enriched
