"""Repérage expérimental de graphismes ancrés au cadre, sans lecture du texte."""
import functools
import hashlib
import math
import os
from pathlib import Path
import re

MOTIF = "incrustation source persistante et corrigible"
FLAG = "SQUABOT_INCRUSTATIONS"


def mode():
    return os.getenv(FLAG,"")


def aire(b):
    return (b[2]-b[0])*(b[3]-b[1])


def valide(b):
    return isinstance(b,(tuple,list)) and len(b)==4 and all(
        isinstance(x,(int,float)) and math.isfinite(x) for x in b) and (
        0 <= b[0] < b[2] <= 1 and 0 <= b[1] < b[3] <= 1)


def touche(a,b):
    return a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]


def contient(a,b):
    return a[0]<=b[0] and a[1]<=b[1] and a[2]>=b[2] and a[3]>=b[3]


def marge(b,p=.02):
    return (max(0,b[0]-p),max(0,b[1]-p),min(1,b[2]+p),min(1,b[3]+p))


def inspecter(images):
    """Silhouette persistante à ±1 px et décor dont le déplacement est prouvé.

    Le résultat est un candidat graphique, pas une preuve de ce qu'il dit,
    de son origine éditoriale ni de sa licence. Un plan fixe reste non évalué.
    """
    import cv2
    import numpy as np
    ims=list(images)
    if len(ims)<6 or any(im.shape != ims[0].shape for im in ims):
        return {"etat":"non_evaluable","zones":[],"images":len(ims)}
    H,W=ims[0].shape
    if min(H,W)<72:
        return {"etat":"non_evaluable","zones":[],"images":len(ims)}
    noyau=np.ones((3,3),np.uint8)
    es=[cv2.Canny(im,58,126) for im in ims]
    freq=np.mean(np.stack([cv2.dilate(e,noyau)>0 for e in es]),axis=0)
    exact=np.mean(np.stack([e>0 for e in es]),axis=0)
    fixe=((freq>=.91)&(exact>=.72)).astype("uint8")
    fixe[:2]=0; fixe[-2:]=0; fixe[:,:2]=0; fixe[:,-2:]=0
    relie=cv2.morphologyEx(fixe,cv2.MORPH_CLOSE,np.ones((5, min(19, max(7,W//21))|1),np.uint8))
    relie=cv2.dilate(relie,np.ones((3,5),np.uint8))
    _,_,stats,_=cv2.connectedComponentsWithStats(relie)

    def decor_bouge(boite=None):
        masque=np.full((H,W),255,np.uint8)
        if boite is not None:
            x,y,a,b=boite
            masque[max(0,y-8):min(H,b+8),max(0,x-8):min(W,a+8)]=0
        forts=0
        for initial,cible in zip(ims[::2],ims[1::2]):
            pts=cv2.goodFeaturesToTrack(initial,120,.015,7,mask=masque)
            if pts is None or len(pts)<15:
                continue
            nouveaux,st,_=cv2.calcOpticalFlowPyrLK(initial,cible,pts,None,winSize=(23,23),maxLevel=3)
            if nouveaux is None:
                continue
            retour,st2,_=cv2.calcOpticalFlowPyrLK(cible,initial,nouveaux,None,winSize=(23,23),maxLevel=3)
            if retour is None:
                continue
            bons=(st.ravel()>0)&(st2.ravel()>0)&(np.linalg.norm((pts-retour).reshape(-1,2),axis=1)<1.35)
            p,q=pts[bons,0],nouveaux[bons,0]
            if len(p)<12:
                continue
            M,inl=cv2.estimateAffinePartial2D(p,q,ransacReprojThreshold=2.1)
            if inl is None or M is None:
                continue
            ok=inl.ravel()>0
            if ok.sum()<10 or np.mean(ok)<.56 or np.ptp(p[ok,0])<W*.24 or np.ptp(p[ok,1])<H*.22:
                continue
            deplacement=np.median(np.linalg.norm(q[ok]-p[ok],axis=1))
            if deplacement>=max(3.,min(W,H)*.011):
                forts+=1
        if forts>=2:
            return forts
        # Lucas–Kanade décroche sur les zooms/pans d'un événement sportif.
        # Repli SIFT : correspondances distinctes, affine majoritaire et points répartis.
        sift=cv2.SIFT_create(nfeatures=230)
        des=[sift.detectAndCompute(x,masque) for x in ims]
        bf=cv2.BFMatcher()
        forts=0
        for (ka,da),(kb,db) in zip(des[::2],des[1::2]):
            if da is None or db is None or len(db)<2:
                continue
            ms=[r[0] for r in bf.knnMatch(da,db,k=2) if len(r)==2 and r[0].distance<.75*r[1].distance]
            # Une répétition de sièges/panneaux ne doit pas voter plusieurs fois au même point.
            uniques={}
            for m in sorted(ms,key=lambda m:m.distance):
                uniques.setdefault(m.trainIdx,m)
            ms=list(uniques.values())
            if len(ms)<14:
                continue
            p=np.float32([ka[m.queryIdx].pt for m in ms])
            q=np.float32([kb[m.trainIdx].pt for m in ms])
            M,inl=cv2.estimateAffinePartial2D(p,q,ransacReprojThreshold=2.2)
            if M is None or inl is None:
                continue
            ok=inl.ravel()>0
            if ok.sum()<12 or np.mean(ok)<.60 or np.ptp(p[ok,0])<W*.24 or np.ptp(p[ok,1])<H*.22:
                continue
            if np.median(np.linalg.norm(q[ok]-p[ok],axis=1))>=max(3.,min(W,H)*.011):
                forts+=1
        return forts

    zones=[]
    for x,y,w,h,n in sorted(stats[1:],key=lambda z:-z[4])[:24]:
        part=w*h/(W*H)
        if not (.007 <= part <= .42 and w>=W*.105 and h>=8 and .75 <= w/h <= 12):
            continue
        z=fixe[y:y+h,x:x+w]
        if not .05 <= z.mean() <= .58:
            continue
        counts=[np.count_nonzero(e[y:y+h,x:x+w]) for e in es]
        persistance=float(np.sum(z))/max(1,float(np.median(counts)))
        if persistance<.30:
            continue
        boite=tuple(float(v) for v in (x/W,y/H,(x+w)/W,(y+h)/H))
        forts=decor_bouge((x,y,x+w,y+h))
        if forts>=2:
            zones.append({"zone":boite,"part":round(float(part),4),"persistance":round(persistance,3),
                          "comparaisons_decor":forts})
    if not zones and decor_bouge()<2:
        return {"etat":"non_evaluable","zones":[],"images":len(ims)}
    return {"etat":"observe","zones":zones,"images":len(ims)}


@functools.lru_cache(maxsize=8)
def _lire(path, sha):
    import cv2
    cap=cv2.VideoCapture(path)
    try:
        if not cap.isOpened():
            return {"etat":"non_evaluable","zones":[]}
        ims=[]
        f=cap.get(cv2.CAP_PROP_FRAME_COUNT)
        fps=cap.get(cv2.CAP_PROP_FPS)
        if not (math.isfinite(f) and math.isfinite(fps) and f>0 and fps>0):
            return {"etat":"non_evaluable","zones":[]}
        duree=f/fps
        # Analyse du clip entier par échantillonnage, pas une garantie de présence à chaque image.
        for i in range(16):
            t=duree*(i+.25)/16
            cap.set(cv2.CAP_PROP_POS_MSEC,t*1000)
            ok,im=cap.read()
            if not ok: break
            h,w=im.shape[:2]
            k=min(1.,360/max(w,h))
            im=cv2.resize(im,(max(2,round(w*k)),max(2,round(h*k))),interpolation=cv2.INTER_AREA)
            ims.append(cv2.cvtColor(im,cv2.COLOR_BGR2GRAY))
        return dict(inspecter(ims),sha256=sha,duree=duree)
    finally:
        cap.release()


def analyser(path):
    p=Path(path)
    with p.open("rb") as f:
        sha=hashlib.file_digest(f,"sha256").hexdigest()
    return _lire(str(p.resolve()),sha)


def decider(zones, actions=()):
    """Les boîtes d'action doivent être annotées dans le repère du clip original."""
    if not zones:
        return ("garder", None)
    if not actions or not all(valide(b) for b in actions) or not all(valide(b) for b in zones):
        return ("revoir",None)
    zz=[marge(z,.012) for z in zones]
    if any(touche(a,z) for a in actions for z in zz):
        return ("ecarter",None)
    loin_du_centre=(.25,.26,.75,.74)
    if (len(zz)==1 and aire(zones[0])<=.12 and zz[0][3]-zz[0][1]<=.18 and
            not touche(zz[0],loin_du_centre) and min(*zz[0][:2],1-zz[0][2],1-zz[0][3])>.012):
        return ("effacer",zz[0])
    # Garder le plus grand rectangle, sans sacrifier le sujet. Pas de zoom forcé.
    xs=sorted({0.,1.,*(x for z in zz for x in (z[0],z[2]))})
    ys=sorted({0.,1.,*(y for z in zz for y in (z[1],z[3]))})
    choix=[(x,y,X,Y) for x in xs for X in xs if X>x for y in ys for Y in ys if Y>y
           and aire((x,y,X,Y))>=.58 and X-x>=.62 and Y-y>=.62
           and all(contient((x,y,X,Y),marge(a,.02)) for a in actions)
           and all(not touche((x,y,X,Y),z) for z in zz)]
    return ("recadrer",max(choix,key=aire)) if choix else ("ecarter",None)


def filtre(action, b, W,H):
    """Entiers en retrait pour crop, vers l'extérieur pour delogo."""
    if not valide(b) or min(W,H)<32:
        raise ValueError("périmètre invalide")
    if action=="recadrer":
        x,y=math.ceil(b[0]*W/2)*2,math.ceil(b[1]*H/2)*2
        X,Y=math.floor(b[2]*W/2)*2,math.floor(b[3]*H/2)*2
        return f"crop={X-x}:{Y-y}:{x}:{y}"
    if action=="effacer":
        x,y=math.floor(b[0]*W/2)*2,math.floor(b[1]*H/2)*2
        X,Y=math.ceil(b[2]*W/2)*2,math.ceil(b[3]*H/2)*2
        if min(x,y,W-X,H-Y)<2 or Y-y>.19*H:
            raise ValueError("effacement hors garde")
        return f"delogo=x={x}:y={y}:w={X-x}:h={Y-y}:show=0"
    raise ValueError("action inconnue")


ORIGINE = re.compile(r"(?:titre|texte|sous[- ]titre|lettres)\w*.{0,95}(?:de (?:la )?source|d.origine|incrust)",re.I)
PERSISTE = re.compile(r"(?:pendant )?tout\w* (?:le |la |l.)?(?:vid[ée]o|plan|montage|clip)|(?:chaque|tous les) plans?|en permanence|persist",re.I)
DOUTE = re.compile(r"\b(?:pas|aucun\w*|sans|jamais|risque|possible|probablement|semble|nos|notre|propre|panneau|logo|filigrane)\b",re.I)


def motif_ia(problemes):
    """Règle étroite : elle ne touche pas aux motifs graves et ignore les doutes."""
    for p in problemes:
        texte=str(p.get("quoi",""))
        if (p.get("gravite") in ("moyen","conseil") and texte.startswith("(IA)")
                and p.get("contre_verification")=="confirmee" and ORIGINE.search(texte) and PERSISTE.search(texte) and not DOUTE.search(texte)):
            return MOTIF
    return None


def decision_preuve(r, preuve, debut, fin):
    """Application réservée à un titre confirmé sur cette révision, jamais un logo supposé."""
    if r.get("etat")!="observe" or not isinstance(preuve,dict) or not r.get("sha256"):
        return ("revoir",None)
    z,a=preuve.get("zones"), preuve.get("actions")
    if (preuve.get("sha256")!=r["sha256"] or preuve.get("edition_autorisee") is not True
            or preuve.get("nature")!="titre-editeur" or not z or not isinstance(z,list)
            or not all(valide(b) for b in z) or not isinstance(a,list) or not a
            or not all(valide(b) for b in a)):
        return ("revoir",None)
    borne=preuve.get("intervalle")
    if (not isinstance(borne,list) or len(borne)!=2 or not all(isinstance(t,(int,float)) and math.isfinite(t) for t in borne)
            or not 0<=borne[0]<=debut<fin<=borne[1]<=r.get("duree",0)+1e-4):
        return ("revoir",None)
    detections=[b["zone"] for b in r.get("zones",[]) if valide(b.get("zone"))]
    if not all(any(touche(b,x) and aire((max(b[0],x[0]),max(b[1],x[1]),min(b[2],x[2]),min(b[3],x[3])))/
                   min(aire(b),aire(x))>=.65 for x in detections) for b in z):
        return ("revoir",None)
    return decider(z,a)


def indices_veille(meta):
    """Un titre candidat = au moins deux lectures longues et presque égales, au même endroit en haut."""
    from difflib import SequenceMatcher
    import unicodedata

    groupes = []
    for o in meta.get("textes_ecran") or ():
        if not isinstance(o, dict):
            continue
        pos, t = o.get("pos"), o.get("t")
        if (not isinstance(pos, (tuple, list)) or len(pos) != 2 or len(groupes) >= 64
                or not isinstance(t, (int, float)) or not math.isfinite(t) or t < 0
                or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in pos)):
            continue
        x,y = pos
        if not (.08 <= x <= .92 and .025 <= y <= .24):
            continue
        s = unicodedata.normalize("NFKD", str(o.get("texte",""))[:120]).lower()
        s = "".join(c for c in s if c.isalpha())
        if len(s) < 9:
            continue
        proches = [g for g in groupes if abs(g[0][0]-x) <= .045 and abs(g[0][1]-y) <= .035
                   and SequenceMatcher(None, g[1], s, autojunk=False).ratio() >= .78]
        if proches:
            proches[0][2].add(t)
        else:
            groupes.append(((x,y),s,{t}))
    return tuple(g[0] for g in groupes if len(g[2]) >= 2 and max(g[2])-min(g[2]) >= .4)


def zone_veille(rapport, indices):
    """Joindre la lecture de veille à une seule boîte persistante du média local."""
    if rapport.get("etat") != "observe" or not indices:
        return None
    zones = [d["zone"] for d in rapport.get("zones", ()) if valide(d.get("zone"))]
    cibles = [z for z in zones if z[1] <= .20 and z[3] <= .32 and z[2]-z[0] >= .25
              and (z[2]-z[0]) >= 2*(z[3]-z[1])
              and any(z[0]+.02 < x < z[2]-.02 and z[1] < y < z[3] for x,y in indices)]
    return cibles[0] if len(cibles) == 1 else None


def actions_suivies(f, debut, fin):
    """Toute la fenêtre doit avoir une piste principale ; garder aussi les sujets voisins et ballons lus."""
    from . import suivi
    d = fin - debut
    if not 0 < d <= 12 or os.environ.get("SQUABOT_SUIVI") == "0":
        return ()
    try:
        lecture = suivi.suivre(f, debut, d, par_seconde=10, adaptatif=False)
        piste = suivi.sujet(lecture)
    except (OSError, RuntimeError, ValueError):
        return ()
    if not piste or lecture.get("coupes"):
        return ()
    points = [p for p in piste["points"] if p[5] >= .30]
    if (not points or points[0][0] > .07 or d-points[-1][0] > .201
            or any(b[0]-a[0] > .15 for a,b in zip(points,points[1:]))):
        return ()
    for ligne in lecture.get("brut", ()):
        for classe,x,y,w,h,c in ligne:
            if c >= .30 and (classe=="ballon" or classe in suivi.ANIMES and w*h>=.012):
                points.append((0,x,y,w,h,c))
    boites=[(max(0,x-w/2),max(0,y-h/2),min(1,x+w/2),min(1,y+h/2)) for _,x,y,w,h,_ in points]
    return boites if all(valide(b) for b in boites) else ()


def recadrage_veille(zone, actions):
    """Exclure la bande du titre du haut, sans effacer ni rogner le sujet."""
    if not valide(zone) or not actions:
        return None
    bas = marge(zone,.018)[3]
    cadre = (0.,bas,1.,1.)
    if bas > .34 or not all(valide(a) and contient(cadre,marge(a,.025)) for a in actions):
        return None
    return cadre
