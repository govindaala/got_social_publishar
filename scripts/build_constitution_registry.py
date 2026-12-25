#!/usr/bin/env python3
"""Build the ordered Constitution provision registry from the official Legislative Department PDF."""
from __future__ import annotations
import hashlib
import json
import re
import sys
from pathlib import Path

import fitz
import requests

SOURCE_URL = "https://www.legislative.gov.in/static/uploads/2025/08/b9a933fb88c0a5afba254256bc55a3f0.pdf"
OUTPUT = Path("data/constitution_provision_registry.json")
ARTICLE_RE = re.compile(r"^\s*(\[\s*)?(\d{1,3}(?:Z)?(?:[A-Z]{1,2})?(?:-[A-Z])?)\s*\.?\s*(\]?)\s*(.*)$", re.I)
PART_RE = re.compile(r"^\s*PART\s+([IVX]+[A-Z]?)\b", re.I)


def parse_contents(text: str) -> list[dict]:
    lines = [re.sub(r"\s+", " ", x.replace("|", " ")).strip() for x in text.splitlines()]
    start = next((i for i, line in enumerate(lines) if line.upper() == "CONTENTS"), None)
    if start is None:
        raise ValueError("Official PDF contents heading was not found.")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].upper().startswith("SCHEDULES")), None)
    if end is None:
        raise ValueError("Official PDF SCHEDULES boundary was not found.")
    lines = lines[start + 1:end]
    entries = []
    current_part = None
    for i, line in enumerate(lines):
        part = PART_RE.match(line)
        if part:
            current_part = line
            continue
        match = ARTICLE_RE.match(line)
        if not match:
            continue
        article_id = match.group(2).upper()
        if not article_id or not article_id[0].isdigit():
            continue
        # Ignore page numbers and non-article numeric headings by requiring a plausible Article id.
        if int(re.match(r"\d+", article_id).group()) > 395:
            continue
        # Keep only a title printed on the same TOC line as the Article ID.
        # Some inserted Articles have their title printed immediately before the ID in the PDF layout;
        # attaching adjacent lines mechanically can assign the wrong title to a neighbouring Article.
        title = match.group(4).strip(" .—-")
        omitted = bool(match.group(1)) or "OMITTED" in line.upper()
        entries.append({
            "id": article_id,
            "title": title,
            "status": "omitted" if omitted else "present",
            "part": current_part,
            "source_locator": "Contents, Legislative Department edition as on 10 September 2026",
        })
    # A number can appear twice due to multi-line TOC extraction; retain the first occurrence.
    unique = []
    seen = set()
    for item in entries:
        if item["id"] not in seen:
            seen.add(item["id"])
            unique.append(item)
    ids = [x["id"] for x in unique]
    required = {"1", "2A", "21A", "31D", "243A", "243Z-O", "330A", "332A", "334A", "394A"}
    missing = sorted(required - set(ids))
    if missing:
        raise ValueError("Official contents parser missed required inserted/omitted Article IDs: " + ", ".join(missing))
    if len(unique) < 400:
        raise ValueError(f"Parsed only {len(unique)} provision entries; refusing an incomplete registry.")
    if unique[0]["id"] != "1" or unique[-1]["id"] != "395":
        raise ValueError("Parsed provision sequence has unexpected first/last Article.")
    return unique


def build_registry(pdf_bytes: bytes) -> dict:
    digest = hashlib.sha256(pdf_bytes).hexdigest()
    document = fitz.open(stream=pdf_bytes, filetype="pdf")
    # The official contents is in the front matter; inspect enough pages to include all 22 Parts.
    contents_text = "\n".join(document[i].get_text("text") for i in range(min(45, len(document))))
    sequence = parse_contents(contents_text)
    return {
        "schema_version": 2,
        "purpose": "Ordered, source-derived provision registry for the universal Constitution teaching engine.",
        "registry_status": "verified",
        "source": {
            "title": "The Constitution of India",
            "publisher": "Government of India, Ministry of Law and Justice, Legislative Department",
            "edition_as_on": "10 September 2026",
            "url": SOURCE_URL,
            "sha256": digest,
            "incorporates_amendments_through": "Constitution (One Hundred and Sixth Amendment) Act, 2023",
        },
        "sequence_policy": {
            "never_calculate_next_provision_by_integer_increment": True,
            "include_inserted_provisions_at_official_position": True,
            "retain_omitted_provisions_as_historical_records": True,
            "track_substituted_and_repealed_text": True,
            "include_parts_and_schedules_as_context": True,
            "block_if_registry_is_missing_or_unverified": True,
        },
        "sequence": sequence,
        "provisions": sequence,
        "registry_status_note": "The ordered Article identifiers and omitted markers are parsed from the official Contents. present means printed in the current official text, not necessarily judicially enforceable; judicial status, commencement, amendments and historical wording must be researched separately. Titles are retained only when printed on the same line as the identifier.",
    }


def main():
    response = requests.get(SOURCE_URL, timeout=(30, 180))
    response.raise_for_status()
    if not response.content.startswith(b"%PDF"):
        raise RuntimeError("Legislative Department source did not return a PDF.")
    registry = build_registry(response.content)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("CONSTITUTION_REGISTRY_BUILT:", len(registry["sequence"]), "entries",
          "active=", sum(x["status"] == "present" for x in registry["sequence"]),
          "omitted=", sum(x["status"] == "omitted" for x in registry["sequence"]),
          "edition=", registry["source"]["edition_as_on"], flush=True)


if __name__ == "__main__":
    main()
