"""M1-35b : candidats de mouvement avec mouvement caméra retranché.

Sort une localisation et un numéro d'image effectivement décodée, jamais une
identité, une action sémantique, une preuve de coupe ni une consigne de zoom.
"""
import hashlib
import math
from pathlib import Path
import re
import subprocess

W, H, MAX_IMAGES = 256, 144, 1250
STAMPS = re.compile(rb"Parsed_showinfo[^\r\n]*?\bn:\s*(\d+)\s+pts:\s*-?\d+\s+pts_time:\s*([0-9.eE+-]+)")
VERSION = "lk-fond-affine-v1"


class NonMesurable(ValueError):
    """Les octets, images ou PTS ne permettent pas une mesure comparable."""


def _numero(x):
    return type(x) in (float,int) and math.isfinite(x)


def _boite(x):
    return (isinstance(x, (list, tuple)) and len(x) == 4 and all(map(_numero,x))
            and 0 <= x[0] < x[2] <= 1 and 0 <= x[1] < x[3] <= 1)


def empreinte(chemin):
    with Path(chemin).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def lire(chemin, maximum=MAX_IMAGES):
    """Décodage sans fps forcé. Numéro dans l'ordre d'affichage, originel, hors audio."""
    import numpy as np
    if type(maximum) is not int or not 1 <= maximum <= MAX_IMAGES:
        raise NonMesurable("limite_images")
    f = Path(chemin).resolve()
    if not f.is_file() or not 0 < f.stat().st_size <= 160*1024*1024:
        raise NonMesurable("source_locale_hors_budget")
    cmd = ["ffmpeg", "-nostdin", "-nostats", "-v", "info", "-threads", "2", "-filter_threads", "1",
           "-i", str(f), "-map", "0:v:0", "-an", "-sn", "-dn",
           "-vf", f"scale={W}:{H}:flags=area,format=gray,showinfo",
           "-frames:v", str(maximum+1), "-fps_mode", "passthrough", "-threads", "1", "-f", "rawvideo", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=28, check=True)
    except (OSError,subprocess.SubprocessError) as e:
        raise NonMesurable("decodage_"+type(e).__name__) from e
    n, reste = divmod(len(r.stdout), W*H)
    npts = STAMPS.findall(r.stderr)
    if reste or not 1 <= n <= maximum:
        raise NonMesurable("image_absente_ou_budget")
    if [int(i) for i,_ in npts] != list(range(n)):
        raise NonMesurable("pts_non_apparies")
    pts = [float(t) for _,t in npts]
    if not all(map(math.isfinite,pts)) or any(b<=a for a,b in zip(pts,pts[1:])):
        raise NonMesurable("pts_non_monotones")
    return [t-pts[0] for t in pts], np.frombuffer(r.stdout,np.uint8).reshape(n,H,W)


def _cluster(p, q, norm, temps):
    import numpy as np
    if len(p)<3:
        return []
    rho = 19.0
    proximite = np.linalg.norm(p[:,None] - p[None,:],axis=2) <= rho
    reste=set(range(len(p)))
    out=[]
    while reste:
        seed=min(reste); reste.remove(seed)
        pile=[seed]; groupe=[seed]
        while pile:
            k=pile.pop()
            voisins=[i for i in np.flatnonzero(proximite[k]) if i in reste]
            reste.difference_update(voisins); pile.extend(voisins); groupe.extend(voisins)
        if len(groupe)<3:
            continue
        coord = np.concatenate([p[groupe],q[groupe]])
        lo=np.maximum(coord.min(axis=0)-[12,13], [0,0]); hi=np.minimum(coord.max(axis=0)+[12,13], [W,H])
        box=(float(lo[0]/W),float(lo[1]/H),float(hi[0]/W),float(hi[1]/H))
        if not _boite(box) or (box[2]-box[0])*(box[3]-box[1]) > .42:
            continue
        # Normaliser la vitesse par une base 70 ms. Les intervalles trop
        # espacés ne sont jamais interpolés pour produire un score.
        gain=min(1.5,max(.6,.07/temps))
        score=float(np.median(norm[groupe]))*math.sqrt(min(12,len(groupe)))*gain
        out.append((score,box))
    return sorted(out,reverse=True)[:2]


def _champ(a,b,dt):
    import cv2
    import numpy as np
    if not .025<=dt<=.14:
        return [],"ecart_pts"
    if float(cv2.absdiff(a,b).mean())>32:
        return [],"rupture_image"
    masque=np.zeros_like(a);masque[10:125,7:249]=255
    pts=cv2.goodFeaturesToTrack(a,160,.012,4,mask=masque)
    if pts is None or len(pts)<18:
        return [],"fond_peu_texture"
    suit,ok,_=cv2.calcOpticalFlowPyrLK(a,b,pts,None,winSize=(17,17),maxLevel=2)
    if suit is None or ok is None:
        return [],"flot_indisponible"
    actifs=ok.ravel().astype(bool)
    if not actifs.any():
        return [],"flot_indisponible"
    p=pts.reshape(-1,2)[actifs];q=suit.reshape(-1,2)[actifs]
    rev,ok,_=cv2.calcOpticalFlowPyrLK(b,a,q.reshape(-1,1,2),None,winSize=(17,17),maxLevel=2)
    if rev is None or ok is None:
        return [],"flot_indisponible"
    st=ok.ravel().astype(bool)&(np.linalg.norm(rev.reshape(-1,2)-p,axis=1)<=1.25)
    p=p[st];q=q[st]
    if len(p)<18:
        return [],"suivi_incoherent"
    modele,masque_consensus=cv2.estimateAffinePartial2D(p,q,method=cv2.RANSAC,ransacReprojThreshold=1.2,maxIters=140,confidence=.99)
    if modele is None or masque_consensus is None:
        return [],"fond_non_attribuable"
    bon=masque_consensus.ravel().astype(bool)
    quadrants={(int(x>=W/2),int(y>=H/2)) for x,y in p[bon]}
    if len(quadrants)<3 or bon.sum()<max(14,.40*len(p)):
        return [],"fond_non_attribuable"
    d=np.linalg.norm(q-cv2.transform(p[None],modele)[0],axis=1)
    # Pas de preuve à partir de quelques points instables ou d'un fond dominant.
    residu=(d>=1.8)&(d<=65)
    return _cluster(p[residu],q[residu],d[residu],dt),None


