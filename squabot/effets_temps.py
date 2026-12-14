"""Calques de laboratoire liés au montage: repère du rendu, à 30 images/s."""
import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

W, H, FPS = 1080, 1920, 30
NOMS = ("viseur-de-suivi", "mots-chocs")


def _n(v):
    return type(v) in (int, float) and math.isfinite(v)


def _touche(a, b, marge=0):
    x, y, w, h = a
    X, Y, Wb, Hb = b
    return x < X+Wb+marge and x+w > X-marge and y < Y+Hb+marge and y+h > Y-marge


def _inside(x,y,w,h):
    return x >= 6 and y >= 6 and x+w <= W-6 and y+h <= H-6


def boite(t, points, coupes):
    """Interpolation bornée, exclusivement entre mesures fiables du même plan."""
    for p, q in zip(points, points[1:]):
        a, b = p[0], q[0]
        if not a <= t < b:
            continue
        if not 0 < b-a <= .205 or any(a < c <= b for c in coupes):
            return None
        d = (t-a)/(b-a)
        v = [(1-d)*x+d*y for x,y in zip(p[1:5],q[1:5])]
        return tuple(v)
    return None


def viseur(piste, coupes, protections):
    """Une position par image. Le centre et les quatre bords du sujet restent libres."""
    points=[]
    for p in (piste or {}).get("points", ()):
        if len(p)<6 or not all(map(_n,p[:6])):
            raise ValueError("piste invalide")
        t,x,y,w,h,s=p[:6]
        if t<0 or not (0<=x<=1 and 0<=y<=1 and 0<w<=1 and 0<h<=1 and 0<=s<=1):
            raise ValueError("point hors domaine")
        if s>=.24:
            points.append((t,x,y,w,h))
    if any(p[0]>=q[0] for p,q in zip(points,points[1:])):
        raise ValueError("horloge de piste non croissante")
    if any(not _n(c) or c<0 for c in coupes):
        raise ValueError("coupe non horodatée")
    out=[]
    for i, faces in enumerate(protections):
        v=boite(i/FPS,points,coupes)
        if not v:
            out.append(None); continue
        cx,cy,w,h=v
        dx,dy=round(cx*W),round(cy*H)
        w0=max(math.ceil(.14*W),math.ceil(w*W)+30)
        h0=max(106,math.ceil(h*H)+30)
        if w0>math.floor(.28*W) or h0>845:
            out.append(None); continue
        x=dx-w0//2; y=dy-h0//2
        lx=x; ly=y-98
        if ly<10: ly=y+h0+12
        lw,lh=172,86
        edges=[(x,y,w0,4),(x,y+h0-4,w0,4),(x,y,4,h0),(x+w0-4,y,4,h0)]
        if (not _inside(x,y,w0,h0) or not _inside(lx,ly,lw,lh)
                or any(_touche(r,f,10) for r in edges+[(lx,ly,lw,lh)] for f in faces)):
            out.append(None); continue
        out.append([x,y,w0,h0,lx,ly])
    return out


def mots_chocs(mots, duree, protections):
    """Horloge de la voix: ne pas redistribuer artificiellement des mots hors cadence."""
    from .atelier_effets import place_hors_visages
    if not isinstance(mots,list) or not 3<=len(mots)<=5:
        raise ValueError("3 à 5 mots horodatés exigés")
    ligne=[]
    for item in mots:
        if not isinstance(item,dict):
            raise ValueError("mot non horodaté")
        mot=item.get("w")
        a,b=item.get("s"),item.get("e")
        if not (_n(a) and _n(b) and 0<=a<b<=duree+1e-6
                and isinstance(mot,str) and 2<=len(mot.strip())<=13
                and re.fullmatch(r"[\wÀ-ÿ’'!?-]+",mot.strip()) and mot.strip()[0].isalpha()):
            raise ValueError("mot, intervalle ou durée hors limites")
        t,z=round(a*FPS),round(b*FPS)
        if z<=t:
            raise ValueError("mot invisible à 30 images/s")
        if ligne and not .149<=a-ligne[-1]["s"]<=.201:
            raise ValueError("cadence vocale incompatible")
        ligne.append({"mot":mot.strip().upper(),"s":a,"t":t,"fin":z})
    for j in range(len(ligne)-1):
        ligne[j]["fin"]=ligne[j+1]["t"]
    dernier=ligne[-1]
    if not .149<=mots[-1]["e"]-dernier["s"]<=.23:
        raise ValueError("le dernier mot ne laisse pas le temps à l’impact")
    if dernier["fin"]>len(protections):
        raise ValueError("visages non évalués jusqu’au dernier mot")
    toutes=[b for fs in protections[ligne[0]["t"]:dernier["fin"]] for b in fs]
    # Hauteur complète max du mot même à 125%; une seule position sur toute la rafale.
    place=place_hors_visages(toutes,haut=0,hauteur=248,marge=154,plus_grande=1.,stricte=True)
    if not place or place[1]<.999:
        return None
    return {"mots":ligne,"y":place[0]+124}


