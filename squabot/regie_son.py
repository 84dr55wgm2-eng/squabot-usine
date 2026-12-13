"""Temps de contact sur l'image et raccords du seul son autorisé des clips."""
from dataclasses import dataclass, replace
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import subprocess

import numpy as np

FENETRE_ANCRE = 0.45
RACCORD_MAX = 0.22
TOL = 1e-3


@dataclass(frozen=True)
class Piste:
    source: str
    source_debut: float
    debut: float
    duree: float
    volume: float
    voix_seules: bool
    cle: str = ""
    continue_vrai: bool = False
    duree_source: float = 0
    fondu_in: float = 0.3
    fondu_out: float = 0.4
    courbe_in: str = "tri"
    courbe_out: str = "tri"

    @property
    def fin(self):
        return self.debut + self.duree


def lire(dossier):
    """La preuve est latérale au script; on ne lit jamais un 'contact' inventé par la plume."""
    try:
        d = json.loads((Path(dossier) / "regie-son.json").read_text(encoding="utf-8"))
        if d.get("version") != 1:
            return {}
        return {k: d[k][:80] for k in ("contacts", "raccords") if isinstance(d.get(k), list)}
    except (OSError, ValueError, AttributeError):
        return {}


@lru_cache(maxsize=24)
def _empreinte(path, taille, mtime):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def empreinte(path):
    f = Path(path)
    try:
        st = f.stat()
        return _empreinte(str(f), st.st_size, st.st_mtime_ns)
    except OSError:
        return None


@lru_cache(maxsize=48)
def duree_audio(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0",
                            "-show_entries", "stream=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True, check=True, timeout=10)
        n = float(r.stdout.strip())
        return n if math.isfinite(n) and n > 0 else 0.
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.


def reel(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def projeter(pts, sous, montage, fps):
    if not reel(pts) or not reel(fps) or fps <= 0 or not montage.get("lineaire"):
        return None
    debut, fin = sous["debut"], sous["fin"]
    t = debut + pts - montage["debut"] - sous.get("decalage", 0)
    cadre = round(t * fps) / fps
    return cadre if debut <= t < fin and debut <= cadre < fin else None


def attaque(son, sr, debut=0.0):
    """Pic d'attaque robuste (fenêtres de 10 ms) ; None sur lent, uniforme ou ambigu."""
    son = np.asarray(son, dtype=float)
    pas = max(1, int(sr / 100))
    n = len(son) // pas
    if son.ndim != 1 or n < 8 or not np.all(np.isfinite(son)):
        return None
    rms = np.sqrt(np.mean(np.square(son[:n * pas].reshape(n, pas)), axis=1))
    base = max(0.003, float(np.median(rms)))
    flux = np.maximum(0, np.diff(rms))
    candidats = [i for i in range(1, len(flux) - 1)
                 if flux[i] > flux[i-1] and flux[i] >= flux[i+1] and flux[i] > max(.018, base * 2.5)]
    if not candidats:
        return None
    ordre = sorted(candidats, key=lambda i: float(flux[i]), reverse=True)
    pic = ordre[0]
    if any(abs(j - pic) >= 3 and flux[j] >= .72 * flux[pic] for j in ordre[1:]):
        return None
    return debut + (pic + 1) * pas / sr


def attaque_source(path, pts):
    """Un appoint sur la piste source, jamais une preuve de contact à lui seul."""
    debut = max(0.0, pts - 0.12)
    try:
        r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{debut:.4f}",
                            "-i", path, "-t", "0.24", "-map", "0:a:0", "-ac", "1", "-ar", "16000",
                            "-f", "f32le", "-"], capture_output=True, check=True, timeout=7)
        return attaque(np.frombuffer(r.stdout, dtype="<f4"), 16000, debut)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def caler(plans, clips, montages, indications, fps, disponible, lecture_audio=None, originales=()):
    """Décale uniquement un effet déjà choisi, un seul ancrage par preuve visuelle vérifiée."""
    rep = []
    idx, lus, utilises = {}, set(), set()
    for i, p in enumerate(plans):
        for sp in p.get("_sous", ()):
            idx.setdefault(sp.get("cle"), []).append((i, p, sp))
    for e in indications:
        if not isinstance(e, dict):
            continue
        cle, nom, pts = e.get("cle"), e.get("effet"), e.get("pts_source")
        if not isinstance(cle, str) or not isinstance(nom, str) or not reel(pts):
            continue
        score = e.get("confiance")
        if e.get("origine") not in ("annotation_image", "evenement_image_verifie") or not reel(score) or not 0.80 <= score <= 1.0:
            continue
        if cle not in clips or not disponible(nom):
            continue
        m = montages.get(clips[cle][0])
        if not m or not m.get("source"):
            continue
        empreinte_vue = e.get("sha256_source")
        if not isinstance(empreinte_vue, str) or len(empreinte_vue) != 64 or empreinte(m["source"]) != empreinte_vue:
            continue
        identite = (empreinte_vue, round(pts, 4), nom)
        if identite in lus:
            continue
        cands = []
        for i, p, sp in idx.get(cle, ()):
            t = projeter(pts, sp, m, fps)
            if t is None:
                continue
            for j, ancien in enumerate(p.get("_bruits", ())):
                if (i, j) not in utilises and len(ancien) >= 3 and ancien[1] == nom \
                   and reel(ancien[0]) and abs(t - ancien[0]) <= FENETRE_ANCRE:
                    cands.append((i, j, p, ancien, t))
        if len(cands) != 1:
            continue   # clip répété ou deux ancres : ne pas deviner laquelle déplacer
        i, j, p, ancien, t = cands[0]
        utilises.add((i, j))
        lus.add(identite)
        gain = ancien[2]
        delta_son = None
        if lecture_audio is not None and cle in originales and reel(gain):
            entendu = lecture_audio(m["source"], pts)
            if reel(entendu):
                delta_son = round((entendu - pts) * 1000)
                if abs(delta_son) <= 45:
                    gain *= 0.65  # évite le double impact sans couper le son d'origine
        p["_bruits"][j] = (t, nom, gain, *ancien[3:])
        rep.append({"plan": i, "cle": cle, "effet": nom, "t_avant": ancien[0], "t_contact": t,
                    "decalage_ms": round(1000 * (t - ancien[0])), "attaque_source_ms": delta_son})
        if len(rep) >= 10:
            break
    return rep


