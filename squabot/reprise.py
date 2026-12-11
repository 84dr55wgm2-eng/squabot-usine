"""Le même extrait sous un autre lien (11/12) : mesuré sur 86 clips vus, 5 étaient la même vidéo repostée par un autre compte
(bande-annonce 007 quatre fois, résumé du PSG deux fois, décalé de 0,5 s). Le bot ne comparait que les liens : il pouvait
remonter un extrait déjà sorti, ou le même extrait deux fois dans une vidéo.

Méthode (idée de Similario, MIT, réécrite avec ce que le bot a déjà) : chaque clip regardé a une planche d'images ; chaque
image donne une empreinte de 64 bits ; deux clips sont « le même » quand la plupart des images du plus court se retrouvent
dans l'autre, où qu'elles soient (un extrait d'une vidéo plus longue est donc reconnu aussi). Aucun modèle, aucun réseau.
"""
import json
import cv2, numpy as np
from . import config
from .variete_image import COL, LARG, HAUT, BANDE, empreinte

ECART = 6          # bits d'écart sous lesquels deux images sont la même
PART = 0.6         # part des images du clip le plus court retrouvées dans l'autre
_SIG = {}
_MEM = None        # empreintes gardées pour toujours : la planche d'un vieux clip finit par être effacée, pas sa mémoire


def _fichier(): return config.RACINE / "data" / "analyse" / "empreintes_clips.json"


def _memoire():
    global _MEM
    if _MEM is None:
        try: _MEM = json.loads(_fichier().read_text())
        except Exception: _MEM = {}
    return _MEM


def retenir():
    """Écrit dans la mémoire les empreintes calculées pendant ce passage. → nombre de clips ajoutés."""
    m = _memoire(); n = 0
    for i, s in _SIG.items():
        if s is not None and i not in m: m[i] = [format(int(h), "016x") for h in s]; n += 1
    if n:
        _fichier().parent.mkdir(parents=True, exist_ok=True)
        _fichier().write_text(json.dumps(m, separators=(",", ":")))
    return n


def signature(ident):
    """Empreintes des images de la planche du clip `ident` (tableau), ou None s'il n'a pas été regardé."""
    ident = str(ident)
    if ident in _SIG: return _SIG[ident]
    _SIG[ident] = None
    if ident in _memoire():
        _SIG[ident] = np.array([int(h, 16) for h in _memoire()[ident]], dtype=np.uint64); return _SIG[ident]
    d = config.RACINE / "data" / "x" / "vus" / ident
    try: vu = json.loads((d / "vu.json").read_text())
    except Exception: return None
    for m in vu.get("medias") or []:
        if m.get("type") == "photo" or not m.get("instants") or not m.get("planche"): continue
        pl = cv2.imread(str(d / m["planche"]))
        if pl is None: break
        hs = []
        for i in range(len(m["instants"])):
            x, y = (i % COL) * LARG, (i // COL) * HAUT
            v = pl[y + BANDE:y + HAUT, x:x + LARG]
            h = empreinte(v) if v.size else None
            if h is not None: hs.append(h)
        if len(hs) >= 4: _SIG[ident] = np.array(hs, dtype=np.uint64)
        break
    return _SIG[ident]


def part_commune(a, b):
    """Part des images du plus court des deux clips qui se retrouvent dans l'autre (0 à 1)."""
    if a is None or b is None: return 0.0
    if len(a) > len(b): a, b = b, a
    x = a[:, None] ^ b[None, :]
    bits = np.zeros(x.shape, dtype=np.uint8)
    for k in range(64): bits += ((x >> np.uint64(k)) & np.uint64(1)).astype(np.uint8)
    return float((bits.min(axis=1) <= ECART).mean())


def meme_extrait(a, b):
    return str(a) != str(b) and part_commune(signature(a), signature(b)) >= PART


def sans_reprise(clips, utilises=(), cle=lambda o: str(o.get("url", "")).rstrip("/").split("/")[-1].split("?")[0]):
    """Retire de `clips` (les meilleurs d'abord) ceux qui sont le même extrait qu'un clip déjà monté (`utilises` : identifiants)
    ou qu'un clip gardé plus haut dans la liste."""
    deja = [u for u in {str(u) for u in utilises} if signature(u) is not None]
    garde, ids = [], []
    for o in clips or []:
        i = cle(o); s = signature(i)
        jumeau = None if s is None else next((u for u in deja + ids if u != i and part_commune(s, signature(u)) >= PART), None)
        if jumeau:
            print(f"  clip écarté : même extrait que {jumeau} ({'déjà monté' if jumeau in deja else 'déjà dans la liste'}) — {o.get('url', '')}", flush=True)
            continue
        garde.append(o); ids.append(i)
    try: retenir()
    except Exception: pass
    return garde
