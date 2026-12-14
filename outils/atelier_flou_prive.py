"""Atelier M1-36 : contrôle privé, deux phases, aucun changement de statut."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

from squabot.flou_final import analyser
from outils.banc_flou_final import verdict_temoin


def _gh(route, *, binary=False, dest=None):
    p = subprocess.run(
        ["gh", "api", "-H", "Accept: " + ("application/octet-stream" if binary
                                           else "application/vnd.github+json"), route],
        stdout=dest if binary else subprocess.PIPE, stderr=subprocess.PIPE, timeout=140)
    if p.returncode:
        msg = p.stderr.decode(errors="replace")
        raise ValueError("asset_absent_404" if "(HTTP 404)" in msg else "acces_github_impossible")
    return p.stdout if binary else json.loads(p.stdout)


def telecharger(repo, entree, dest):
    route = f"repos/{repo}/releases/assets/{entree['asset']}"
    info = _gh(route)
    pin = entree.get("sha256")
    if not re.fullmatch(r"[a-f0-9]{64}", pin or ""):
        raise ValueError("empreinte_originale_manquante")
    if (info.get("id") != entree["asset"] or info.get("name") != "video.mp4"
            or info.get("digest") not in (None, "sha256:" + pin)):
        raise ValueError("metadonnees_ne_correspondent_pas_au_rendu")
    taille = info.get("size")
    if not isinstance(taille, int) or not 0 < taille <= 256*1024**2:
        raise ValueError("taille_invalide")
    with dest.open("wb") as f:
        _gh(route, binary=True, dest=f)
    with dest.open("rb") as f:
        h = hashlib.file_digest(f, "sha256").hexdigest()
    if dest.stat().st_size != taille or h != pin:
        raise ValueError("rendu_non_conforme_au_sha")


def planche(dest, sortie, alias):
    """JPEG privés de revue, sans audio ; PTS réels, coordonnées rapportées à la vidéo entière."""
    import cv2
    from PIL import Image, ImageDraw

    sortie.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(dest))
    frames, premier, precedent = [], 0., -1.
    feuille = None
    try:
        while cap.grab():
            t = cap.get(cv2.CAP_PROP_POS_MSEC)/1000
            if not math.isfinite(t) or t <= precedent:
                raise ValueError("pts_non_evaluables")
            precedent = t
            if t >= 90 or len(frames) >= 180:
                raise ValueError("duree_superieure_au_banc")
            if t+.0001 < premier:
                continue
            while premier <= t+.0001:
                premier += .5
            ok, image = cap.retrieve()
            if not ok:
                raise ValueError("image_illisible")
            pos = len(frames) % 12
            page = len(frames)//12 + 1
            if pos == 0:
                feuille = Image.new("RGB",(4*192,3*340),"#20252b")
            pil = Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB))
            pil.thumbnail((180,310))
            x,y = (pos%4)*192,(pos//4)*340
            feuille.paste(pil,(x+(192-pil.width)//2,y))
            ImageDraw.Draw(feuille).text((x+8,y+314),f"{t:.3f} s",fill="white")
            frames.append({"page":page,"case":pos+1,"pts":round(t,6)})
            if pos == 11:
                feuille.save(sortie/f"{alias}-{page:02d}.jpg",quality=82)
        if not frames:
            raise ValueError("aucune_image")
        if len(frames)%12:
            feuille.save(sortie/f"{alias}-{frames[-1]['page']:02d}.jpg",quality=82)
    finally:
        cap.release()
    (sortie/f"{alias}-pts.json").write_text(json.dumps(frames,indent=2)+"\n")
    return len(frames)


def valider(jeu):
    if not isinstance(jeu, list) or len(jeu) != 6:
        raise ValueError("six_temoins_exacts_requis")
    ids, noms = set(), set()
    for l in jeu:
        a, i = l.get("alias"), l.get("asset")
        if not isinstance(a,str) or not re.fullmatch(r"[np][1-3]",a) or type(i) is not int or i <= 0:
            raise ValueError("temoin_invalide")
        if a in noms or i in ids:
            raise ValueError("doublon")
        if l.get("attendu") != ("flou" if a.startswith("p") else "sain"):
            raise ValueError("classe_invalide")
        noms.add(a); ids.add(i)
    if noms != {"p1","p2","p3","n1","n2","n3"}:
        raise ValueError("classes_incompletes")


def est_annote(l):
    """Label humain tracé et lié aux mêmes octets ; pas une prédiction reconvertie en label."""
    a = l.get("annotation") or {}
    if not l.get("sha256") or a.get("sha256") != l.get("sha256") or a.get("via") not in ("rendu", "planche"):
        return False
    if a.get("classe") == "hors_perimetre":
        return bool(a.get("motif")) and l["alias"] == "p3"
    z = a.get("preuve") or {}
    try:
        x,y,X,Y = z["zone"]
        return (a.get("classe") == "grand_flou" and 0 <= x < X <= 1 and 0 <= y < Y <= 1
                and 0 <= z["debut"] <= z["fin"]-.5 and math.isfinite(z["fin"]))
    except (KeyError,TypeError,ValueError):
        return False


def noter(mp4, entree):
    if entree["attendu"] == "flou":
        if not est_annote(entree):
            return {"etat":"annotation_requise"}
        if entree["annotation"]["classe"] == "hors_perimetre":
            return {"etat":"hors_perimetre"}
    r = analyser(mp4, entree.get("plans",()), entree.get("exclus",()))
    decision = ("non_evaluable" if r["etat"] != "observe" else
                "a_revoir" if r["alertes"] else "sans_signal")
    l = dict(entree,preuve=(entree.get("annotation") or {}).get("preuve"))
    return dict(r,decision=decision,concordant=verdict_temoin(dict(r,decision=decision),l))


def bilan(rows):
    n = [r for r in rows if r["alias"].startswith("n")]
    p = [r for r in rows if r["alias"].startswith("p")]
    evaluables = [r for r in p if r.get("etat") != "hors_perimetre"]
    complete = (len(n)==3 and len(p)==3 and len(evaluables)>=2
                and all(r.get("etat")=="observe" for r in n+evaluables))
    return {"complet":complete,"positifs_prevus":3,"positifs_evalues":sum(r.get("etat")=="observe" for r in p),
            "positifs_hors_perimetre":len(p)-len(evaluables),
            "negatifs_evalues":sum(r.get("etat")=="observe" for r in n),
            "cible_3_sur_3":complete and len(evaluables)==3 and
            all(r.get("concordant") is True for r in n+p),
            "verdict":"non_concluant" if not complete or len(evaluables)!=3 else
            ("repere_sur_ce_lot" if all(r.get("concordant") is True for r in n+p) else "echec_sur_ce_lot"),
            "production":"observation_seulement"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--jeu", type=Path, required=True); p.add_argument("--sortie", type=Path, required=True)
    p.add_argument("--phase", choices=("annoter","noter"),required=True); o=p.parse_args()
    repo = os.environ.get("GITHUB_REPOSITORY","")
    if os.environ.get("GITHUB_ACTIONS")!="true" or not re.fullmatch(r"[\w-]+/[\w.-]+",repo):
        p.error("atelier GitHub requis")
    if _gh(f"repos/{repo}").get("private") is not True:
        p.error("dépôt privé requis")
    compose = json.loads(o.jeu.read_text())
    valider(compose)
    o.sortie.mkdir(parents=True,exist_ok=True)
    rows=[]
    with tempfile.TemporaryDirectory() as td:
        mp4 = Path(td)/"essai.mp4"
        for entree in compose:
            a = entree["alias"]
            try:
                if o.phase=="noter" and entree["attendu"]=="flou" and not est_annote(entree):
                    # Vérifie tout de même la disponibilité du témoin certifié dans le lot.
                    telecharger(repo,entree,mp4)
                    resultat={"etat":"annotation_requise"}
                elif o.phase=="noter" and entree["attendu"]=="flou" and entree["annotation"]["classe"]=="hors_perimetre":
                    resultat={"etat":"hors_perimetre"}
                elif o.phase=="annoter" and entree["attendu"]=="sain":
                    # Contrôle d'identité seulement ; pas de diffusion de frames inutiles.
                    telecharger(repo,entree,mp4)
                    resultat={"etat":"octets_verifies"}
                else:
                    telecharger(repo,entree,mp4)
                    if o.phase=="annoter":
                        resultat={"etat":"planche","images":planche(mp4,o.sortie/"planches",a)}
                    else:
                        resultat=noter(mp4,entree)
            except (ValueError,OSError,subprocess.SubprocessError) as e:
                mot=str(e)
                resultat={"etat":"non_evaluable","motif":mot if re.fullmatch(r"[a-z0-9_]+",mot) else type(e).__name__}
            finally:
                mp4.unlink(missing_ok=True)
            rows.append(dict(resultat,alias=a,asset=entree["asset"],sha256=entree.get("sha256")))
    (o.sortie/"rapport.json").write_text(json.dumps(
        {"phase":o.phase,"lignes":rows,**(bilan(rows) if o.phase=="noter" else {"verdict":"non_calcule"})},
        indent=2,ensure_ascii=False)+"\n")
    print(f"Atelier terminé : {len(rows)} entrées ; détails dans l’artefact privé.")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
