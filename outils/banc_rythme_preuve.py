"""Banc A/B local (fonds vidéo) : rend la vraie fonction vertical, puis vérifie des images décodées."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import re

from squabot import fabrique as f, rythme_preuve as rp


def image_a(chemin, t):
    import cv2
    cap = cv2.VideoCapture(str(chemin))
    cap.set(cv2.CAP_PROP_POS_FRAMES, round(t*f.FPS))
    ok, img = cap.read()
    cap.release()
    if not ok: raise ValueError("image non décodable")
    return img


def zoom_observe(base, test):
    """Compare des recadrages réellement décodés. Abstention si l'image n'est pas discriminante."""
    import cv2
    import numpy as np
    a, b = [cv2.cvtColor(cv2.resize(im, (96, 170)), cv2.COLOR_BGR2GRAY).astype(np.float32) for im in (base, test)]
    h,w = a.shape
    # La région centrale minimise les variations de bord et les aplats de l'encodage.
    centre = np.s_[20:-20, 12:-12]
    if np.std(a[centre]) < 9: return None
    scores = []
    for k in range(100, 123):
        cx, cy = w/2, h/2
        sx, sy = w*50/k, h*50/k
        mat = np.array([[100/k,0,cx-sx],[0,100/k,cy-sy]], dtype=np.float32)
        im = cv2.warpAffine(a, mat, (w,h), flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP)
        rho = float(cv2.matchTemplate(im[centre], b[centre], cv2.TM_CCOEFF_NORMED)[0,0])
        scores.append((rho, k/100))
    rho,z = max(scores)
    return z if rho >= .90 else None


def planche(chemin, ordre, ts):
    from PIL import Image, ImageDraw
    step, ww, hh = 164, 144, 256
    out = Image.new("RGB",(step * len(ts), 38 + (hh+27)*2), "#191919")
    draw = ImageDraw.Draw(out)
    for i, (label, fichier) in enumerate(ordre):
        y = 38 + i*(hh+27)
        for j,t in enumerate(ts):
            im = image_a(fichier,t)
            img = Image.fromarray(im[:,:,::-1]).resize((ww,hh))
            x=j*step+10
            out.paste(img,(x,y))
            draw.text((x,y+hh+4),f"{label}  {t:.2f} s",fill="white")
    draw.text((10, 10),"A/B | meme source, cadre de base et temps d'image",fill="white")
    out.save(chemin,quality=84,optimize=True)


def run(cas, dossier):
    f.W, f.H = 288,512  # proxy de banc, ratio de sortie identique
    os.environ["SQUABOT_SUIVI"] = "0"  # comparaison du rythme, pas benchmark du suivi
    dossier.mkdir(parents=True,exist_ok=True)
    sorties=[]
    for i,c in enumerate(cas):
        src, d, b = Path(c["source"]), float(c["duree"]), float(c["debut"])
        rep = dossier/f"cas-{i+1:02}"; rep.mkdir(exist_ok=True)
        preuve = {rp.empreinte(src): c["evenements"]}
        choix={"debut":b,"centre":[.5,.5],"cale":True,"rappel":True,"remplir":True}
        def produire(suffix, opts):
            dst=rep/suffix; dst.mkdir(exist_ok=True)
            f.DEJA_VU.clear()
            return f.vertical(src,dst,{**choix,**opts},d)
        old=produire("ancien",{})
        new=produire("regie",{"_registre_rythme":preuve})
        bare=produire("reference",{"rythme":False})
        m=f.PLANS_REGIE[new]
        if abs(m["mapping"]["debut"] - f.ORIGINE[old][1]) > 1e-4 or abs(m["mapping"]["debut"] - f.ORIGINE[bare][1]) > 1e-4:
            raise ValueError("variantes non comparables : départs différents")
        rows=rp.verifier_montage([{"_id":"A","_sous":[{"cle":"A.0","debut":0.,"fin":d}]}],{"A.0":(new,"")},f.PLANS_REGIE,f.FPS)
        ts=c["echantillons"]
        z=[]
        for t in ts:
            fond=image_a(bare,t)
            prev=zoom_observe(fond,image_a(old,t)); after=zoom_observe(fond,image_a(new,t))
            z.append({"t":t,"ancien":prev,"regie":after})
        filtre=f.rythme(d,f"{src.stem}{m['mapping']['debut']:g}")
        anciens=[float(p) for p in re.findall(r"lt\(on/\d+,([0-9.]+)\)",filtre)]
        variantes=[old,new]; random.Random(872 + i).shuffle(variantes)
        planche(dossier/f"planche-{i+1:02}.jpg",list(zip(("A","B"),variantes)),ts)
        sorties.append({"planche":f"planche-{i+1:02}.jpg","sha256":rp.empreinte(src),"coupe_legacy":anciens,
                        "preuve": rows[0], "zoom_decode":z,"cle": "A" if variantes[0] == new else "B",
                        "fichiers_decodes":[hashlib.sha256(Path(x).read_bytes()).hexdigest() for x in variantes]})
    (dossier/"resultats.json").write_text(json.dumps(sorties,indent=2)+"\n")
    return sorties


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("cas",type=Path); p.add_argument("dossier",type=Path)
    a=p.parse_args()
    run(json.loads(a.cas.read_text())["cas"],a.dossier)
