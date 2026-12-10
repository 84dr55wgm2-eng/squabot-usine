"""Essai « ballon vu de loin » : sur de vrais clips, compare le détecteur sur l'image entière et la relecture par tuiles,
dessine le résultat sur une planche (jaune = ballon gardé, rouge = faux ballon retiré, blanc = joueurs) et mesure le cadre qui suit.
→ data/analyse/essais/ballon/<id>.jpg et <id>.json (dépôt privé). Rien d'autre n'est modifié."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import json, time, tempfile
import cv2, numpy as np
from squabot import x, suivi, config

sortie = config.RACINE / "data" / "analyse" / "essais" / "ballon"; sortie.mkdir(parents=True, exist_ok=True)
kb = next(c for c, n in suivi.CLASSES.items() if n == "ballon"); kp = next(c for c, n in suivi.CLASSES.items() if n == "personne")
for url in sys.argv[1:]:
    tid = url.rstrip("/").split("/")[-1]
    d = pathlib.Path(tempfile.mkdtemp())
    try: x.telecharger(url, d)
    except Exception as e: print(tid, "téléchargement impossible :", str(e)[:120]); continue
    mp4 = max(d.glob("*.mp4"), key=lambda f: f.stat().st_size, default=None)
    if mp4 is None: print(tid, "aucune vidéo"); continue
    cap = cv2.VideoCapture(str(mp4)); L, H = int(cap.get(3)), int(cap.get(4)); duree = cap.get(7) / max(1.0, cap.get(5))
    vignettes, bilan = [], {"largeur": L, "hauteur": H, "duree": round(duree, 1), "images": 0, "larges": 0, "ballon_entier": 0, "ballon_tuiles": 0,
                            "s_entier": 0.0, "s_tuiles": 0.0}
    t = 0.0
    while t < min(duree, 60.0):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, im = cap.read()
        if not ok: break
        t0 = time.time(); det = suivi.sans_tribunes(im, suivi.detecter(im, 0.12)); bilan["s_entier"] += time.time() - t0
        bilan["images"] += 1
        if suivi.plan_large(det):
            bilan["larges"] += 1
            avant = [b for b in det if b[5] == kb and b[4] >= 0.3]
            t0 = time.time(); det2, k = suivi.ballons(im, det); bilan["s_tuiles"] += time.time() - t0
            apres = [b for b in det2 if b[5] == kb and b[4] >= 0.3]
            jetes = [b for b in avant if b not in apres]
            bilan["ballon_entier"] += bool(avant); bilan["ballon_tuiles"] += bool(apres); bilan["faux_retires"] = bilan.get("faux_retires", 0) + len(jetes)
            if len(vignettes) < 12 and (apres or jetes or bilan["larges"] % 4 == 0):
                v = im.copy()
                for b in det:
                    if b[5] == kp: cv2.rectangle(v, (int(b[0] * L), int(b[1] * H)), (int(b[2] * L), int(b[3] * H)), (255, 255, 255), 1)
                for b, coul in [(b, (0, 255, 255)) for b in apres] + [(b, (0, 0, 255)) for b in jetes]:
                    c = (int((b[0] + b[2]) / 2 * L), int((b[1] + b[3]) / 2 * H))
                    cv2.circle(v, c, max(14, int(0.02 * L)), coul, 3); cv2.putText(v, f"{b[4]:.2f}", (c[0] + 18, c[1] - 12), 0, 0.8, coul, 2)
                cv2.putText(v, f"{t:.1f} s", (16, 40), 0, 1.1, (255, 255, 255), 3)
                vignettes.append(cv2.resize(v, (640, int(640 * H / L))))
        t += 0.5
    cap.release()
    for k in ("s_entier", "s_tuiles"): bilan[k] = round(bilan[k], 1)
    # le cadre qui suit, sur le passage large le plus long du début (6 s)
    try:
        expr, quoi = suivi.axe(mp4, 0.0, min(6.0, duree)); bilan["cadre"] = quoi
    except Exception as e: bilan["cadre"] = str(e)[:100]
    if vignettes:
        h = vignettes[0].shape[0]; lignes = []
        for i in range(0, len(vignettes), 3):
            l = vignettes[i:i + 3] + [np.zeros((h, 640, 3), np.uint8)] * (3 - len(vignettes[i:i + 3])); lignes.append(np.hstack(l))
        cv2.imwrite(str(sortie / f"{tid}.jpg"), np.vstack(lignes), [cv2.IMWRITE_JPEG_QUALITY, 82])
    (sortie / f"{tid}.json").write_text(json.dumps(bilan, ensure_ascii=False, indent=1))
    print(tid, json.dumps(bilan, ensure_ascii=False))
