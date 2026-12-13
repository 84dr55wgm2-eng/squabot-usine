"""Régie sur preuves visuelles liées à des octets source. Pas de détection sémantique implicite."""
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess

VERSION = 1
MARGE = .025


class MontageInvalide(Exception):
    """Une borne effectivement planifiée ne peut pas être rendue telle quelle."""


def numero(x):
    return type(x) in (int, float) and math.isfinite(x)


def lire(dossier):
    try:
        r = json.loads((Path(dossier) / "rythme-preuve.json").read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise MontageInvalide("fiche de preuve illisible") from e
    if not isinstance(r, dict) or r.get("version") != VERSION or not isinstance(r.get("sources"), dict):
        raise MontageInvalide("version de fiche de preuve inconnue")
    return r["sources"]


def _version(f):
    p = Path(f)
    s = p.stat()
    return str(p.resolve()), s.st_mtime_ns, s.st_size, s.st_ino


@lru_cache(maxsize=64)
def _empreinte(version):
    with open(version[0], "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def empreinte(f):
    return _empreinte(_version(f))


@lru_cache(maxsize=128)
def _video(version):
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=duration,start_time,width,height,sample_aspect_ratio:stream_tags=DURATION:stream_side_data=rotation",
                        "-of", "json", version[0]], capture_output=True, text=True, timeout=12, check=True)
    try:
        s = json.loads(p.stdout)["streams"][0]
        d = s.get("duration")
        if not d or d == "N/A":
            h, m, sec = s["tags"]["DURATION"].split(":")
            d = float(h) * 3600 + float(m) * 60 + float(sec) - max(0., float(s.get("start_time", 0)))
        d = float(d)
        if not numero(d) or d <= 0: raise ValueError("durée non positive")
        rotation = any(x.get("rotation", 0) for x in s.get("side_data_list") or [])
        return d, (int(s["width"]), int(s["height"])), "rotation" if rotation else s.get("sample_aspect_ratio")
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise MontageInvalide("durée de la piste image inconnue") from e


def video(f):
    try:
        return _video(_version(f))
    except (OSError, subprocess.SubprocessError) as e:
        raise MontageInvalide("piste image illisible") from e


def protege(e):
    return isinstance(e, dict) and e.get("preuve") is True and e.get("origine") in {"relecture-image", "vision-verifiee"}


def evenements(registre, ident, total):
    out = []
    ids = set()
    for e in registre.get(ident, []):
        if not protege(e): continue
        a, b, uid = e.get("debut"), e.get("fin"), e.get("id")
        if not isinstance(uid, str) or not re.fullmatch(r"[a-zA-Z0-9._:-]{1,80}", uid) or uid in ids:
            raise MontageInvalide("identifiant de preuve invalide ou dupliqué")
        if not numero(a) or not numero(b) or not 0 <= a < b <= total + 1e-6:
            raise MontageInvalide("intervalle de preuve hors de la piste image")
        if e.get("type") not in {"geste", "detail"}:
            raise MontageInvalide("type de preuve inconnu")
        out.append(e); ids.add(uid)
    return out


def source_t(t, m):
    if m.get("gel"):
        ancre = m["gel_a"] - m["gel"]
        if t >= m["gel_a"]: t -= m["gel"]
        elif t > ancre: t = ancre
    tf = m.get("tf")
    if tf is not None and t > tf: return m["debut"] + tf + (t - tf) / 2
    return m["debut"] + t * m["facteur"]


def controle_intervalle(a, b, total, fps, gestes=()):
    if not all(map(numero, (a, b, total))) or not 0 <= a < b <= total + 1e-6:
        raise MontageInvalide("intervalle voulu hors de la piste image")
    # b est exclusif; la tolérance ne concerne que la classification de frontière du geste.
    for e in gestes:
        if e["type"] == "geste" and any(e["debut"] + .25 / fps < t < e["fin"] - .25 / fps for t in (a, b)):
            raise MontageInvalide("coupe au milieu d'un geste prouvé")


def mapping(debut, vit, lent, tf, arret, fps):
    m = {"debut": debut, "facteur": vit if vit > 1 else 1 / lent, "tf": tf if vit == 1 else None}
    if isinstance(arret, list):
        at, n = int(arret[0] * fps) / fps, int(arret[1] * fps) / fps
        m.update(gel_a=at + n, gel=n)
    return m


def _even(x):
    return int(x) // 2 * 2


