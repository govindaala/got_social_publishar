"""Universal, data-driven controller for the Constitution series.

The registry is sourced from verified official Constitution contents; this module never
guesses inserted/repealed provisions or advances on an unpublished render.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any

REQUIRED_DIMENSIONS = {
    "official_current_text", "clause_explanation", "historical_background",
    "verified_amendment_history", "relevant_case_law", "citizen_examples",
    "source_traceability",
}

@dataclass(frozen=True)
class NextWork:
    provision_id: str
    action: str
    reason: str

def _ordered_registry(registry: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(registry, list) or not registry:
        raise ValueError("Verified provision registry is empty; refusing to guess constitutional order.")
    seen = set()
    clean = []
    for item in registry:
        if not isinstance(item, dict):
            raise ValueError("Invalid provision registry record.")
        pid = str(item.get("provision_id", "")).strip()
        order = item.get("order")
        if not pid or not isinstance(order, int):
            raise ValueError("Each registry record needs provision_id and verified integer order.")
        if pid in seen:
            raise ValueError("Duplicate provision in registry: " + pid)
        seen.add(pid)
        clean.append({**item, "provision_id": pid})
    return sorted(clean, key=lambda x: x["order"])

def choose_next_work(state: dict[str, Any], registry: list[dict[str, Any]],
                     latest_published: dict[str, Any] | None = None) -> NextWork:
    """Choose continuation from the latest *published* episode and cumulative QA coverage."""
    ordered = _ordered_registry(registry)
    by_id = {x["provision_id"]: x for x in ordered}
    episodes = state.get("episodes") or []
    current = str(state.get("current_article") or "1")

    # A publication receipt is authoritative only when at least one platform confirms a media ID.
    if latest_published:
        platforms = latest_published.get("platforms") or {}
        confirmed = any(
            isinstance(platforms.get(name), dict)
            and str(platforms[name].get("media_id") or "").strip()
            and platforms[name].get("status") == "published"
            for name in ("facebook", "instagram")
        )
        if confirmed:
            published_id = str(latest_published.get("provision_id") or "")
            if published_id not in by_id:
                raise ValueError("Latest published artifact references a provision absent from the verified registry.")
            current = published_id
            # Do not trust an artifact's completion flag alone; cumulative state/QA is required.
        else:
            raise ValueError("Latest publication artifact has no verified Facebook/Instagram publication ID.")

    if current not in by_id:
        raise ValueError("Current provision is absent from the verified registry: " + current)

    current_episodes = [x for x in episodes if str(x.get("provision_id", x.get("article", ""))) == current
                        and x.get("status") == "qa_approved"]
    coverage = set(state.get("article_coverage") or [])
    remaining = set(state.get("remaining_learning_objectives") or [])
    complete = (state.get("article_status") == "complete"
                and REQUIRED_DIMENSIONS.issubset(coverage)
                and not remaining
                and bool(current_episodes))
    if not complete:
        return NextWork(current, "continue_provision",
                        "Current provision is not fully covered and QA-approved; create its next distinct learning episode.")
    index = next(i for i, item in enumerate(ordered) if item["provision_id"] == current)
    if index + 1 >= len(ordered):
        return NextWork(current, "series_complete", "The verified provision registry has no later provision.")
    nxt = ordered[index + 1]["provision_id"]
    return NextWork(nxt, "start_next_provision",
                    "Current provision is complete; advance to the next item in verified constitutional order.")

def make_publication_receipt(script: dict[str, Any], facebook_id: str | None = None,
                             instagram_id: str | None = None) -> dict[str, Any]:
    platforms = {}
    if facebook_id:
        platforms["facebook"] = {"status": "published", "media_id": str(facebook_id)}
    if instagram_id:
        platforms["instagram"] = {"status": "published", "media_id": str(instagram_id)}
    if not platforms:
        raise ValueError("A publication receipt requires a confirmed Facebook or Instagram media ID.")
    provision_id = str(script.get("provision_id") or script.get("article_number") or "").strip()
    if not provision_id:
        raise ValueError("Published script has no provision_id/article_number.")
    return {
        "schema_version": 1,
        "provision_id": provision_id,
        "episode_number": script.get("episode_number"),
        "title": script.get("title"),
        "learning_objective": script.get("learning_objective"),
        "covered_dimensions": script.get("covered_dimensions") or [],
        "remaining_learning_objectives": script.get("remaining_learning_objectives") or [],
        "article_complete": bool(script.get("article_complete")),
        "platforms": platforms,
    }
