import ast
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import re
from types import SimpleNamespace
import tempfile
import unittest
import unicodedata
import importlib.util

from squabot.cutplan import SCHEMA, Draft202012Validator, digest, dt, read_json, to_otio, validate, validate_batch
from squabot.cutplan_legacy import adapt

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures" / "cutplan_v0"
NOW = dt("2026-01-02T12:10:00Z")
WORDS = [{"w":"On","s":0},{"w":"voit","s":0.2},{"w":"Puis","s":2},{"w":"le","s":2.2}]
BINDING = {"visual-a":{"sha256":"a"*64,"x":"https://x.com/fixture/status/1","media":1}}


def fixture(name="sport-live"):
    return read_json(FIXTURES / (name + ".json"))


def functions(path, names, ns):
    # Execute only exact pure functions from the installed engine tree.
    ast_tree = ast.parse(path.read_text())
    group = ast.Module(body=[n for n in ast_tree.body if isinstance(n, ast.FunctionDef) and n.name in names],
                       type_ignores=[])
    assert {n.name for n in group.body} == set(names)
    exec(compile(group, str(path), "exec"), ns)
    return ns


def engine_resolver():
    voix = functions(ROOT/"squabot"/"voix.py", {"_norm","trouver"}, {"re":re,"unicodedata":unicodedata})
    return functions(ROOT/"squabot"/"fabrique.py", {"resoudre_plans"},
                     {"voix":SimpleNamespace(trouver=voix["trouver"])})["resoudre_plans"]


def approved(d):
    d["preview"] = {"plan_sha256":digest(d["plan"]),"log_sha256":digest(d["decision_log"]),
                    "preview_sha256":"e"*64,"render_profile_sha256":"f"*64,
                    "video":True,"audio":True,"reviewer":"reviewer",
                    "reviewed_at":"2026-01-02T12:01:00Z","result":"approved"}
    return d