def lire_video(video):
    """Les positions et les visages doivent être mesurés sur le même rendu portrait."""
    import cv2
    from .placement import visages
    cap=cv2.VideoCapture(str(video))
    try:
        if not cap.isOpened() or abs(cap.get(cv2.CAP_PROP_FPS)-FPS)>.001:
            raise ValueError("source à 30 images/s requise")
        w,h=int(cap.get(3)),int(cap.get(4))
        n=round(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not (w>0 and h>0 and w*16==h*9 and 22<=n<=240):
            raise ValueError("source portrait 9:16 de 0,73 à 8 s requise")
        protections=[]
        for _ in range(n):
            ok,im=cap.read()
            if not ok:
                raise ValueError("vidéo tronquée")
            fr=cv2.resize(im,(W,H),interpolation=cv2.INTER_AREA)
            protections.append(visages(fr,strict=True))
        return n/FPS,protections
    finally:
        cap.release()


def donnees(nom, params, video):
    duree,faces=lire_video(video)
    if nom=="viseur-de-suivi":
        from . import suivi
        # Pas de téléchargement de poids implicite depuis l'atelier.
        if suivi._SESSION[0] is None:
            import os
            base=Path(os.getenv("SQUABOT_MODELES") or Path.home()/".cache/squabot-modeles")
            poids=base/"yolox_tiny.onnx"
            if not poids.is_file() or poids.stat().st_size<5_000_000:
                raise ValueError("préparer le suivi local avant rendu")
        s=suivi.suivre(video,0,duree,par_seconde=10,adaptatif=False)
        p=suivi.sujet(s)
        if not p:
            return duree,None
        etiqu=params.get("etiquette")
        if not isinstance(etiqu,str) or not re.fullmatch(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9 -]{0,10}",etiqu):
            raise ValueError("étiquette courte requise")
        trame=viseur(p,s.get("coupes",()),faces)
        return duree,{"trame":trame,"etiquette":etiqu.upper()} if any(trame) else None
    return duree,mots_chocs(params.get("mots"),duree,faces)


def rendre(gabarit, params, video, sortie, couleur, *, rapport=None):
    """Rendu local sur vidéo réelle. Le laboratoire ne touche jamais au chemin standard."""
    from . import atelier_effets as ae
    from .habillage_html import outil, ICI
    nom=gabarit.get("nom")
    if nom not in NOMS or not re.fullmatch(r"#[a-fA-F0-9]{6}",str(couleur)):
        return None
    if not gabarit.get("laboratoire") or not video or not Path(video).is_file():
        return None
    try:
        duree,cues=donnees(nom,params,Path(video))
    except (RuntimeError,ValueError):
        return None
    if not cues:
        return None
    outils=outil()
    if outils is None:
        return None
    nm=outils/"node_modules"
    sortie=Path(sortie).resolve()
    if sortie.exists():
        return None
    with tempfile.TemporaryDirectory(prefix="effet-temps-",dir=sortie.parent) as td:
        d=Path(td)
        shutil.copy(nm/"gsap/dist/gsap.min.js",d/"gsap.min.js")
        shutil.copy(ICI/"polices/InterDisplay-Black.otf",d/"police.otf")
        j=json.dumps(cues,ensure_ascii=False,separators=(",",":"))
        (d/"index.html").write_text(ae.remplir(gabarit["html"],{"donnees":j},duree,couleur),encoding="utf-8")
        mov=d/"calque.mov"
        cmd=[str(nm/".bin/hyperframes"),"render",str(d),"-o",str(mov),"-f","30","--quiet","--format","mov"]
        r=subprocess.run(cmd,cwd=outils,capture_output=True,timeout=480)
        if r.returncode or not mov.is_file():
            return None
        sav=d/"compose.mp4"
        vf=f"[0:v]scale={W}:{H},setsar=1[bg];[bg][1:v]overlay=shortest=1[v]"
        f=["ffmpeg","-v","error","-y","-filter_complex_threads","1","-i",str(video),"-i",str(mov),
           "-filter_complex",vf,"-map","[v]","-map","0:a?","-c:v","libx264","-c:a","aac",
           "-pix_fmt","yuv420p","-crf","17","-shortest",str(sav)]
        if subprocess.run(f,capture_output=True,timeout=240).returncode or not sav.is_file():
            return None
        sav.replace(sortie)
    if rapport is not None:
        Path(rapport).write_text(json.dumps(cues,ensure_ascii=False)+"\n",encoding="utf-8")
    return sortie