def projection(dim, bord, z, ax, cy, w, h):
    """Crop statique FFmpeg/yuv420 : les 2 px de quantification sont couverts par la marge."""
    if not numero(ax): return None
    sw, sh = dim
    x, y, a, b = bord or (0, 0, sw, sh)
    cw, ch = _even(min(a, b*w/h)/z), _even(b/z)
    if min(cw, ch) < 2: return None
    ox = x + _even(min(max(0, a*ax-cw/2), a-cw))
    oy = y + _even(min(max(0, b*cy-ch/2), b-ch))
    return (ox/sw, oy/sh, (ox+cw)/sw, (oy+ch)/sh)


def projeter(box, cadre):
    if not isinstance(box, (tuple, list)) or len(box) != 4 or not all(map(numero, box)): return None
    x, y, X, Y = box
    if not 0 <= x < X <= 1 or not 0 <= y < Y <= 1: return None
    a, b, A, B = cadre
    return ((x-a)/(A-a), (y-b)/(B-b), (X-a)/(A-a), (Y-b)/(B-b))


def planifier(duree, evts, debut, cadre, z=1., fps=30):
    """Punch-in seulement sur un détail lu et hors gestes; marge sur tous les sujets utiles."""
    if duree < 3 or z >= 1.4 or not cadre: return []
    gestes = [(e["debut"] - debut, e["fin"] - debut) for e in evts if e["type"] == "geste"]
    out = []
    for e in sorted(evts, key=lambda e: (e["debut"], e["id"])):
        if e["type"] != "detail": continue
        a, b = math.ceil((e["debut"] - debut) * fps - 1e-6), math.ceil((e["fin"] - debut) * fps - 1e-6)
        if not (.45 <= a/fps < b/fps <= duree-.25 and .45 <= (b-a)/fps <= 1.5): continue
        if out and a < out[-1]["fin"] + .7*fps: continue
        if any(a/fps < y+.15 and b/fps > x-.15 for x, y in gestes): continue
        if e.get("tous_sujets") is not True: continue
        box = projeter(e.get("enveloppe_source"), cadre)
        if not box: continue
        rayon = max(abs(v-.5) for v in box) + MARGE
        q = math.floor(min(1.2, 1.4/z, .5/rayon)*100)/100
        if q >= 1.08: out.append({"id": e["id"], "debut": a, "fin": b, "zoom": q})
    return out


def filtre(decisions, fps, w, h):
    if not decisions: return ""
    expr = "1"
    for e in reversed(decisions):
        expr = f"if(between(on,{e['debut']},{e['fin']-1}),{e['zoom']:.2f},{expr})"
    return (f",zoompan=z='{expr}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2'"
            f":d=1:s={w}x{h}:fps={fps}")


def cache_id(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()[:16]


def verifier_montage(plans, clips, dossiers, fps):
    """EDL résolue + pistes intermédiaires réellement produites, avant le rendu de la vidéo."""
    journal, dernier = [], -1.
    for p in plans:
        for s in p.get("_sous", []):
            a, b = s["debut"], s["fin"]
            if b <= a or a < dernier - .001: raise MontageInvalide("sous-plans non ordonnés")
            dernier = b
            src = (clips.get(s.get("cle")) or [None])[0]
            d = dossiers.get(src)
            if not d: continue
            decal = float(s.get("decalage", 0))
            if decal < 0 or decal + b-a > d["rendu"] + .5/fps:
                raise MontageInvalide("le sous-plan déborde de l'intermédiaire observé")
            if decal + b-a > d["utile"] + .5/fps:
                raise MontageInvalide("la rallonge technique ne peut pas être montrée comme preuve")
            u, v = source_t(decal, d["mapping"]), source_t(decal+b-a, d["mapping"])
            controle_intervalle(u, v, d["total"], fps, d["evenements"])
            for e in d["zooms"]:
                i, j = e["debut"]/fps, e["fin"]/fps
                if i < decal+b-a and j > decal and (i < decal-1e-5 or j > decal+b-a+1e-5):
                    raise MontageInvalide("accent de preuve tronqué")
            journal.append({"plan": p.get("_id"), "montage": [a,b], "sous_source": [u,v],
                            "debut_ecrit": d.get("ecrit"), "debut_retenu": d["mapping"]["debut"],
                            "preuve_source": d["sha"], "piste_intermediaire_s": d["rendu"],
                            "zooms": [e for e in d["zooms"] if decal <= e["debut"]/fps < decal+b-a]})
    return journal
