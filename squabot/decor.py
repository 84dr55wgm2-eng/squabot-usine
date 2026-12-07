"""Comprendre un décor (dessin ou photo) avant d'y placer des personnages : profondeur (Depth Anything V2 Small,
Apache-2.0), sol / murs / plafond, horizon et point de fuite, lumière. Sert au moteur de scène : pieds au sol, taille
selon la distance, ordre devant/derrière, tableaux sur un mur, déplacements le long du sol.

    python -m squabot.decor <image> [sortie.json]      # écrit l'analyse + <image>-analyse.jpg (contrôle visuel)
"""
import json, sys
from pathlib import Path
import numpy as np

_P = []


def profondeur(chemin, largeur=768):
    """Carte de proximité 0..1 (1 = tout près de la caméra), à la taille de l'image d'origine."""
    import cv2
    from PIL import Image
    if not _P:
        try:
            from transformers import pipeline
            _P.append(pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device="cpu"))
        except ImportError:                     # sur GitHub : le même modèle en ONNX (déjà en cache pour les images)
            _P.append(None)
    im = Image.open(chemin).convert("RGB"); w, h = im.size
    if _P[0] is None:
        from . import images
        rgb = np.array(im); k = 518 / min(w, h)
        tw, th = int(round(w * k / 14)) * 14, int(round(h * k / 14)) * 14
        if not images._sess:
            import onnxruntime as ort
            from . import modeles
            images._sess.append(ort.InferenceSession(modeles.chemin("depth.onnx"), providers=["CPUExecutionProvider"]))
        ses = images._sess[0]
        x = cv2.resize(rgb, (tw, th)).astype(np.float32) / 255
        x = ((x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]).transpose(2, 0, 1)[None].astype(np.float32)
        d = ses.run(None, {ses.get_inputs()[0].name: x})[0][0]
        d = (d - d.min()) / (d.max() - d.min() + 1e-6)
        return cv2.resize(d.astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    petit = im.copy(); petit.thumbnail((largeur, largeur))
    d = np.array(_P[0](petit)["predicted_depth"], dtype=np.float32)
    d = (d - d.min()) / (d.max() - d.min() + 1e-6)
    return cv2.resize(d, (w, h), interpolation=cv2.INTER_CUBIC)


def analyser(chemin):
    import cv2
    img = cv2.imread(str(chemin)); h, w = img.shape[:2]
    d = profondeur(chemin)
    lisse = cv2.GaussianBlur(d, (0, 0), max(3, w / 200))
    gy = cv2.Sobel(lisse, cv2.CV_32F, 0, 1, ksize=5); gx = cv2.Sobel(lisse, cv2.CV_32F, 1, 0, ksize=5)
    seuil = np.percentile(np.abs(gy), 60)
    sol = (gy > seuil) & (gy > 1.3 * np.abs(gx))                 # se rapproche quand on descend : le sol
    plafond = (gy < -seuil) & (-gy > 1.3 * np.abs(gx))           # se rapproche quand on monte : le plafond
    murs = (np.abs(gx) > seuil) & ~sol & ~plafond                # se rapproche vers un côté : mur latéral
    fond = (lisse < np.percentile(lisse, 12))                    # le plus loin : fond / mur du fond
    # on garde le sol relié au bas de l'image (pas les marches ou les cadres isolés)
    n, lab = cv2.connectedComponents(cv2.morphologyEx(sol.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8)))
    bas = set(np.unique(lab[-max(4, h // 40):, :])) - {0}
    sol = np.isin(lab, list(bas)) if bas else sol
    # point de fuite : centre de la zone la plus lointaine ; horizon : haut du sol, ou le point de fuite
    ys, xs = np.nonzero(fond)
    fuite = (float(np.median(xs)), float(np.median(ys))) if len(xs) else (w / 2, h / 2)
    lignes_sol = np.nonzero(sol.any(1))[0]
    horizon = float(min(fuite[1], lignes_sol.min())) if len(lignes_sol) else fuite[1]
    # mieux : les bords gauche et droit du sol sont des droites qui fuient vers le point de fuite ; leur croisement
    # donne l'horizon réel (une pièce vue de face, un couloir…)
    g, dr = [], []
    haut_sol = lignes_sol.min() if len(lignes_sol) else h
    for y in lignes_sol[::max(1, len(lignes_sol) // 60)]:
        if y < haut_sol + 0.25 * (h - haut_sol): continue       # le fond du sol (bord du mur du fond) fausserait les droites
        xs_s = np.nonzero(sol[y])[0]
        if len(xs_s) < 5: continue
        if xs_s[0] > w * 0.02: g.append((y, xs_s[0]))
        if xs_s[-1] < w * 0.98: dr.append((y, xs_s[-1]))
    if len(g) > 6 and len(dr) > 6:
        ag, bg = np.polyfit(*np.array(g).T, 1); ad, bd = np.polyfit(*np.array(dr).T, 1)
        if ag < -0.05 and ad > 0.05:                           # le sol s'élargit vers le bas des deux côtés
            yc = (bd - bg) / (ag - ad)
            if 0 < yc < haut_sol - 0.02 * h:
                horizon = float(yc); fuite = (float(ag * yc + bg), float(yc))
    # lumière : côté le plus clair (pour l'ombre portée, opposée)
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w]; poids = (gris / 255) ** 4
    lum = (float((xx * poids).sum() / poids.sum()), float((yy * poids).sum() / poids.sum()))
    a = {"largeur": w, "hauteur": h, "horizon": round(horizon, 1), "fuite": [round(fuite[0], 1), round(fuite[1], 1)],
         "lumiere": [round(lum[0], 1), round(lum[1], 1)],
         "part": {k: round(float(m.mean()), 3) for k, m in (("sol", sol), ("murs", murs), ("plafond", plafond), ("fond", fond))}}
    return a, {"sol": sol, "murs": murs, "plafond": plafond, "fond": fond, "profondeur": d}


def taille_personne(a, y_pieds, premier_plan=0.62):
    """Hauteur à l'écran d'un adulte dont les pieds touchent le sol à la ligne y (perspective : proportionnelle à
    la distance à l'horizon). `premier_plan` = hauteur relative d'un adulte dont les pieds sont au bas de l'image."""
    k = premier_plan * a["hauteur"] / max(1.0, a["hauteur"] - a["horizon"])
    return max(0.0, (y_pieds - a["horizon"]) * k)


def sur_le_sol(a, cartes, x, y):
    """Le point (x, y) est-il sur le sol ? (pieds d'un personnage)"""
    m = cartes["sol"]; x, y = int(min(max(x, 0), a["largeur"] - 1)), int(min(max(y, 0), a["hauteur"] - 1))
    return bool(m[max(0, y - 3):y + 4, max(0, x - 3):x + 4].any())


def zone_murale(a, cartes, largeur_cadre, hauteur_cadre):
    """Meilleur emplacement pour accrocher un tableau : une surface de mur (latéral ou du fond) assez grande, à hauteur
    d'yeux, sans sol ni plafond dedans. Renvoie (x, y) du coin haut-gauche, ou None."""
    import cv2
    murs = (cartes["murs"] | cartes["fond"]) & ~cartes["sol"] & ~cartes["plafond"]
    noyau = np.ones((max(3, int(hauteur_cadre)), max(3, int(largeur_cadre))), np.uint8)
    libre = cv2.erode(murs.astype(np.uint8), noyau, anchor=(0, 0))
    ys, xs = np.nonzero(libre)
    if not len(xs): return None
    cible_y = a["horizon"] - hauteur_cadre * 0.6                   # centre du cadre un peu au-dessus de l'horizon
    i = int(np.argmin(np.abs(ys + hauteur_cadre / 2 - cible_y) + 0.2 * np.abs(xs + largeur_cadre / 2 - a["largeur"] / 2)))
    return int(xs[i]), int(ys[i])


def controle(chemin, a, cartes, sortie):
    """Image de contrôle : sol en vert, murs en bleu, plafond en jaune, horizon en rouge, silhouettes à l'échelle."""
    import cv2
    img = cv2.imread(str(chemin)).astype(np.float32)
    for nom, coul in (("sol", (60, 220, 60)), ("murs", (230, 120, 40)), ("plafond", (40, 220, 230))):
        m = cartes[nom]; img[m] = img[m] * 0.55 + np.array(coul) * 0.45
    img = img.astype(np.uint8); hz = int(a["horizon"])
    cv2.line(img, (0, hz), (a["largeur"], hz), (0, 0, 255), 4)
    cv2.circle(img, tuple(int(v) for v in a["fuite"]), 14, (0, 0, 255), -1)
    for fx in (0.2, 0.5, 0.8):                                    # silhouettes à différentes profondeurs
        for fy in (0.6, 0.8, 0.97):
            x, y = int(a["largeur"] * fx), int(hz + (a["hauteur"] - hz) * fy)
            t = taille_personne(a, y)
            if t > 10 and sur_le_sol(a, cartes, x, y):
                cv2.rectangle(img, (int(x - t * 0.18), int(y - t)), (int(x + t * 0.18), y), (255, 255, 255), 3)
    cv2.imwrite(str(sortie), img)


if __name__ == "__main__":
    src = Path(sys.argv[1]); a, cartes = analyser(src)
    controle(src, a, cartes, src.with_name(src.stem + "-analyse.jpg"))
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else src.with_name(src.stem + "-decor.json")
    out.write_text(json.dumps(a, indent=1)); print(json.dumps(a))
