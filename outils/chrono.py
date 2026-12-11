"""Chronomètre du banc d'essai (créateur, 11/12 : « mesure combien de secondes un outil ajoute avant de l'adopter »).
Usage : python outils/chrono.py <dossier du banc> [brique ...]
Pour chaque extrait et chaque brique : secondes de calcul, images réellement analysées, et le coût rapporté à une
seconde de vidéo. → <données>/data/analyse/banc/chrono.json (une entrée par machine). Une brique nouvelle s'ajoute à
BRIQUES ; elle n'entre dans la fabrique que si son coût tient dans le budget et qu'elle gagne sur les mêmes extraits."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import json, os, platform, time
import cv2

DUREE = 6.0


def _images(mp4, n):
    cap = cv2.VideoCapture(str(mp4)); total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1; out = []
    for k in range(n):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * (k + .5) / n)); ok, im = cap.read()
        if ok: out.append(im)
    return out


def decodage(mp4):
    cap = cv2.VideoCapture(str(mp4)); n = 0
    while cap.read()[0]: n += 1
    return n


def detection(mp4):
    from squabot import suivi
    ims = _images(mp4, 5)
    for im in ims: suivi.detecter(im)
    return len(ims)


def suivi_cadre(mp4):
    from squabot import suivi
    s = suivi.suivre(mp4, 0.0, DUREE)
    if s: suivi.cadre(s)
    return len(s["instants"]) if s else 0


def mouvement(mp4):
    from squabot import suivi
    suivi.mouvement(mp4, 0.0, DUREE); return int(DUREE * 12)


def perception(mp4):
    from squabot import perception as p
    r = p.mesurer(mp4); return len((r or {}).get("instants") or []) or None


def detourage(mp4):
    from squabot import suivi, silhouette
    cap = cv2.VideoCapture(str(mp4)); ok, im = cap.read()
    if not ok: return 0
    det = [d for d in suivi.detecter(im) if d[4] > 0.4]
    if not det: return 0
    d = max(det, key=lambda d: (d[2] - d[0]) * (d[3] - d[1]))
    s = silhouette.Suiveur(((d[0] + d[2]) / 2, (d[1] + d[3]) / 2, d[2] - d[0], d[3] - d[1])); n = 0
    while ok and n < 15: s.suivant(im); n += 1; ok, im = cap.read()
    return n


def lumiere(mp4):
    from squabot import restauration
    restauration.mesure_lumiere(mp4, 0.0, 4.0); return 6


BRIQUES = {"decodage": decodage, "detection": detection, "suivi_cadre": suivi_cadre, "mouvement": mouvement,
           "perception": perception, "detourage": detourage, "lumiere": lumiere}

if __name__ == "__main__":
    banc = pathlib.Path(sys.argv[1]); choix = sys.argv[2:] or list(BRIQUES)
    from squabot import config
    sortie = config.RACINE / "data" / "analyse" / "banc"; sortie.mkdir(parents=True, exist_ok=True)
    f = sortie / "chrono.json"; tout = json.loads(f.read_text()) if f.exists() else {}
    machine = f"{platform.node()[:12]}-{os.cpu_count()}c"; ici = tout.setdefault(machine, {})
    for mp4 in sorted(banc.glob("*.mp4")):
        cap = cv2.VideoCapture(str(mp4)); ips = cap.get(cv2.CAP_PROP_FPS) or 30; duree = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / ips
        for nom in choix:
            t = time.time()
            try: n = BRIQUES[nom](mp4); err = None
            except Exception as e: n, err = None, f"{type(e).__name__}: {str(e)[:80]}"
            s = round(time.time() - t, 2)
            ici.setdefault(nom, {})[mp4.stem] = {"s": s, "images": n, "ips_source": round(ips, 1), "duree": round(duree, 1), **({"erreur": err} if err else {})}
            print(f"{mp4.stem:9} {nom:12} {s:7.2f} s  images={n}  {err or ''}", flush=True)
    f.write_text(json.dumps(tout, ensure_ascii=False, indent=1))
