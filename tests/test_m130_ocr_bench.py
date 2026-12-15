import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parents[1]
B = HERE / "outils" / "bench_ocr_subtitles.py"
spec = importlib.util.spec_from_file_location("bench", B)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def test_exact_compact_not_accentless():
    assert bench.score(" Équipe A !! ", "équipeA")["exact"]
    assert not bench.score("Équipe A", "Equipe A")["exact"]
    assert bench.score("Équipe A", "Equipe A")["distance"] == 1


def test_localization_is_not_recognition():
    got = bench.score("12–0", "12–8")
    assert got["localise"] and not got["exact"] and got["distance"] == 1


def test_negative_controls():
    assert bench.score(None, "B")["faux_positif"]
    assert not bench.score(None, "...")["faux_positif"]
    with pytest.raises(ValueError, match="vérité"):
        bench.score("?", " ? ")


def test_read_only_annotated_region_and_line_order():
    def box(x,y):
        return [[x,y], [x+10,y], [x+10,y+10], [x,y+10]]
    r = SimpleNamespace(boxes=[box(42,10),box(8,11),box(72,80)],
                        txts=["2","ÉQUIPE A","PANNEAU"])
    assert bench.read_region(r, [0,0,100,40]) == "ÉQUIPE A 2"


def test_malformed_or_empty_result():
    assert bench.read_region(SimpleNamespace(boxes=None,txts=None), [0,0,100,40]) == ""
    with pytest.raises(ValueError, match="incomplète"):
        bench.read_region(SimpleNamespace(boxes=[[1,2]],txts=[]), [0,0,100,40])


def test_hash_and_escape(tmp_path):
    import cv2
    import numpy as np
    im = tmp_path / "x.png"
    assert cv2.imwrite(str(im), np.zeros((20,20,3), np.uint8))
    p = tmp_path / "manifest.json"
    base = {"id":"A","image":"x.png","sha256":"0"*64}
    p.write_text(json.dumps({"cases":[base]}))
    with pytest.raises(ValueError,match="empreinte"):
        bench.read_cases(p)
    outside = tmp_path.parent/"other.png"
    assert cv2.imwrite(str(outside), np.zeros((20,20,3), np.uint8))
    base["image"] = "../other.png"
    p.write_text(json.dumps({"cases":[base]}))
    with pytest.raises(ValueError,match="hors"):
        bench.read_cases(p)


def test_quantile_and_roi_bounds():
    assert bench.p95(list(range(1,21))) == 19
    with pytest.raises(ValueError,match="hors"):
        bench._rect([0, 0, 200, 100], 100, 100)
