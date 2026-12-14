"""Banc local M1-35b. Ne télécharge aucun rush et n'écrit aucune preuve de production."""
import argparse
import json
from pathlib import Path
import re
import time

from squabot import gestes_observation as g


def banc(manifeste, dossier):
    if not isinstance(manifeste,dict) or manifeste.get("schema")!=1 or manifeste.get("lot") not in {"stock","auxiliaire"}:
        raise g.NonMesurable("schema_manifeste")
    cas=manifeste.get("clips")
    if not isinstance(cas,list) or not cas or len(cas)>30:
        raise g.NonMesurable("taille_lot")
    root=Path(dossier).resolve()
    ids=set();sha_vus=set();sortie=[]
    for c in cas:
        if not isinstance(c,dict) or not all(isinstance(c.get(k),str) and c[k] for k in ("id","fichier","sha256","provenance")):
            raise g.NonMesurable("identite_source")
        ident=c["id"];sha=c["sha256"]
        if ident in ids or sha in sha_vus or not re.fullmatch(r"[a-f0-9]{64}",sha):
            raise g.NonMesurable("source_dupliquee_ou_sha_invalide")
        ids.add(ident);sha_vus.add(sha)
        f=(root/c["fichier"]).resolve()
        if not f.is_relative_to(root):
            raise g.NonMesurable("fichier_hors_lot")
        detail={"id":ident};t=time.monotonic()
        try:
            if not f.is_file():
                raise g.NonMesurable("rush_absent")
            if g.empreinte(f)!=sha:
                raise g.NonMesurable("sha_incorrecte")
            pts, images=g.lire(f)
            if g.empreinte(f)!=sha:
                raise g.NonMesurable("rush_modifie")
            if "gestes" not in c:
                raise g.NonMesurable("labels_absents")
            preds, diag=g.analyser(pts,images)
            score=g.evaluer(c["gestes"],preds,len(images),negatifs=c.get("negatifs",()),exhaustif=c.get("exhaustif") is True)
            detail.update(etat="mesure",sha256=sha,images=len(images),pts=[pts[0],pts[-1]],
                          candidats=preds,diagnostic=diag,score=score)
        except (g.NonMesurable,OSError) as e:
            detail.update(etat="non_mesurable",motif=str(e) if isinstance(e,g.NonMesurable) else type(e).__name__)
        detail["secondes_cpu_mur"]=round(time.monotonic()-t,4)
        sortie.append(detail)
    n=sum(x["etat"]=="mesure" for x in sortie)
    scores=[x["score"] for x in sortie if "score" in x]
    tp=sum(x["retrouves"] for x in scores); gt=sum(x["positifs"] for x in scores)
    exhaustif=all(x["exhaustif"] for x in scores) and n==len(cas)
    complet=(manifeste["lot"]=="stock" and n==len(cas)==10 and exhaustif
             and all(2<=x["positifs"]<=3 for x in scores)
             and all(c.get("origine_rush_stock") is True and c.get("droits_essai_confirmes") is True for c in cas))
    rappel=tp/gt if gt else None
    max_faux=max((x["faux_controles"] for x in scores),default=0) if exhaustif else None
    return {"schema":1,"methode":g.VERSION,"lot":manifeste["lot"],"rushes_demandes":len(cas),
            "rushes_mesures":n,"positifs_evalues":gt,"retrouves":tp,"rappel_des_points_annotes":rappel,
            "faux_sur_controles":sum(x["faux_controles"] for x in scores),
            "candidats_hors_controles":sum(x["non_juges"] for x in scores),
            "max_fausse_alerte_par_rush":max_faux,
            "critere_stock_mesurable":complet,
            "critere_stock_atteint":bool(complet and rappel is not None and rappel>=.8 and max_faux<=1),
            "clips":sortie}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifeste",type=Path);p.add_argument("dossier",type=Path)
    a=p.parse_args()
    r=banc(json.loads(a.manifeste.read_text()),a.dossier)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False))
