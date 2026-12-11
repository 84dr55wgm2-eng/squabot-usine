"""Banc d'essai fixe (créateur, 11/12 : « chaque outil testé sur les mêmes clips, chronométré, gardé seulement s'il gagne »).
Usage : python outils/banc.py <nom>=<lien>@<début en s> [...]   → <dossier>/<nom>.mp4 (8 s, résolution et son d'origine)
et <dossier>/banc.json (nom, source, début, taille, images par seconde). Les fichiers sont ensuite rangés par l'atelier
dans la release « banc » du dépôt privé : les mêmes extraits servent à tous les essais, ici comme dans les ateliers.

Mode tri : python outils/banc.py --tri <genre>=<lien> [...]   (genre : large, sombre ou partie)
Choisir un lien à l'aveugle ratait une fois sur deux (plateau télé pris pour un plan large, bande-annonce pour une partie).
Ici chaque candidat est MESURÉ seconde par seconde (lumière, pelouse, nombre et taille des sujets) et la meilleure fenêtre
de 8 s de chaque genre est coupée → <dossier>/<genre>.mp4 et <dossier>/banc-tri.json (toutes les mesures)."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import json, subprocess, tempfile, statistics
from squabot import x

DUREE = 8.0
sortie = pathlib.Path("banc"); sortie.mkdir(exist_ok=True)


def telecharger(url):
    d = pathlib.Path(tempfile.mkdtemp())
    try: x.telecharger(url, d)
    except Exception as e: print("téléchargement impossible", str(e)[:120], flush=True); return None
    return max(d.glob("*.mp4"), key=lambda f: f.stat().st_size, default=None)


def couper(mp4, debut, nom, url):
    but = sortie / f"{nom}.mp4"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(debut), "-i", str(mp4), "-t", str(DUREE), "-c:v", "libx264",
                        "-crf", "14", "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(but)],
                       capture_output=True, text=True)
    if r.returncode or not but.exists(): print(nom, ": découpe impossible", r.stderr[-160:], flush=True); return None
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate",
                        "-of", "json", str(but)], capture_output=True, text=True)
    s = (json.loads(p.stdout or "{}").get("streams") or [{}])[0]
    print(f"{nom} : {s.get('width')}x{s.get('height')} {s.get('r_frame_rate')} ips, {but.stat().st_size // 1024} ko", flush=True)
    return {"nom": nom, "source": url, "debut": debut, "duree": DUREE, "largeur": s.get("width"), "hauteur": s.get("height"),
            "ips": s.get("r_frame_rate")}


def mesurer(mp4, maxi=90):
    """Une mesure par seconde : {t, lum, pelouse, sujets, taille (hauteur médiane des personnes), bouge}."""
    import cv2
    from squabot import suivi
    cap = cv2.VideoCapture(str(mp4)); out, avant = [], None
    for t in range(maxi):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, im = cap.read()
        if not ok: break
        gris = cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (96, 54))
        m = suivi.terrain(im); det = [d for d in suivi.detecter(im, 0.3)]
        pers = [d for d in det if suivi.CLASSES.get(d[5]) == "personne"]
        out.append({"t": t, "lum": round(float(gris.mean()), 1), "pelouse": round(float(m.mean()), 2) if m is not None else 0.0,
                    "sujets": len(det), "personnes": len(pers),
                    "taille": round(statistics.median(d[3] - d[1] for d in pers), 3) if pers else 0.0,
                    "bouge": round(float(cv2.absdiff(gris, avant).mean()), 1) if avant is not None else 0.0})
        avant = gris
    cap.release(); return out


BON = {"large": lambda m: m["pelouse"] >= 0.3 and m["personnes"] >= 4 and 0 < m["taille"] <= 0.22,
       "sombre": lambda m: 8 <= m["lum"] <= 50 and m["sujets"] >= 1,
       "partie": lambda m: m["lum"] >= 30 and m["sujets"] >= 1 and 2 <= m["bouge"] <= 60}      # ça bouge, sans changement de plan


def fenetre(mes, genre):
    """Meilleur début de 8 s : (nombre de secondes qui conviennent, début). Rien sous 5 secondes sur 8."""
    best = (0, None)
    for i in range(0, max(1, len(mes) - 7)):
        n = sum(1 for m in mes[i:i + 8] if BON[genre](m))
        if n > best[0]: best = (n, mes[i]["t"])
    return best if best[0] >= 5 else (best[0], None)


if sys.argv[1:2] == ["--tri"]:
    tri, gagnants = [], {}
    for arg in sys.argv[2:]:
        genre, _, url = arg.partition("=")
        if genre not in BON: print("genre inconnu :", genre); continue
        mp4 = telecharger(url)
        if mp4 is None: continue
        mes = mesurer(mp4); n, deb = fenetre(mes, genre)
        tri.append({"genre": genre, "source": url, "secondes": len(mes), "bonnes": n, "debut": deb, "mesures": mes})
        print(f"{genre} {url.rsplit('/', 1)[-1]} : {len(mes)} s mesurées, meilleure fenêtre {n}/8 à {deb}", flush=True)
        if deb is not None and n > gagnants.get(genre, (0,))[0]: gagnants[genre] = (n, deb, mp4, url)
    fiche = [f for f in (couper(mp4, deb, genre, url) for genre, (n, deb, mp4, url) in gagnants.items()) if f]
    (sortie / "banc-tri.json").write_text(json.dumps({"extraits": fiche, "tri": tri}, ensure_ascii=False, indent=1))
    print(len(fiche), "extrait(s) trié(s) :", ", ".join(f["nom"] for f in fiche) or "aucun", flush=True)
    sys.exit(0)

fiche = []
for arg in sys.argv[1:]:
    nom, _, reste = arg.partition("="); url, _, deb = reste.partition("@")
    mp4 = telecharger(url)
    if mp4 is None: print(nom, ": aucune vidéo", flush=True); continue
    f = couper(mp4, float(deb or 0), nom, url)
    if f: fiche.append(f)
(sortie / "banc.json").write_text(json.dumps(fiche, ensure_ascii=False, indent=1))
print(len(fiche), "extrait(s) au banc", flush=True)
