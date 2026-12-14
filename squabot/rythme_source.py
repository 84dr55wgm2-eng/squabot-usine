"""Écrit le contrat M1-04 à partir des images de la source, pas de la vidéo montée.

Un geste mécanique = une plage continue de déplacements locaux observés, bornée par
du calme et contrôlée contre fond mouvant, coupe et flash. Ni but, ni possession,
ni intention reconnus. Pas de détail zoomable sans relecture distincte de tous les sujets.
"""
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import tempfile
import time

from . import rythme_preuve as rp

METHODE = "pts-ancre-v2"
ANCIENNES_MESURES = {"pts-local-v1", METHODE}
W, H = 256, 144
MAX_IMAGES, MAX_SECONDES, MAX_SOURCES = 720, 20, 12
BUDGET = 26
PTS = re.compile(rb"Parsed_showinfo[^\r\n]*?\bn:\s*(\d+)\s+pts:\s*-?\d+\s+pts_time:\s*([\d.+eE-]+)")


class NonEvaluable(ValueError):
    """Pas d'alignement des images ou pas de preuve suffisante."""


def images(f, total, fenetre=None):
    """Mêmes images, mêmes horodatages : aucun fps synthétique, VFR possible."""
    import numpy as np

    p = Path(f).resolve()
    a, b = fenetre or (0., total)
    if not 0 <= a < b <= total or b-a > MAX_SECONDES:
        raise NonEvaluable("fenetre_hors_budget")
    if a:
        axe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "stream=start_time:format=start_time", "-of", "json", str(p)],
                             capture_output=True, timeout=4, check=True)
        try:
            infos = json.loads(axe.stdout)
            starts = [float(infos["streams"][0]["start_time"]), float(infos["format"]["start_time"])]
            if any(not math.isfinite(t) or abs(t) > .001 for t in starts):
                raise NonEvaluable("origines_image_conteneur_decalees")
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as e:
            raise NonEvaluable("origines_image_conteneur_inconnues") from e
        # Un seek réel suivi d'un décodage précis ne doit pas renuméroter les images.
        # Contrôlé ci-dessous par les PTS du même processus, pas par les FPS de la fiche.
        seek = ["-copyts", "-start_at_zero", "-ss", f"{a:.6f}", "-t", f"{b-a:.6f}"]
    else:
        seek = ["-t", f"{b:.6f}"]
    cmd = ["ffmpeg", "-nostdin", "-nostats", "-v", "info", "-threads", "2", "-filter_threads", "1",
           "-noautorotate", *seek, "-i", str(p), "-map", "0:v:0", "-an", "-sn", "-dn",
           "-vf", f"scale={W}:{H}:flags=area,format=gray,showinfo",
           "-frames:v", str(MAX_IMAGES + 1), "-fps_mode", "passthrough", "-threads", "1", "-f", "rawvideo", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=10, check=True)
    n, reste = divmod(len(r.stdout), W * H)
    if reste or not 10 <= n <= MAX_IMAGES:
        raise NonEvaluable("nombre_images")
    stamps = PTS.findall(r.stderr)
    if [int(i) for i, _ in stamps] != list(range(n)):
        raise NonEvaluable("pts_non_apparies")
    ts = [float(t) for _, t in stamps]
    delta = [b - a for a, b in zip(ts, ts[1:])]
    # Le montage travaille en secondes depuis le début de la source. Refuser le
    # décalage de piste non nul et les trous temporels, plutôt que réinventer un axe.
    if (not all(map(math.isfinite, ts)) or not a - 1e-5 <= ts[0] <= a + (.13 if a else 1e-5)
            or min(delta) < .006 or max(delta) > .13
            or abs(ts[-1] + statistics.median(delta) - b) > .14
            or ts[-1] >= total + 1e-6):
        raise NonEvaluable("axe_pts_non_verifie")
    return ts, np.frombuffer(r.stdout, np.uint8).reshape(n, H, W)


