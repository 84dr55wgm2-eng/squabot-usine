"""Calques de laboratoire liés au montage: repère du rendu, à 30 images/s."""
from collections import deque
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


def coins(w,h):
    return round(.18*w),round(.18*h)


def viseur(piste, coupes, protections, *, etiquette=False):
    """Boîte causale : au plus deux images de retard, rien emprunté au futur."""
    points={}
    precedent=-1
    for p in (piste or {}).get("points", ()):
        if len(p)<6 or not all(map(_n,p[:6])):
            raise ValueError("piste invalide")
        t,x,y,w,h,s=p[:6]
        if t<0 or not (0<=x<=1 and 0<=y<=1 and 0<w<=1 and 0<h<=1 and 0<=s<=1):
            raise ValueError("point hors domaine")
        im=round(t*FPS)
        if abs(t-im/FPS)>.001 or im<=precedent:
            raise ValueError("horloge de piste non alignée ou non croissante")
        precedent=im
        if s>=.24:
            points[im]=(x-.58*w,y-.58*h,x+.58*w,y+.58*h)
    if any(not _n(c) or c<0 for c in coupes):
        raise ValueError("coupe non horodatée")
    coupes={round(c*FPS) for c in coupes}
    hist=deque(maxlen=5)
    dernier=None
    age=3
    out=[]
    for i, faces in enumerate(protections):
        if i in coupes:
            hist.clear()
            dernier=None
        if i in points:
            dernier=points[i]
            age=0
        else:
            age+=1
        if dernier is None or age>2:
            hist.clear()
            out.append(None)
            continue
        hist.append(dernier)
        a,b,A,B=[sum(v)/len(hist) for v in zip(*hist)]
        # Lissage sans rogner la dernière boîte : on élargit l'enveloppe décélérée plutôt que couper le sujet.
        l,t,r,z=dernier
        x,y=math.floor(min(a,l)*W),math.floor(min(b,t)*H)
        w,h=math.ceil(max(A,r)*W)-x,math.ceil(max(B,z)*H)-y
        qx,qy=coins(w,h)
        if qx<6 or qy<6 or not _inside(x,y,w,h):
            out.append(None); continue
        bords=[(X-5,Y-5,qx+10,10) for X in (x,x+w-qx) for Y in (y,y+h)]
        bords += [(X-5,Y-5,10,qy+10) for X in (x,x+w) for Y in (y,y+h-qy)]
        if any(_touche(r,f,10) for r in bords for f in faces):
            out.append(None); continue
        lx=ly=None
        if etiquette:
            for Y in (y-98,y+h+12):
                if _inside(x,Y,172,86) and not any(_touche((x,Y,172,86),f,10) for f in faces):
                    lx,ly=x,Y
                    break
        out.append([x,y,w,h,lx,ly,qx,qy,age])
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
    return {"mots":ligne,"x":W//2,"y":place[0]+124}


def lire_video(video, mesures=None):
    """Les positions et les visages doivent être mesurés sur le même rendu portrait."""
    import cv2
    from .placement import visages
    from . import suivi
    cap=cv2.VideoCapture(str(video))
    try:
        if not cap.isOpened() or abs(cap.get(cv2.CAP_PROP_FPS)-FPS)>.001:
            raise ValueError("source à 30 images/s requise")
        w,h=int(cap.get(3)),int(cap.get(4))
        n=round(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not (w>0 and h>0 and w*16==h*9 and 22<=n<=240):
            raise ValueError("source portrait 9:16 de 0,73 à 8 s requise")
        protections=[]
        hist=None
        for im_id in range(n):
            ok,im=cap.read()
            if not ok:
                raise ValueError("vidéo tronquée")
            fr=cv2.resize(im,(W,H),interpolation=cv2.INTER_AREA)
            protections.append(visages(fr,strict=True))
            if mesures is not None:
                mini=suivi._histogramme(im)
                if hist is not None and float(abs(mini-hist).sum())/2 >= suivi.ECART_COUPE:
                    mesures["coupes"].append(im_id/FPS)
                if im_id%2==0 or (mesures["coupes"] and mesures["coupes"][-1]==im_id/FPS):
                    det,*_=suivi._regarder_image(im,mini=mini)
                    mesures["vues"].append((im_id/FPS,det))
                hist=mini
        return n/FPS,protections
    finally:
        cap.release()


def donnees(nom, params, video):
    if nom=="viseur-de-suivi":
        from . import suivi
        # Ne pas télécharger un modèle pendant un rendu de laboratoire.
        if suivi._SESSION[0] is None:
            import os
            base=Path(os.getenv("SQUABOT_MODELES") or Path.home()/".cache/squabot-modeles")
            poids=base/"yolox_tiny.onnx"
            if not poids.is_file() or poids.stat().st_size<5_000_000:
                raise ValueError("préparer le suivi local avant rendu")
        etiqu=params.get("etiquette")
        if etiqu is None or (isinstance(etiqu,str) and not etiqu.strip()):
            etiqu=""
        elif not isinstance(etiqu,str) or not re.fullmatch(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9 -]{0,10}",etiqu.strip()):
            raise ValueError("étiquette courte invalide")
        mesures={"vues":[],"coupes":[]}
        duree,faces=lire_video(video,mesures)
        vues=mesures["vues"]
        p=suivi.sujet({"pistes":suivi._associer(vues),"instants":[t for t,_ in vues]})
        if not p:
            return duree,None
        trame=viseur(p,mesures["coupes"],faces,etiquette=bool(etiqu))
        return duree,{"trame":trame,"etiquette":etiqu.strip().upper()} if any(trame) else None
    duree,faces=lire_video(video)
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