def analyser(pts, images):
    """Seuils figés avant le petit banc public. Aucune fonction de production ici."""
    if len(pts)!=len(images) or not 1<=len(pts)<=MAX_IMAGES:
        raise NonMesurable("pairs_pts_images_invalides")
    if not all(map(_numero,pts)) or any(b<=a for a,b in zip(pts,pts[1:])):
        raise NonMesurable("pts_non_monotones")
    candidats=[]; diagnostics={}
    for i in range(0,len(pts)-2,2):
        j=i+2; k=i+1
        objets,motif=_champ(images[i],images[j],pts[j]-pts[i])
        if motif:
            diagnostics[motif]=diagnostics.get(motif,0)+1
        for score,box in objets:
            if score>=5.0:
                candidats.append({"image":k,"seconde":round(pts[k],6),"boite":[round(x,5) for x in box],
                                   "score":round(score,4),"preuve":False,"methode":VERSION})
    # Au plus un pic par foyer/rayon temporel. Éviter de produire une alerte à chaque image.
    pics=[]
    for c in sorted(candidats,key=lambda x:(-x["score"],x["image"])):
        if any(abs(c["seconde"]-a["seconde"])<.56 and iou(c["boite"],a["boite"])>.05 for a in pics):
            continue
        pics.append(c)
    return sorted(pics,key=lambda x:x["image"]),diagnostics


def iou(a,b):
    if not _boite(a) or not _boite(b):
        return 0.
    intersection=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
    return intersection/((a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-intersection)


def verifier_labels(annotations, n):
    if type(n) is not int or not 1 <= n <= MAX_IMAGES or not isinstance(annotations,list) or len(annotations)>90:
        raise NonMesurable("schema_annotations")
    if any(not isinstance(x,dict) or not isinstance(x.get("id"),str) or not x["id"] or not isinstance(x.get("classe"),str)
           or not x["classe"] or type(x.get("image")) is not int or not 0<=x["image"]<n
           or not _boite(x.get("boite")) for x in annotations):
        raise NonMesurable("label_invalide")
    if len({x["id"] for x in annotations})!=len(annotations):
        raise NonMesurable("identifiant_label_duplique")


def evaluer(annotations,candidats,n,negatifs=(),exhaustif=False):
    """Appariement maximal unique : ±3 images et intersection/union ≥ .25.
    Les prédictions hors fenêtres annotées ne deviennent pas positives ni négatives par défaut.
    """
    verifier_labels(annotations,n)
    if len(candidats)>2*n or any(type(x.get("image")) is not int or not 0<=x["image"]<n or not _boite(x.get("boite")) for x in candidats):
        raise NonMesurable("candidats_invalides")
    if any(not isinstance(t,(list,tuple)) or len(t)!=2 or any(type(i) is not int for i in t) or not 0<=t[0]<=t[1]<n for t in negatifs):
        raise NonMesurable("controle_negatif_invalide")
    for x in annotations:
        if any(a-3<=x["image"]<=b+3 for a,b in negatifs):
            raise NonMesurable("fenetres_positives_et_negatives_se_recouvrent")
    graph=[]
    for e in annotations:
        part=[(abs(p["image"]-e["image"]),-iou(p["boite"],e["boite"]),j)
              for j,p in enumerate(candidats) if abs(p["image"]-e["image"])<=3 and iou(p["boite"],e["boite"])>=.25]
        graph.append([j for _,_,j in sorted(part)])
    affect={}
    def cherche(i,visites):
        for j in graph[i]:
            if j in visites:continue
            visites.add(j)
            if j not in affect or cherche(affect[j],visites):
                affect[j]=i
                return True
        return False
    for i in range(len(annotations)):
        cherche(i,set())
    touches={i for i in affect.values()}
    non_apparies=[x for j,x in enumerate(candidats) if j not in affect]
    faux=[x for x in non_apparies if exhaustif or any(a<=x["image"]<=b for a,b in negatifs)]
    matches=[{"label":annotations[i]["id"],"image":candidats[j]["image"],
              "ecart_images":candidats[j]["image"]-annotations[i]["image"],
              "iou":round(iou(candidats[j]["boite"],annotations[i]["boite"]),4)}
             for j,i in sorted(affect.items())]
    return {"positifs":len(annotations),"retrouves":len(matches),"rappel":len(matches)/len(annotations) if annotations else None,
            "faux_controles":len(faux),"non_juges":len(non_apparies)-len(faux),"exhaustif":exhaustif,
            "appariements":matches,"rates":[x["id"] for i,x in enumerate(annotations) if i not in touches]}