class Contract(unittest.TestCase):
    def check(self, d, code):
        self.assertTrue(any(e.startswith(code + ":") for e in validate(d, now=NOW)))

    def test_schema_and_three_cases(self):
        Draft202012Validator.check_schema(SCHEMA)
        for name in ("sport-live","long-vod","archive-illustration"):
            with self.subTest(name=name):
                self.assertEqual(validate(fixture(name), now=NOW), [])

    def test_right_valid_now_but_expired_at_slot(self):
        d=fixture();d["plan"]["assets"][0]["asset_rights"]["valid_until"]="2026-01-02T12:30:00Z"
        self.check(d,"RIGHTS_NOT_VALID")

    def test_wrong_right_scope(self):
        d=fixture();d["plan"]["assets"][0]["asset_rights"]["scopes"].remove("commercial")
        self.check(d,"RIGHTS_SCOPE")

    def test_ccby_attribution(self):
        d=fixture();d["plan"]["assets"][0]["asset_rights"]["basis"]="cc-by"
        self.check(d,"ATTRIBUTION_MISSING")

    def test_bad_pts(self):
        d=fixture();d["plan"]["scenes"][1]["source"]["out"]=699
        self.check(d,"INTERVAL")

    def test_wrong_pts_even_if_event_is_correct(self):
        d=fixture();d["plan"]["evidence"][1]["pts"]={"in":60,"out":73}
        self.check(d,"WRONG_VISUAL_PROOF")

    def test_missing_proof_cannot_be_graphic(self):
        d=fixture("archive-illustration");s=d["plan"]["scenes"][0];s["role"]="proof";s["claims"]=["fact"]
        self.check(d,"MISSING_VISUAL_PROOF")

    def test_citation_does_not_prove_image(self):
        d=fixture();d["plan"]["evidence"][1].update(asset=None,pts=None)
        self.check(d,"WRONG_VISUAL_PROOF")

    def test_disputed_source(self):
        d=fixture();d["plan"]["evidence"][1]["status"]="disputed"
        self.check(d,"DISPUTED_CLAIM")

    def test_gap(self):
        d=fixture();d["plan"]["scenes"][1]["destination"]["in"]+=1
        self.check(d,"GAP_OR_OVERLAP")

    def test_continuity(self):
        d=fixture();d["plan"]["scenes"][1]["source"]["in"]+=1
        self.check(d,"BROKEN_CONTINUITY")

    def test_nopreview_not_ready(self):
        self.assertIn("APPROVED_PREVIEW_REQUIRED:case-a",validate(fixture(),now=NOW,ready=True))

    def test_stale_preview_after_script_change(self):
        d=approved(fixture());d["plan"]["script"]+=" Changement."
        self.check(d,"STALE_PREVIEW")

    def test_stale_preview_after_decision_change(self):
        d=approved(fixture());d["decision_log"][0]["chosen"]="b"
        self.check(d,"STALE_PREVIEW")

    def test_ready_binding_not_permission(self):
        d=approved(fixture())
        self.assertEqual(validate(d,now=NOW,ready=True,preview_hash="e"*64,render_profile="f"*64),[])
        self.assertIn("PREVIEW_BINDING_MISMATCH:case-a",validate(d,now=NOW,ready=True,preview_hash="0"*64,render_profile="f"*64))

    def test_same_slot_and_same_angle_on_another_slot(self):
        a=fixture(); b=deepcopy(a);c=deepcopy(a);c["plan"]["slot"]="slot-moving"
        e=validate_batch([a,b,c],now=NOW)
        self.assertEqual(e[0],[])
        self.assertTrue(any(x.startswith("DUPLICATE_SLOT:") for x in e[1]))
        self.assertTrue(any(x.startswith("DUPLICATE_ANGLE:") for x in e[2]))

    def test_distinct_channel_not_collision(self):
        a=fixture();b=deepcopy(a);b["plan"]["channel"]="other-channel"
        self.assertEqual(validate_batch([a,b],now=NOW),[[],[]])

    def test_unknown_required_fields(self):
        d=fixture();d["plan"]["undeclared"]=True
        self.check(d,"SCHEMA-additionalProperties")
        d=fixture();del d["plan"]["script"]
        self.check(d,"SCHEMA-required")

    def test_placeholder_json_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"plan.json";p.write_text('{"id":"a","id":"b"}')
            with self.assertRaises(ValueError):
                read_json(p)

    def test_rejected_nonfinite(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"plan.json";p.write_text('{"duration":NaN}')
            with self.assertRaises(ValueError):
                read_json(p)

    def test_revision_requires_parent(self):
        d=fixture();d["plan"]["revision"]=2
        self.check(d,"REVISION_PARENT")

    def test_adapter_with_real_legacy_anchor_functions(self):
        out=adapt(fixture(),now=NOW,approved_media=BINDING,words=WORDS,resolver=engine_resolver())
        self.assertEqual(out["state"],"draft")
        self.assertEqual(out["video_json_candidate"]["plans"][1]["visuels"][0]["debut"],2.0)
        self.assertFalse(out["publish_authorized"])

    def test_adapter_unsupported(self):
        for name in ("long-vod","archive-illustration"):
            with self.subTest(name=name):
                out=adapt(fixture(name),now=NOW,approved_media=BINDING,words=WORDS,resolver=engine_resolver())
                self.assertEqual(out["state"],"unsupported")
                self.assertIsNone(out["video_json_candidate"])

    def test_legacy_wrong_hash_or_missing_anchor(self):
        for media, words in (({"visual-a":{"x":"https://x.com/fixture/status/1","media":1,"sha256":"b"*64}},WORDS),
                             (BINDING,WORDS[0:2])):
            out=adapt(fixture(),now=NOW,approved_media=media,words=words,resolver=engine_resolver())
            self.assertIsNone(out["video_json_candidate"])

    def test_legacy_report_shift_even_with_exact_anchor(self):
        r=engine_resolver()
        def drift(*args):
            out=r(*args);out[1]["_debut"]=2.1;return out
        out=adapt(fixture(),now=NOW,approved_media=BINDING,words=WORDS,resolver=drift)
        self.assertIn("ANCHOR_DRIFT:beat-b:in",out["issues"])

    @unittest.skipUnless(importlib.util.find_spec("opentimelineio"),"OTIO optional")
    def test_otio_roundtrip(self):
        import opentimelineio as otio
        t=to_otio(fixture(),now=NOW)
        result=otio.adapters.read_from_string(otio.adapters.write_to_string(t,adapter_name="otio_json"),adapter_name="otio_json")
        self.assertEqual(len(result.tracks[0]),2)
        self.assertAlmostEqual(result.duration().to_seconds(),4.0)
        self.assertAlmostEqual(result.tracks[0][1].source_range.start_time.to_seconds(),2.0)

    @unittest.skipUnless(importlib.util.find_spec("opentimelineio"),"OTIO optional")
    def test_otio_long_source_and_no_silent_retime(self):
        d=fixture("long-vod")
        self.assertAlmostEqual(to_otio(d,now=NOW).tracks[0][0].source_range.start_time.to_seconds(),12000.0)
        d=fixture();d["plan"]["scenes"][1]["source"]["out"]+=10
        with self.assertRaisesRegex(ValueError,"OTIO_RETIME"):
            to_otio(d,now=NOW)
