"""Explicit, dry-run adapter for the current factory's word-anchored video.json."""
import math
import re
import unicodedata
from urllib.parse import urlsplit

from .cutplan import digest, ratio, validate

_POST = re.compile(r"^/[A-Za-z0-9_]{1,15}/status/[0-9]{1,25}$")


def _approved_post(url):
    if not isinstance(url, str):
        return False
    u = urlsplit(url)
    return (u.scheme == "https" and u.netloc in {"x.com", "twitter.com", "www.x.com"}
            and not u.query and not u.fragment and bool(_POST.fullmatch(u.path)))


def _tokens(text):
    n = unicodedata.normalize("NFC", text.casefold())
    return re.findall(r"[^\W_]+", n)


def adapt(doc, *, now, approved_media, words, resolver):
    """Return *draft* plus unsupported reasons; never invoke a factory, downloader or publisher.

    approved_media is a trusted, pre-resolved catalogue, with sha256 from bytes, not from a model.
    resolver is squabot.fabrique.resoudre_plans (injected for offline tests).
    """
    invalid = validate(doc, now=now)
    p = doc.get("plan", {}) if isinstance(doc, dict) else {}
    if invalid:
        return {"state": "invalid", "issues": invalid, "video_json_candidate": None}
    issues = []
    fps = ratio(p["fps"])
    if fps != 30:
        issues.append("FRAME_RATE: legacy target is 30 fps")
    # The old engine regenerates/retimes these tracks; never silently strip a cue.
    for cue in p["cues"]:
        issues.append(f"CUE_NOT_LOCKABLE:{cue['id']}:{cue['kind']}")
    assets = {a["id"]: a for a in p["assets"]}
    plans = []
    for s in p["scenes"]:
        sid, a = s["id"], assets[s["asset"]]
        media = approved_media.get(a["id"], {})
        number = media.get("media")
        if (a["kind"] != "video" or media.get("sha256") != a["sha256"]
                or not _approved_post(media.get("x")) or type(number) is not int or number < 1):
            issues.append(f"ASSET_NOT_LOCKABLE:{sid}")
            continue
        if s["crop"] != "full" or s["transition"] != "cut":
            issues.append(f"VISUAL_OP_NOT_LOCKABLE:{sid}")
        src = s["source"]
        tb = ratio(a["timebase"])
        if (src["out"] - src["in"]) * tb != (s["destination"]["out"] - s["destination"]["in"]) / fps:
            issues.append(f"RETIME_NOT_LOCKABLE:{sid}")
        if s["caption"] is not None:
            issues.append(f"LABEL_NOT_LOCKABLE:{sid}")
        plans.append({"type": "illustration", "a": s["anchor"], "visuels": [
            {"x": media["x"], "media": number, "debut": float(src["in"] * tb), "cale": True, "son": False}
        ], "transition": "coupe"})
    if not isinstance(words, list) or not words or resolver is None:
        issues.append("OBSERVED_VOICE_ANCHORS_REQUIRED")
    elif any(not isinstance(w, dict) or type(w.get("s")) not in (int, float) or not math.isfinite(w["s"])
             or not isinstance(w.get("w"), str) or w["s"] < 0 for w in words):
        issues.append("BAD_OBSERVED_VOICE_ANCHORS")
    else:
        observed = [(w["s"], _tokens(w["w"])) for w in words]
        if any(x[0] > y[0] for x, y in zip(observed, observed[1:])):
            issues.append("UNSORTED_VOICE_ANCHORS")
        tokens = [(timestamp, token) for timestamp, ws in observed for token in ws]
        for scene in p["scenes"]:
            target = _tokens(scene["anchor"])
            positions = [j for j, (t, _) in enumerate(tokens)
                         if abs(t * float(fps) - scene["destination"]["in"]) <= 1e-5]
            if not target or not any([x[1] for x in tokens[j:j+len(target)]] == target for j in positions):
                issues.append(f"ANCHOR_NOT_EXACT:{scene['id']}")
    if issues:
        return {"state": "unsupported", "issues": issues, "video_json_candidate": None}
    candidate = {"id": p["id"], "compte": p["channel"], "titre": p["headline"],
                 "script": p["script"], "plans": plans, "passages_exacts": True}
    try:
        placed = resolver(candidate, words, float(p["duration"] / fps))
        if len(placed) != len(plans):
            issues.append("ANCHOR_COUNT")
        for scene, observed in zip(p["scenes"], placed):
            for want, field in (("in", "_debut"), ("out", "_fin")):
                at = observed[field]
                if not math.isfinite(at) or abs(at * float(fps) - scene["destination"][want]) > 1e-5:
                    issues.append(f"ANCHOR_DRIFT:{scene['id']}:{want}")
    except (ValueError, IndexError, KeyError, TypeError):
        issues.append("LEGACY_RESOLVER_ERROR")
    if issues:
        return {"state": "unsupported", "issues": issues, "video_json_candidate": None}
    return {"state": "draft", "issues": [], "video_json_candidate": candidate,
            "plan_sha256": digest(p), "render_receipt_required": True, "publish_authorized": False,
            "warnings": ["verify rendered source PTS, media hash, actual layout and captions before any export",
                         "do not pass directly to fabriquer: its existing media path may fetch or retime"]}
