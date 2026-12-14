"""Pas de vidéo privée ni de mesure vendue comme vérité terrain."""
import subprocess

import cv2
import numpy as np
import pytest

from outils.banc_gestes import banc
from squabot import gestes_observation as g

B=[.33,.32,.55,.75]


def test_m135b_appariement_unique_proche_et_boite():
    labels=[{"id":"a","image":16,"boite":B,"classe":"saut"},{"id":"b","image":12,"boite":B,"classe":"frappe"}]
    preds=[{"image":15,"boite":B},{"image":18,"boite":B},{"image":13,"boite":[.01,.01,.10,.12]},
           {"image":51,"boite":B},{"image":81,"boite":B}]
    r=g.evaluer(labels,preds,100,negatifs=[(48,54)])
    assert r["retrouves"]==2 and r["rappel"]==1
    assert r["faux_controles"]==1 and r["non_juges"]==2
    assert g.evaluer(labels,preds,100,exhaustif=True)["faux_controles"]==3
    assert g.evaluer(labels,[preds[0]],100)["retrouves"]==1
    assert g.evaluer(labels,[{"image":16,"boite":[.01,.01,.10,.12]}],100)["retrouves"]==0


def test_m135b_fouille_couverture_et_contradiction():
    with pytest.raises(g.NonMesurable,match="duplique"):
        g.evaluer([{"id":"a","image":25,"boite":B,"classe":"saut"}]*2,[],60)
    with pytest.raises(g.NonMesurable,match="recouvrent"):
        g.evaluer([{"id":"a","image":25,"boite":B,"classe":"saut"}],[],60,negatifs=[(15,22)])
    r=g.evaluer([],[],10)
    assert r["rappel"] is None and r["exhaustif"] is False


def _fond():
    rng=np.random.default_rng(29)
    bg=np.full((g.H,g.W),92,np.uint8)
    for _ in range(820):
        x,y=rng.integers((0,0),(g.W,g.H))
        cv2.circle(bg,(int(x),int(y)),2,int(rng.integers(35,185)),-1)
    return bg,rng


def test_m135b_panoramique_pas_un_candidat_et_local_reste_observable():
    bg,rng=_fond()
    c=31
    pts=[i/30 for i in range(c)]
    pan=np.stack([cv2.warpAffine(bg,np.float32([[1,0,i*1.2],[0,1,i*.3]]),(g.W,g.H),
                                borderMode=cv2.BORDER_REFLECT) for i in range(c)])
    no,_=g.analyser(pts,pan)
    assert not no
    patch=rng.integers(25,240,size=(29,26),dtype=np.uint8)
    images=[]
    for i,f in enumerate(pan):
        f=f.copy()
        x=78+round(i*1.2)+max(0,min(13,i-8))*3
        y=62+round(i*.3)
        f[y:y+29,x:x+26]=patch
        images.append(f)
    oui,_=g.analyser(pts,np.stack(images))
    assert oui and all(c["preuve"] is False for c in oui)
    assert any(7<=c["image"]<=23 and .25<=c["boite"][0]<=.70 for c in oui)


def test_m135b_coupe_brutale_et_trou_pts():
    a=np.zeros((g.H,g.W),np.uint8)
    b=np.full_like(a,229)
    cand,err=g._champ(a,b,.066)
    assert cand==[] and err=="rupture_image"
    cand,err=g._champ(a,a,.4)
    assert cand==[] and err=="ecart_pts"


def test_m135b_pts_vfr_non_recrees(tmp_path):
    f=tmp_path/"vfr.mp4"
    subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","testsrc2=s=160x90:d=1:r=30",
                    "-vf","select='not(eq(mod(n,6),2))'","-fps_mode","passthrough","-c:v","libx264",
                    "-threads","1",str(f)],check=True,timeout=10)
    ts,im=g.lire(f)
    assert len(ts)==len(im)==25 and ts[0]==0
    assert any(ts[i+1]-t>.05 for i,t in enumerate(ts[:-1]))
    with pytest.raises(g.NonMesurable):
        g.lire(f,maximum=6)


def test_m135b_rendu_absent_ou_mauvaise_sha_ne_passe_pas_pour_rush(tmp_path):
    m={"schema":1,"lot":"stock","clips":[{"id":"cas","fichier":"rush.mp4","sha256":"0"*64,"provenance":"interne"}]}
    a=banc(m,tmp_path)
    assert a["positifs_evalues"]==0 and a["rappel_des_points_annotes"] is None and not a["critere_stock_mesurable"]
    assert a["clips"][0]["motif"]=="rush_absent"
    (tmp_path/"rush.mp4").write_bytes(b"Rendu voire une autre version")
    assert banc(m,tmp_path)["clips"][0]["motif"]=="sha_incorrecte"


def test_m135b_lot_public_et_partiel_ne_certifie_pas_un_gain_reel(tmp_path,monkeypatch):
    clips=[]
    for i in range(10):
        f=tmp_path/f"{i}.mp4"; f.write_text(str(i))
        clips.append({"id":str(i),"fichier":f.name,"sha256":g.empreinte(f),"provenance":"auxiliaire",
                      "gestes":[{"id":"preuve-1","image":5,"boite":B,"classe":"saut"},{"id":"preuve-2","image":11,"boite":B,"classe":"frappe"}],
                      "droits_essai_confirmes":True,"origine_rush_stock":True,"exhaustif":True})
    monkeypatch.setattr(g,"lire",lambda f:(list(range(15)),[None]*15))
    monkeypatch.setattr(g,"analyser",lambda *x:([{"image":5,"boite":B},{"image":11,"boite":B}],{}))
    m={"schema":1,"lot":"auxiliaire","clips":clips}
    r=banc(m,tmp_path)
    assert r["rappel_des_points_annotes"]==1 and not r["critere_stock_mesurable"]
    m["lot"]="stock"
    assert banc(m,tmp_path)["critere_stock_atteint"]
    clips[0]["exhaustif"]=False
    assert not banc(m,tmp_path)["critere_stock_mesurable"]


def test_m135b_mauvais_chemin_et_doublon_refuses(tmp_path):
    f=tmp_path/"f";f.write_text("x")
    c={"id":"t","fichier":f.name,"sha256":g.empreinte(f),"provenance":"interne"}
    with pytest.raises(g.NonMesurable,match="duplique"):
        banc({"schema":1,"lot":"stock","clips":[c,{**c,"id":"u"}]},tmp_path)
    with pytest.raises(g.NonMesurable,match="hors_lot"):
        banc({"schema":1,"lot":"stock","clips":[{**c,"fichier":"../secret"}]},tmp_path)
