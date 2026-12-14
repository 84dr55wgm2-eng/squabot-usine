import hashlib
from pathlib import Path
import cv2
import numpy as np
import pytest
import yaml

from outils import atelier_flou_prive as a


def jeu():
    return [dict(alias=f"{prefix}{i}",asset=offset+i,attendu=type)
            for prefix,offset,type in (("p",0,"flou"),("n",3,"sain")) for i in (1,2,3)]


def test_jeu_ferme():
    rows=jeu()
    a.valider(rows)
    with pytest.raises(ValueError,match="doublon"):
        a.valider(rows[:-1]+[dict(rows[-1],asset=rows[-2]["asset"])])
    with pytest.raises(ValueError,match="classe"):
        a.valider(rows[:-1]+[dict(rows[-1],attendu="flou")])


def test_annotation_sha_et_perimetre():
    l=dict(jeu()[0],sha256="b"*64)
    assert not a.est_annote(l)
    z=dict(sha256=l["sha256"],via="planche",classe="grand_flou",
           preuve=dict(debut=1.,fin=2.,zone=[.1,.2,.8,.9]))
    assert a.est_annote(dict(l,annotation=z))
    assert not a.est_annote(dict(l,annotation=dict(z,sha256="a"*64)))
    hors=dict(z,classe="hors_perimetre",motif="caractères seulement")
    assert not a.est_annote(dict(l,annotation=hors))
    assert a.est_annote(dict(l,alias="p3",annotation=hors))


def test_un_absent_ne_peut_pas_passer():
    rows=[dict(l,etat="observe",concordant=True) for l in jeu()]
    assert a.bilan(rows)["cible_3_sur_3"]
    rows[2]["etat"]="hors_perimetre"
    assert a.bilan(rows)["verdict"]=="non_concluant"
    rows[-1]["etat"]="non_evaluable"
    assert a.bilan(rows)["complet"] is False


def test_echec_empreinte(tmp_path,monkeypatch):
    f=tmp_path/"tmp.mp4"; raw=b"rendu test"; pin=hashlib.sha256(raw).hexdigest()
    def gh(route, binary=False, dest=None):
        assert route.endswith("/assets/123")
        if binary:
            dest.write(raw)
        else:
            return {"id":123,"name":"video.mp4","size":len(raw),"digest":None}
    monkeypatch.setattr(a,"_gh",gh)
    a.telecharger("a/b",{"asset":123,"sha256":pin},f)
    with pytest.raises(ValueError,match="rendu_non_conforme"):
        a.telecharger("a/b",{"asset":123,"sha256":"0"*64},f)


def test_404_sans_url_ni_repli(monkeypatch,tmp_path):
    import subprocess
    def run(*aa,**kw):
        return subprocess.CompletedProcess(aa,1,b"",b"gh: Not Found (HTTP 404) https://prive")
    monkeypatch.setattr(a.subprocess,"run",run)
    with pytest.raises(ValueError,match=r"^asset_absent_404$"):
        a.telecharger("a/b",{"asset":5},tmp_path/"t.mp4")


def test_planche_vrai_decodage_et_pts(tmp_path):
    f=tmp_path/"src.avi"; out=tmp_path/"out"
    w=cv2.VideoWriter(str(f),cv2.VideoWriter_fourcc(*"MJPG"),24,(96,160))
    assert w.isOpened()
    for i in range(25):
        w.write(np.full((160,96,3),i,np.uint8))
    w.release()
    assert a.planche(f,out,"p2")==3
    assert sorted(x.name for x in out.iterdir())==["p2-01.jpg","p2-pts.json"]


def test_workflow_prive_manuel_pas_de_jeton_write():
    payload=yaml.safe_load(Path(".github/workflows/banc-flou-prive.yml").read_text())
    assert payload[True].keys()=={"workflow_dispatch"}
    assert payload["permissions"]=={"contents":"read"}
    assert payload["jobs"]["banc"]["if"]=="github.event.repository.private == true"
    assert all("upload" not in s.get("run","") for s in payload["jobs"]["banc"]["steps"])
