from fractions import Fraction
from pathlib import Path
import shutil
import subprocess

import pytest

from squabot import trames


def metadata():
    return {"streams": [{"codec_name": "h264", "avg_frame_rate":"30/1", "r_frame_rate":"30/1",
                         "time_base":"1/90000","nb_frames":"5","width":64,"height":96,
                         "field_order":"progressive"}],
            "packets":[{"pts":n*3000} for n in [0,3,1,4,2]]}


def test_pts_affichage_persiste_avec_b_frames():
    f=trames._format(metadata())
    assert f.fps==Fraction(30)
    assert f.indice(.015)==0
    assert f.indice(.017)==1
    assert f.indice(.15) is None
    assert f.indice(float("nan")) is None


def test_vfr_rotation_doublon_non_couverts():
    for mode in ("vfr","rotation","doublon"):
        a=metadata()
        if mode=="vfr": a["packets"][1]["pts"] += 100
        elif mode=="rotation": a["streams"][0]["side_data_list"]=[{"rotation":90}]
        else: a["packets"][1]["pts"]=a["packets"][0]["pts"]
        with pytest.raises(ValueError):
            trames._format(a)


def test_opt_in(monkeypatch):
    monkeypatch.delenv("SQUABOT_TRAMES_PARTAGEES", raising=False)
    assert trames.pour_fiche("inexistant.mp4", None, 1.0, True) is None


@pytest.fixture
def vrai_mp4(tmp_path):
    if not all(shutil.which(x) for x in ("ffmpeg","ffprobe")):
        pytest.skip("ffmpeg/ffprobe requis")
    p=tmp_path/"test.mp4"
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=64x96:rate=30",
                    "-t","1.1","-c:v","libx264","-threads","1","-pix_fmt","yuv420p",str(p)], check=True)
    return p


def test_parite_exacte_bgr_seek_et_mutation(vrai_mp4):
    import cv2
    import numpy as np
    ts=[.5,0,.016,.017,.025,.1,.15,.25,.3,.5,1.016,.45]
    f=trames.preparer(vrai_mp4,lambda _:ts)
    assert f and f.convient(vrai_mp4)
    cap=cv2.VideoCapture(str(vrai_mp4))
    for t in ts:
        assert cap.set(cv2.CAP_PROP_POS_MSEC,t*1000)
        ok, img=cap.read()
        assert ok and np.array_equal(img,f.image(t))
    cap.release()
    a=f.image(.5); a[:]=0
    assert f.image(.5).any()
    assert f.image(1.0333333333333333) is None


def test_budget_et_fichier_revise(vrai_mp4):
    assert trames.preparer(vrai_mp4,lambda _: [0,.1,.2],memoire=1) is None
    f=trames.preparer(vrai_mp4,lambda _: [0,.1,.2])
    assert f
    with vrai_mp4.open("ab") as h: h.write(b"changed")
    assert not f.convient(vrai_mp4)


def test_deux_affinages_intervalles_planifies(vrai_mp4,monkeypatch):
    monkeypatch.setenv("SQUABOT_TRAMES_PARTAGEES","1")
    p=trames.pour_fiche(vrai_mp4,[(1,0.,1.)],1.0,True)
    assert p and all(p.image(x) is not None for x in [0,.25,.5,.75,.125,.062,.188])


def test_integrite_fiche_hors_mode(vrai_mp4,monkeypatch):
    from squabot import regard, suivi
    monkeypatch.setenv("SQUABOT_TRAMES_PARTAGEES","1")
    monkeypatch.setattr(regard,"_ocr",lambda:None)
    monkeypatch.setattr(suivi,"_session",lambda:None)
    monkeypatch.setattr(suivi,"mouvement",lambda *a,**k: {"ok":True})
    with_provider=regard.fiche(vrai_mp4,[(1,0.,1.)])
    monkeypatch.delenv("SQUABOT_TRAMES_PARTAGEES")
    assert with_provider == regard.fiche(vrai_mp4,[(1,0.,1.)])
