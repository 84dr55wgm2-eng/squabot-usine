"""Offline CutPlan/DecisionLog v0; no media fetch, render, account or publish side effects."""
from datetime import datetime, timezone
from fractions import Fraction
from hashlib import sha256
import argparse
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator, FormatChecker

_SCHEMA = Path(__file__).with_name("contracts") / "cutplan_v0.schema.json"
_SCHEMA_BYTES = _SCHEMA.read_bytes()
SCHEMA = json.loads(_SCHEMA_BYTES)
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())
UTC = timezone.utc
MAX_BYTES = 2_000_000


def _pairs(items):
    d = {}
    for k, v in items:
        if k in d:
            raise ValueError(f"duplicate JSON key: {k}")
        d[k] = v
    return d


def read_json(path):
    with open(path, "rb") as f:
        payload = f.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("JSON payload too large")
    def bad(token):
        raise ValueError(f"nonfinite JSON value: {token}")
    return json.loads(payload, object_pairs_hook=_pairs, parse_constant=bad)


def digest(value):
    """v0 canonical bytes, not RFC 8785; SHA binds this exact key-sorted JSON contract."""
    return sha256(json.dumps(value, ensure_ascii=True, allow_nan=False,
                             sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def ratio(o):
    return Fraction(o["num"], o["den"])


def keys(p):
    return (p["channel"], p["slot"]), (p["channel"], p["event"], p["angle"])


def validate(doc, *, now, ready=False, preview_hash=None, render_profile=None, occupied=()):
    """Structural and cross-record integrity. 'ready' verifies bindings, NOT signatures/clearance."""
    errors = []
    def fail(code, path):
        errors.append(f"{code}:{path}")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    for e in sorted(VALIDATOR.iter_errors(doc), key=lambda e: tuple(map(str, e.absolute_path))):
        fail("SCHEMA-" + str(e.validator), "/" + "/".join(map(str, e.absolute_path)))
    if errors:
        return errors
    p = doc["plan"]
    start, publish, expires = map(dt, (p["created_at"], p["scheduled_at"], p["expires_at"]))
    horizon = max(now, publish)
    if not start <= publish < expires or start > now or now >= expires:
        fail("STALE_OR_TIME_ORDER", "plan")
    if (p["revision"] == 1) != (p["parent_sha256"] is None):
        fail("REVISION_PARENT", "plan")
    if p["parent_sha256"] == digest(p):
        fail("SELF_PARENT", "plan")
    for old in occupied:
        # Identical plan retries are not permission to publish again; any occupied key conflicts.
        if keys(old)[0] == keys(p)[0]:
            fail("DUPLICATE_SLOT", p["slot"])
        if keys(old)[1] == keys(p)[1]:
            fail("DUPLICATE_ANGLE", p["angle"])

    def index(records, where):
        out = {}
        for r in records:
            k = r["id"]
            if k in out:
                fail("DUPLICATE_ID", f"{where}:{k}")
            out[k] = r
        return out

    assets = index(p["assets"], "assets")
    evidence = index(p["evidence"], "evidence")
    claims = index(p["claims"], "claims")
    for name in ("scenes", "cues"):
        index(p[name], name)
    index(doc["decision_log"], "decision_log")

    def bounds(span, limit, where):
        if not 0 <= span["in"] < span["out"] <= limit:
            fail("INTERVAL", where)
            return False
        return True

    def refs(ids, table, where):
        if len(ids) != len(set(ids)):
            fail("DUPLICATE_REF", where)
        for k in ids:
            if k not in table:
                fail("UNKNOWN_REF", f"{where}:{k}")
        return [table[k] for k in ids if k in table]

    for e in evidence.values():
        if dt(e["observed_at"]) > now:
            fail("FUTURE_EVIDENCE", e["id"])
        if (e["asset"] is None) != (e["pts"] is None):
            fail("EVIDENCE_PAIR", e["id"])
        if e["asset"] is not None:
            a = assets.get(e["asset"])
            if a is None:
                fail("UNKNOWN_REF", e["id"])
            elif e["pts"] is not None:
                bounds(e["pts"], a["extent"], e["id"])
    for c in claims.values():
        ev = refs(c["evidence"], evidence, c["id"])
        if not any(e["status"] == "verified" and e["event"] == p["event"] for e in ev):
            fail("UNVERIFIED_CLAIM", c["id"])
        if any(e["status"] == "disputed" and e["event"] == p["event"] for e in ev):
            fail("DISPUTED_CLAIM", c["id"])

    def check_asset(a, scope, label):
        if a is None:
            fail("UNKNOWN_ASSET", label)
            return
        r = a["asset_rights"]
        cert = evidence.get(r["evidence"])
        if cert is None or cert["status"] != "verified":
            fail("RIGHTS_EVIDENCE", label)
        if dt(r["valid_from"]) > now or (r["valid_until"] and dt(r["valid_until"]) <= horizon):
            fail("RIGHTS_NOT_VALID", label)
        if not {scope, "commercial", "publication", "derive"}.issubset(r["scopes"]):
            fail("RIGHTS_SCOPE", label)
        if r["basis"] == "cc-by" and not (r["attribution"] or "").strip():
            fail("ATTRIBUTION_MISSING", label)

    position = 0
    prior = None
    for s in p["scenes"]:
        label = s["id"]
        dst, src = s["destination"], s["source"]
        bounds(dst, p["duration"], f"destination:{label}")
        if dst["in"] != position:
            fail("GAP_OR_OVERLAP", label)
        position = dst["out"]
        a = assets.get(s["asset"])
        check_asset(a, "image", label)
        if a:
            bounds(src, a["extent"], f"source:{label}")
            if a["kind"] == "audio":
                fail("VISUAL_KIND", label)
        assertion = refs(s["claims"], claims, label)
        ev = refs(s["evidence"], evidence, label)
        if s["role"] == "proof":
            if a is None or a["kind"] == "graphic" or not assertion:
                fail("MISSING_VISUAL_PROOF", label)
            for c in assertion:
                if not any(e["id"] in c["evidence"] and e["status"] == "verified"
                           and e["event"] == p["event"] and e["asset"] == s["asset"]
                           and e["pts"] and src["in"] <= e["pts"]["in"] < e["pts"]["out"] <= src["out"] for e in ev):
                    fail("WRONG_VISUAL_PROOF", f"{label}:{c['id']}")
        if s["role"] == "illustration" and not (s["caption"] or "").strip():
            fail("MISSING_ILLUSTRATION_LABEL", label)
        if s["role"] == "continuity":
            if not prior or prior["asset"] != s["asset"] or prior["source"]["out"] != src["in"] or s["transition"] != "cut":
                fail("BROKEN_CONTINUITY", label)
        prior = s
    if position != p["duration"]:
        fail("GAP_OR_OVERLAP", "end")
    for cue in p["cues"]:
        bounds(cue["destination"], p["duration"], cue["id"])
        refs(cue["claims"], claims, cue["id"])
        audio = cue["kind"] in {"voice", "sfx", "music"}
        if cue["asset"] is not None:
            a = assets.get(cue["asset"])
            check_asset(a, "audio" if audio else "image", cue["id"])
            if a and (a["kind"] == "audio") != audio:
                fail("CUE_KIND", cue["id"])
        elif cue["kind"] in {"music", "sfx"}:
            fail("AUDIO_ASSET_REQUIRED", cue["id"])
        elif cue["kind"] in {"voice", "subtitle", "plate"} and not (cue["text"] or "").strip():
            fail("CUE_TEXT_REQUIRED", cue["id"])
        elif cue["kind"] == "fx" and cue["effect"] is None:
            fail("EFFECT_ID_REQUIRED", cue["id"])
        if not audio and cue["gain_millidb"] is not None:
            fail("GAIN_ON_VISUAL", cue["id"])
    prev = start
    for d in doc["decision_log"]:
        stamp = dt(d["at"])
        if not prev <= stamp <= now:
            fail("DECISION_TIME_ORDER", d["id"])
        prev = stamp
        options = index(d["options"], d["id"])
        if d["chosen"] is not None and d["chosen"] not in options:
            fail("DECISION_CHOICE", d["id"])
        refs(d["evidence"], evidence, d["id"])

    rec = doc["preview"]
    if rec is not None:
        if (rec["plan_sha256"], rec["log_sha256"]) != (digest(p), digest(doc["decision_log"])):
            fail("STALE_PREVIEW", p["id"])
        if not prev <= dt(rec["reviewed_at"]) <= now:
            fail("PREVIEW_TIME_ORDER", p["id"])
    if ready:
        if rec is None or rec["result"] != "approved":
            fail("APPROVED_PREVIEW_REQUIRED", p["id"])
        elif not preview_hash or not render_profile or (preview_hash, render_profile) != (
                rec["preview_sha256"], rec["render_profile_sha256"]):
            fail("PREVIEW_BINDING_MISMATCH", p["id"])
    return errors


def validate_batch(docs, *, now):
    """Pure duplicate preflight, not a distributed lock. DB transaction still required."""
    existing = []
    failures = []
    for d in docs:
        e = validate(d, now=now, occupied=existing)
        failures.append(e)
        if not e:
            existing.append(d["plan"])
    return failures


def to_otio(doc, *, now):
    """Video-cut projection only. Sidecar remains required for cues, rights and approval."""
    errors = validate(doc, now=now)
    if errors:
        raise ValueError("; ".join(errors))
    import opentimelineio as otio
    p = doc["plan"]
    timeline = otio.schema.Timeline(name=p["id"], metadata={"cutplan_sha256": digest(p),
                                    "schema_version": doc["schema_version"], "video_projection_only": True})
    track = otio.schema.Track(name="picture", kind=otio.schema.TrackKind.Video)
    timeline.tracks.append(track)
    assets = {a["id"]: a for a in p["assets"]}
    fps = float(ratio(p["fps"]))
    def rt(sec):
        return otio.opentime.RationalTime(float(sec) * fps, fps)
    for s in p["scenes"]:
        if s["transition"] != "cut":
            raise ValueError("OTIO_DISSOLVE_HANDLES_NOT_IN_V0")
        a = assets[s["asset"]]
        unit = ratio(a["timebase"])
        src = s["source"]
        dst = s["destination"]
        length = Fraction(dst["out"] - dst["in"], 1) / ratio(p["fps"])
        offset = src["in"] * unit
        if a["kind"] == "video" and (src["out"] - src["in"]) * unit != length:
            raise ValueError("OTIO_RETIME_NOT_IN_V0")
        # Still images are held at t=0; tracks are already contiguous from validation.
        if a["kind"] != "video":
            offset = 0
        clip = otio.schema.Clip(name=s["id"], source_range=otio.opentime.TimeRange(rt(offset), rt(length)),
            media_reference=otio.schema.ExternalReference(target_url=f"asset:{a['sha256']}"),
            metadata={"role": s["role"], "asset_id": s["asset"]})
        track.append(clip)
    return timeline


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("--at", help="Explicit UTC as-of time (fixtures)")
    parser.add_argument("--otio", action="store_true", help="Print editorial projection only; no media resolution")
    args = parser.parse_args(argv)
    try:
        now = dt(args.at) if args.at else datetime.now(UTC)
        d = read_json(args.input)
        errors = validate(d, now=now)
        if errors:
            print(json.dumps({"valid": False, "errors": errors}))
            return 1
        if args.otio:
            import opentimelineio as otio
            print(otio.adapters.write_to_string(to_otio(d, now=now), adapter_name="otio_json"))
        else:
            print(json.dumps({"valid": True, "plan_sha256": digest(d["plan"]),
                              "log_sha256": digest(d["decision_log"]), "publish_authorized": False}))
        return 0
    except (ValueError, OSError, ImportError, RecursionError) as exc:
        print(json.dumps({"valid": False, "errors": [str(exc)]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