def raccorder(pistes, consignes):
    """J : la piste entrante commence avant la coupe ; L : la sortante se poursuit après."""
    p = list(pistes)
    bilan, touches = [], set()
    for c in consignes:
        if not isinstance(c, dict):
            continue
        t, sens, d = c.get("coupe"), c.get("type"), c.get("secondes")
        if not reel(t) or not reel(d) or sens not in ("J", "L") or not 0.06 <= d <= RACCORD_MAX:
            continue
        paires = [(i, i+1) for i, (a, b) in enumerate(zip(p, p[1:]))
                  if abs(a.fin-t) <= TOL and abs(b.debut-t) <= TOL
                  and a.cle == c.get("sortant") and b.cle == c.get("entrant")]
        if len(paires) != 1:
            continue
        i, j = paires[0]
        a, b = p[i], p[j]
        if {i,j} & touches or a.source == b.source or a.voix_seules or b.voix_seules \
                or not (a.continue_vrai and b.continue_vrai) or min(a.duree,b.duree)<.45 \
                or a.volume <= 0 or b.volume <= 0:
            continue
        if any(not isinstance(c.get(k), str) or len(c[k]) != 64 or empreinte(src) != c[k]
               for k, src in (("sha256_sortant", a.source), ("sha256_entrant", b.source))):
            continue
        if a.duree_source <= 0 or b.duree_source <= 0 \
                or a.source_debut + a.duree > a.duree_source or b.source_debut + b.duree > b.duree_source:
            continue
        if sens == "J":
            if b.source_debut < d or b.debut < d or b.source_debut + b.duree > b.duree_source:
                continue
            b = replace(b, debut=b.debut-d, source_debut=b.source_debut-d, duree=b.duree+d)
        else:
            if a.source_debut + a.duree + d > a.duree_source:
                continue
            a = replace(a, duree=a.duree+d)
        p[i] = replace(a, fondu_out=d, courbe_out="qsin")
        p[j] = replace(b, fondu_in=d, courbe_in="qsin")
        touches.update((i,j))
        bilan.append({"coupe": t, "type": sens, "secondes": d, "sortant": a.cle, "entrant": b.cle})
    return p, bilan
