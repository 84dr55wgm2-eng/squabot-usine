"""Essai « cadre vertical » : sur un passage d'un vrai clip, dessine ce que le bot suit et le cadre qu'il choisit.
Usage : python outils/essai_cadre.py <lien>@<début en s> [...]   (6 s par passage)
Planche : à gauche l'image source (blanc = personnes, jaune = visages, vert = cadre vertical choisi), à droite l'image recadrée.
→ data/analyse/essais/cadre/<id>-<début>.jpg et .json (dépôt privé). Rien d'autre n'est modifié."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import json, tempfile
import cv2, numpy as np
from squabot import x, suivi, config

sortie = config.RACINE / "data" / "analyse" / "essais" / "cadre"; sortie.mkdir(parents=True, exist_ok=True)
deja = {}
for arg in sys.argv[1:]:
    url, _, deb = arg.partition("@"); debut = float(deb or 0); tid = url.rstrip("/").split("/")[-1]
    if url not in deja:
        d = pathlib.Path(tempfile.mkdtemp())
        try: x.telecharger(url, d)
        except Exception as e: print(tid, "téléchargement impossible :", str(e)[:120]); continue
        deja[url] = max(d.glob("*.mp4"), key=lambda f: f.stat().st_size, default=None)
    mp4 = deja[url]
    if mp4 is None: print(tid, "aucune vidéo"); continue
    s = suivi.suivre(mp4, debut, 6.0)
    if not s: print(tid, "suivi impossible"); continue
    tr, quoi = suivi.cadre(s)
    bilan = {"debut": debut, "largeur": s["largeur"], "hauteur": s["hauteur"], "cadre": quoi,
             "visages_vus": sum(1 for f in s.get("visages") or [] if f), "images": len(s["instants"])}
    cap = cv2.VideoCapture(str(mp4)); L, H = s["largeur"], s["hauteur"]; lignes = []
    part = quoi.get("part") or min(1.0, H * 9 / 16 / L); zoom = quoi.get("zoom", 1.0); cy = quoi.get("cy", 0.5)
    for k in range(0, len(s["instants"]), max(1, len(s["instants"]) // 6))[:6]:
        t = s["instants"][k]; cap.set(cv2.CAP_PROP_POS_MSEC, (debut + t) * 1000); ok, im = cap.read()
        if not ok: break
        cx = min((p for p in tr), key=lambda p: abs(p[0] - t))[1] if tr else 0.5
        lw = int(part * L); hh = int(H / zoom); x1 = int(min(max(0, cx * L - lw / 2), L - lw)); y1 = int(min(max(0, cy * H - hh / 2), H - hh))
        coupe = cv2.resize(im[y1:y1 + hh, x1:x1 + lw], (203, 360))
        v = im.copy(); e = max(2, L // 400)
        for c in s["brut"][k]:
            if c[0] == "personne": cv2.rectangle(v, (int((c[1] - c[3] / 2) * L), int((c[2] - c[4] / 2) * H)), (int((c[1] + c[3] / 2) * L), int((c[2] + c[4] / 2) * H)), (255, 255, 255), e)
        for f in (s.get("visages") or [[]] * (k + 1))[k]:
            cv2.rectangle(v, (int((f[0] - f[2] / 2) * L), int((f[1] - f[3] / 2) * H)), (int((f[0] + f[2] / 2) * L), int((f[1] + f[3] / 2) * H)), (0, 255, 255), e * 2)
        cv2.rectangle(v, (x1, y1), (x1 + lw, y1 + hh), (0, 255, 0), e * 2)
        cv2.putText(v, f"{debut + t:.1f} s", (16, 16 + 30 * e), 0, 0.5 * e, (255, 255, 255), e)
        g = cv2.resize(v, (int(360 * L / H), 360))
        lignes.append(np.hstack([g, np.zeros((360, 8, 3), np.uint8), coupe]))
    cap.release()
    nom = f"{tid}-{debut:g}"
    if lignes:
        l = max(x_.shape[1] for x_ in lignes)
        paires = [np.hstack(lignes[i:i + 2] + [np.zeros((360, l, 3), np.uint8)] * (2 - len(lignes[i:i + 2]))) for i in range(0, len(lignes), 2)]
        cv2.imwrite(str(sortie / f"{nom}.jpg"), np.vstack(paires), [cv2.IMWRITE_JPEG_QUALITY, 84])
    (sortie / f"{nom}.json").write_text(json.dumps(bilan, ensure_ascii=False, indent=1))
    print(nom, json.dumps(bilan, ensure_ascii=False))