def _fond(a, b, boite):
    """Veto : le fond hors sujet doit être texturé et stable sur deux zones séparées."""
    import cv2
    import numpy as np
    x, y, X, Y = boite
    stables = set()
    mobiles = 0
    for l in (6, 56, 106, 156, 206):
        for t in (6, 50, 94):
            r, f = l+44, t+40
            if x-3 < r and X+3 > l and y-3 < f and Y+3 > t:
                continue
            u, v = (z[t:f, l:r].astype(np.float32) for z in (a, b))
            if min(float(u.std()), float(v.std())) < 5:
                continue
            d, force = cv2.phaseCorrelate(u, v)
            if not math.isfinite(force) or force < .35 or not all(map(math.isfinite, d)):
                continue
            if math.hypot(*d) > .95:
                mobiles += 1
            else:
                stables.add((l < W/2, t < H/2))
    return len(stables) >= 2 and mobiles < 2


def _pas(a, b):
    """Une différence localisée, non globale et non située dans les zones d'incrustations."""
    import cv2
    import numpy as np
    d = cv2.absdiff(a, b)
    brut = d > 16
    if float(brut.mean()) >= .16 or float(d.mean()) > 11:
        return "parasite", None
    # Une variation dans les marges invalide la mesure; elle n'est pas juste masquée.
    if (brut[:11].sum() + brut[114:].sum() + brut[11:114, :9].sum() + brut[11:114, -9:].sum()) > 44:
        return "parasite", None
    masque = cv2.morphologyEx(brut.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(masque)
    morceaux = [tuple(map(int, x)) for x in stats[1:] if x[4] >= 9]
    if not morceaux:
        return "calme", None
    x = min(r[0] for r in morceaux); y = min(r[1] for r in morceaux)
    X = max(r[0] + r[2] for r in morceaux); Y = max(r[1] + r[3] for r in morceaux)
    if len(morceaux) > 4 or (X-x)*(Y-y) > .11 * W * H or min(X-x, Y-y) < 4:
        return "parasite", None
    if sum(r[4] for r in morceaux) / ((X-x)*(Y-y)) < .13:
        return "parasite", None
    return "actif", (x, y, X, Y)


def _joint(a, b):
    # Ne pas relier deux gestes spatialement disjoints ni remplir un trou en estimant.
    return max(a[0], b[0]) < min(a[2], b[2]) + 2 and max(a[1], b[1]) < min(a[3], b[3]) + 2


def _eligible(ts, pas, debut, fin):
    if debut < 3 or fin + 3 >= len(pas) or fin - debut < 4:
        return False
    if not .18 <= ts[fin] - ts[debut] <= 3.0:
        return False
    avant = debut
    while avant > 0 and pas[avant - 1][0] == "calme":
        avant -= 1
    apres = fin
    while apres + 1 < len(pas) and pas[apres + 1][0] == "calme":
        apres += 1
    return avant < debut and apres > fin and ts[debut] - ts[avant] >= .09 and ts[apres] - ts[fin] >= .09


def choisir_fenetre(total, passage):
    if total <= MAX_SECONDES:
        return 0., total
    if (not passage or not all(map(rp.numero, passage)) or len(passage) != 2 or not 0 <= passage[0] < passage[1]):
        raise NonEvaluable("passage_long_non_localise")
    a = max(0., math.floor((passage[0] - 1.0) * 2) / 2)
    b = min(total, math.ceil((passage[1] + 1.0) * 2) / 2)
    if not 0 <= a < b <= total or b-a > MAX_SECONDES:
        raise NonEvaluable("fenetre_hors_budget")
    return a, b


def mesure(f, total, dim, sar, auxiliaires=None, fenetre=None):
    """Les pics validés par SHA sont des indications, jamais des preuves ni des bornes."""
    if total < .75 or math.prod(dim) > 1920*1080 or sar not in ("1:1", None):
        raise NonEvaluable("source_hors_budget")
    ts, frames = images(f, total, fenetre)
    pas = [("calme", None)] + [_pas(a, b) for a, b in zip(frames[:-1], frames[1:])]
    sections, k = [], 1
    while k < len(pas):
        if pas[k][0] != "actif":
            k += 1
            continue
        i = k
        while k+1 < len(pas) and pas[k+1][0] == "actif" and _joint(pas[k][1], pas[k+1][1]):
            k += 1
        sections.append((i, k))
        k += 1
    eligibles = [(i, j) for i, j in sections if _eligible(ts, pas, i, j)]
    # Les capteurs liés à la source répartissent le budget; ils ne peuvent
    # créer ni prolonger une plage, ni rendre le fond texturé ou stable.
    indices = auxiliaires or {}
    def priorite(ij):
        i, j = ij
        poids = sum(any(ts[i] <= t <= ts[j] for t in indices.get(k, []))
                    for k in ("suivi", "interet", "instants"))
        return -poids, i
    evenements = []
    for i, j in sorted(eligibles, key=priorite)[:16]:
        # Plusieurs ancres, et une comparaison éloignée contre les panoramiques très lents.
        # Veto si le sujet remplit le champ ou si le fond est invérifiable.
        milieu = (i + j) // 2
        i0 = max(0, i - 1)
        j1 = min(j + 1, len(ts) - 1)
        bx = [pas[k][1] for k in range(i, j+1)]
        union = (min(b[0] for b in bx), min(b[1] for b in bx), max(b[2] for b in bx), max(b[3] for b in bx))
        if not all(_fond(frames[a], frames[b], box) for a,b,box in
                   ((i0,i,pas[i][1]), (max(i0,milieu-1),milieu,pas[milieu][1]), (j,j1,pas[j][1]),
                    (i0,j1,union))):
            continue
        evenements.append({"id": f"m135-{round(ts[i]*1000)}-{round(ts[j1]*1000)}",
                           "debut": ts[i], "fin": ts[j1], "mesure": METHODE,
                           "zone": [union[0]/W, union[1]/H, union[2]/W, union[3]/H],
                           "images": [i, j1], "observations_contigues": j - i + 1})
    # Aucun épisode sémantique / box « tous sujets » produit automatiquement.
    return sorted(evenements, key=lambda e: e["debut"]), {"etat": "candidats" if evenements else "abstention", "methode": METHODE,
                       "images": len(ts), "plages_candidates": len(sections),
                       "indications": {k: len(v) for k, v in (auxiliaires or {}).items()}}


def _indices(source, ident, total):
    if not isinstance(source, dict) or source.get("sha256") != ident:
        return {}
    r = {}
    for nom in ("suivi", "interet", "instants"):
        v = source.get(nom)
        if isinstance(v, list) and len(v) <= MAX_IMAGES:
            r[nom] = [t for t in v if rp.numero(t) and 0 <= t <= total]
    return r


def _lire_ancrages(dossier):
    """Seule une relecture source indépendante peut distinguer sujet et habillage.
    Fichier local d'opérateur, séparé des scripts, du rendu et des sorties de modèle.
    """
    try:
        a = json.loads((Path(dossier) / "rythme-ancrages.json").read_text())
        if isinstance(a, dict) and a.get("version") == 1 and isinstance(a.get("sources"), dict):
            return a["sources"]
    except (OSError, ValueError):
        pass
    return {}


def _confirmer(candidats, ancrages):
    if not isinstance(ancrages, list):
        return []
    valides = []
    for a in ancrages[:32]:
        if not isinstance(a, dict) or a.get("origine") != "relecture-image" or a.get("hors_habillage") is not True:
            continue
        ident, z = a.get("id"), a.get("zone")
        if not isinstance(ident, str) or not re.fullmatch(r"[a-zA-Z0-9._:-]{1,64}", ident):
            continue
        if not isinstance(z, list) or len(z) != 4 or not all(map(rp.numero, z)):
            continue
        x, y, X, Y = z
        if 0 <= x < X <= 1 and 0 <= y < Y <= 1 and (X-x)*(Y-y) <= .42:
            valides.append((ident, z))
    resultat = []
    for e in candidats:
        x, y, X, Y = e["zone"]
        ok = [(ident, zone) for ident, zone in valides
              if zone[0] <= x and zone[1] <= y and zone[2] >= X and zone[3] >= Y]
        if len(ok) == 1:
            resultat.append({**e, "type": "geste", "origine": "vision-verifiee", "preuve": True,
                             "ancrage_relecture": ok[0][0]})
    return resultat


def _manuelles(sources):
    return {sha: [e for e in ev if not isinstance(e, dict) or e.get("mesure") not in ANCIENNES_MESURES]
            for sha, ev in sources.items() if isinstance(ev, list)}


class Registre:
    """Un objet par fabrication. Le SHA lie une observation aux octets effectivement montés."""

    def __init__(self, dossier):
        self.dossier = Path(dossier)
        self.chemin = self.dossier / "rythme-preuve.json"
        existantes = rp.lire(dossier)
        self.sources = _manuelles(existantes)
        self.ancrages = _lire_ancrages(self.dossier)
        self.faits = {}
        self.observations = {}
        self.depense = 0.
        if self.sources != existantes:
            # On recalcule l'automatique à chaque fabrication et on révoque le
            # brouillon v1 ou les observations dont l'ancrage n'existe plus.
            self._ecrire()

    def obtenir(self, fichier, total, dim, sar, indices=None, passage=None):
        p = Path(fichier)
        if not p.is_file():
            return self.sources
        ident = rp.empreinte(p)
        if len(self.faits) >= MAX_SOURCES or self.depense >= BUDGET:
            return self.sources
        fenetre = None
        depart = time.monotonic()
        try:
            fenetre = choisir_fenetre(total, passage)
            if (ident, fenetre) in self.faits:
                return self.sources
            if p.stat().st_size > 120 * 1024 * 1024:
                raise NonEvaluable("fichier_hors_budget")
            empreinte_avant = rp._version(p)
            candidats, etat = mesure(p, total, dim, sar, _indices(indices, ident, total), fenetre)
            if rp._version(p) != empreinte_avant or rp.empreinte(p) != ident:
                raise NonEvaluable("source_changee")
            # Relire l'ancrage de l'opérateur après le décodage; aucun champ du script n'est accepté ici.
            self.ancrages = _lire_ancrages(self.dossier)
            ev = _confirmer(candidats, self.ancrages.get(ident))
            etat["candidats"] = candidats
            if candidats:
                etat["etat"] = "observe" if ev else "candidat_non_certifie"
        except (NonEvaluable, OSError, ImportError, subprocess.SubprocessError) as e:
            ev = []
            etat = {"etat": "non_evaluable", "methode": METHODE,
                    "motif": str(e) if isinstance(e, NonEvaluable) else type(e).__name__}
        finally:
            self.depense += time.monotonic() - depart
        self.faits[ident, fenetre] = ev
        etat["fenetre"] = fenetre
        self.observations[ident] = etat
        try:
            self._ecrire()
        except OSError:
            # Un cache non inscriptible ne transforme pas une observation non persistée en preuve.
            self.sources = _manuelles(rp.lire(self.dossier))
        return self.sources

    def _ecrire(self):
        import fcntl
        # Merge sous verrou entre producteurs collaborateurs. Aucune preuve de relecture
        # n'est remplacée par l'analyse automatique, même au-dessus de la même source.
        verrou = self.dossier / "cache" / ".rythme-preuve.lock"
        verrou.parent.mkdir(exist_ok=True)
        with verrou.open("a") as l:
            fcntl.flock(l, fcntl.LOCK_EX)
            courant = _manuelles(rp.lire(self.dossier))
            par_source = {}
            avant = json.loads(self.chemin.read_text()) if self.chemin.exists() else {}
            for (ident, _), ev in self.faits.items():
                humains = courant.get(ident, [])
                automatiques = par_source.setdefault(ident, [])
                for nouveau in ev:
                    if not any(nouveau["debut"] < x["fin"] and nouveau["fin"] > x["debut"] for x in automatiques):
                        automatiques.append(nouveau)
                # Aucune borne automatique concurrente avec une relecture déjà validée.
                courant.setdefault(ident, humains)
            ancrages = _lire_ancrages(self.dossier)
            for ident, auto in par_source.items():
                # Une relecture de geste ou de détail du contrat existant garde priorité.
                if not any(rp.protege(x) for x in courant[ident]):
                    courant[ident].extend(_confirmer(auto, ancrages.get(ident)))
            observe = {**(avant.get("observations") or {}), **self.observations}
            charge = {**avant, "version": rp.VERSION, "sources": courant, "observations": observe}
            texte = json.dumps(charge, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2) + "\n"
            if not self.chemin.exists() or self.chemin.read_text() != texte:
                fd, tmp = tempfile.mkstemp(prefix=".rythme-preuve-", suffix=".tmp", dir=self.dossier)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as h:
                        h.write(texte)
                    os.replace(tmp, self.chemin)
                finally:
                    Path(tmp).unlink(missing_ok=True)
            self.sources = courant
