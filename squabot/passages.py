"""Tri des passages AVANT montage (refonte du 04/12) : on n'utilise jamais un morceau de clip qui raterait le contrôle.

Chaque clip source est profilé une fois (2 images/s) : image noire, blanche ou unie (carton de fin, fondu, écran de
titre), image floue par rapport au reste du clip. Une fenêtre (début, durée) n'est valide que si sa 1re seconde est
propre et qu'au plus 10 % de ses images sont mauvaises. Sinon on prend la fenêtre valide la plus proche.
"""
import re
import cv2, numpy as np
from pathlib import Path

# sous-titre anglais incrusté (lu par l'OCR de la veille 𝕏) : au moins 4 mots dont 2 mots-outils anglais
ANGLAIS = re.compile(r"\b(the|you|and|to|is|it|that|what|this|of|my|your|are|was|i'm|don't|unless|just|we|he|she)\b", re.I)



def sous_titre(x):
    """Texte lu à l'écran qui est un sous-titre incrusté de la source, quelle que soit sa langue (05/12 : extrait Brut
    sous-titré en français mêlé à nos sous-titres, Pedro Pascal) : phrase anglaise, ou ≥ 2 mots centrés dans la
    moitié basse / le milieu de l'image (là où vont nos sous-titres)."""
    txt = str(x.get("texte", "")); mots = txt.split()
    if len(mots) >= 4 and len(ANGLAIS.findall(txt)) >= 2: return True
    pos = x.get("pos")
    # 07/12 (leçon sous-titres-cjk : chinois sous le pick-up GTA, le pamplemousse, le bœuf siphonné) : une phrase en
    # chinois, japonais ou coréen n'a pas d'espaces — on compte ses caractères, pas ses mots ; et les sous-titres d'une
    # vidéo carrée descendent jusqu'à 95 % de la hauteur.
    cjk = len(CJK.findall(txt))
    return bool(pos and (len(mots) >= 2 or cjk >= 3) and 0.25 <= pos[0] <= 0.75 and 0.4 <= pos[1] <= 0.96)


FIXE = (4, 5.0)     # vu au moins 4 fois, sur au moins 5 secondes : un texte qui ne change pas n'est pas un dialogue


def textes_fixes(textes):
    """11/12 (vidéo « Henry sur Mbappé » regardée en grand : le logo « CBS SPORTS » du micro flouté comme un sous-titre) :
    un sous-titre de dialogue CHANGE toutes les 1 à 3 secondes. Le même texte relu à l'identique au moins 4 fois sur au
    moins 5 secondes est écrit sur un objet ou un décor (logo de micro, panneau, maillot, tableau de score) : on ne le
    floute pas et il ne fait pas jeter le passage. → ensemble des textes fixes (normalisés)."""
    vus = {}
    for x in textes or ():
        k = re.sub(r"[^a-z0-9\u00c0-\uffff]", "", str(x.get("texte", "")).lower())
        if len(k) >= 2: vus.setdefault(k, []).append(float(x.get("t", 0)))
    return {k for k, ts in vus.items() if len(set(ts)) >= FIXE[0] and max(ts) - min(ts) >= FIXE[1]}


def _fixe(x, fixes):
    return re.sub(r"[^a-z0-9\u00c0-\uffff]", "", str(x.get("texte", "")).lower()) in fixes


CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")


def images_aux_instants(mp4, instants):
    """11/12 (vitesse) : lit le clip D'UNE TRAITE et rend l'image de chaque instant demandé. Avant, chaque image
    coûtait un saut dans le fichier (~0,1 s) : 210 sauts pour un clip de 70 s, soit ~27 s perdues par clip."""
    cap = cv2.VideoCapture(str(mp4)); fps = cap.get(cv2.CAP_PROP_FPS) or 30
    voulus, i, n = sorted(float(t) for t in instants), 0, 0
    try:
        while i < len(voulus) and cap.grab():
            if n / fps + 1e-6 >= voulus[i]:
                ok, fr = cap.retrieve()
                if not ok: break
                while i < len(voulus) and n / fps + 1e-6 >= voulus[i]:
                    yield voulus[i], fr; i += 1
            n += 1
    finally:
        cap.release()


def textes_bas(mp4, total):
    """07/12 (leçon sous-titres-cjk) : la fabrique relit elle-même la bande où vont les sous-titres, chaque seconde.
    L'OCR de la veille ne passait que toutes les 2 s et ratait les sous-titres courts. → [{"t", "texte", "pos"}]"""
    if total > 150: return []
    # 11/12 (vitesse) : la lecture d'un clip (≈ 1 s par seconde de clip) est gardée à côté de lui : une vidéo remontée
    # ou corrigée ne la refait pas
    import json
    garde = Path(str(mp4) + ".textes_bas.json")
    try:
        g = json.loads(garde.read_text())
        if g.get("taille") == Path(mp4).stat().st_size and g.get("total") == round(total, 1): return g["textes"]
    except Exception:
        pass
    try:
        from rapidocr import RapidOCR
        ocr = RapidOCR()
    except Exception:
        return []
    out, instants, t = [], [], 0.5
    while t < total: instants.append(t); t += 1.0
    for t, fr in images_aux_instants(mp4, instants):
        hh, ww = fr.shape[:2]; y0 = int(hh * 0.55)
        try: res = ocr(fr[y0:int(hh * 0.98)])
        except Exception: res = None
        boites = list(res.boxes) if res is not None and getattr(res, "boxes", None) is not None else []
        for txt, conf, b in zip((res.txts or []) if res is not None else [], (res.scores or []) if res is not None else [], boites):
            if conf > 0.6 and len(txt.strip()) > 1:
                out.append({"t": round(t, 2), "texte": txt.strip(),
                            "pos": [round(float(sum(p[0] for p in b)) / 4 / ww, 2), round((y0 + float(sum(p[1] for p in b)) / 4) / hh, 2)],
                            # 07/12 (créateur : « le flou couvre juste les pixels du sous-titre, pas plus, pas moins ») : cadre exact
                            "boite": [round(min(p[0] for p in b) / ww, 3), round((y0 + min(p[1] for p in b)) / hh, 3),
                                      round(max(p[0] for p in b) / ww, 3), round((y0 + max(p[1] for p in b)) / hh, 3)]})
    try: garde.write_text(json.dumps({"taille": Path(mp4).stat().st_size, "total": round(total, 1), "textes": out}, ensure_ascii=False, default=float))
    except Exception: pass
    return out


PAS = 0.5
_PROFILS = {}
BANDES = {}     # clip → (haut, bas) en fraction de hauteur : bande des sous-titres de la source, à flouter


MAX_FLOUS = 12
EFFACE = 0.3    # rayon de la médiane qui efface le texte, en part de la hauteur de la ligne
FONDU = 0.45    # débord du flou autour du texte, en part de sa hauteur : c'est là que le flou s'efface


def _hauteur(mp4):
    try:
        cap = cv2.VideoCapture(str(mp4)); h = cap.get(cv2.CAP_PROP_FRAME_HEIGHT); cap.release()
        return float(h) or 720.0
    except Exception:
        return 720.0


def regrouper_flous(morceaux, maxi=MAX_FLOUS):
    """10/12 (leçon flous-regroupes) : un sous-titre lu chaque seconde donnait un flou PAR lecture (71 flous enchaînés
    pour 5 s d'extrait : ffmpeg dépassait 10 min et toute la fabrication tombait). Les lectures du même sous-titre
    (même endroit, moments qui se suivent) deviennent UN flou tenu ; au-delà de `maxi`, on fusionne par ligne."""
    def fusion(tol_x):
        groupes = []
        for a, b, x0, y0, w, h in sorted(morceaux):
            for g in groupes:
                rec_y = min(g[3] + g[5], y0 + h) - max(g[3], y0)
                rec_x = min(g[2] + g[4], x0 + w) - max(g[2], x0)
                if a <= g[1] + 0.3 and rec_y > 0.5 * min(g[5], h) and (tol_x or rec_x > 0.3 * min(g[4], w)):
                    nx0, ny0 = min(g[2], x0), min(g[3], y0)
                    g[4], g[5] = max(g[2] + g[4], x0 + w) - nx0, max(g[3] + g[5], y0 + h) - ny0
                    g[2], g[3], g[1] = nx0, ny0, max(g[1], b); break
            else: groupes.append([a, b, x0, y0, w, h])
        return groupes
    g = fusion(False)
    if len(g) > maxi: g = fusion(True)
    if len(g) > maxi:       # dernier recours : une seule bande, tout le temps où il y a du texte
        x0 = min(m[2] for m in g); y0 = min(m[3] for m in g)
        g = [[min(m[0] for m in g), max(m[1] for m in g), x0, y0,
              max(m[2] + m[4] for m in g) - x0, max(m[3] + m[5] for m in g) - y0]]
    return [tuple(m) for m in g]


def bande_active(mp4, debut, duree):
    """(haut, bas) en fraction de la hauteur de la SOURCE : la ligne de sous-titre de la source effacée pendant cet
    extrait (la plus fréquente), ou None. Sert à poser NOTRE sous-titre au même endroit (créateur, 11/12)."""
    bt = BANDES.get(str(mp4))
    if not bt: return None
    l = [(y0, y1) for t, (x0, y0, x1, y1) in bt if debut - 0.6 <= t <= debut + duree + 0.6 and x1 - x0 > 0.2]
    if not l: return None
    l.sort(key=lambda b: (b[0] + b[1]) / 2); y0, y1 = l[len(l) // 2]
    return float(y0), float(y1)


def bande_en_sortie(mp4, debut, duree, haut_sortie, zoom=1.0, cy=0.5, bords=None, large=None):
    """Où tombe cette ligne effacée dans l'image finale : (centre en px, hauteur en px), ou None si elle sort du cadre.
    `bords` = (x, y, l, h) du recadrage des bandes noires ; `large` = part de la hauteur occupée par l'image en cadre
    large (image entière au centre) ; sinon recadrage plein écran de zoom `zoom` centré en hauteur sur `cy`."""
    b = bande_active(mp4, debut, duree)
    if not b: return None
    hs = _hauteur(mp4); y0, y1 = b
    if bords: y0, y1 = (y0 * hs - bords[1]) / bords[3], (y1 * hs - bords[1]) / bords[3]
    if large is not None:
        haut = (1 - large) / 2; y0, y1 = haut + y0 * large, haut + y1 * large
    else:
        z = max(1.0, float(zoom)); dec = min(max(0.0, cy - 0.5 / z), 1 - 1 / z)
        y0, y1 = (y0 - dec) * z, (y1 - dec) * z
    if y0 < 0.02 or y1 > 0.98: return None
    return round((y0 + y1) / 2 * haut_sortie), round((y1 - y0) * haut_sortie)


def flou_bande(mp4, debut=0.0, marge=0.008, fenetre=120.0, maxi=MAX_FLOUS):
    """Début de chaîne ffmpeg qui floute UNIQUEMENT le cadre de chaque sous-titre de la source, pendant qu'il est à
    l'écran (OCR chaque seconde : ±0,6 s autour de la lecture). Vide s'il n'y en a pas. `debut` = seconde de source où
    commence l'extrait (l'horloge du filtre repart de 0)."""
    bt = BANDES.get(str(mp4))
    if not bt: return ""
    morceaux, n = [], 0
    for t, (x0, y0, x1, y1) in sorted(bt):
        a, b = t - 0.6 - debut, t + 0.6 - debut
        # 08/12 (leçon ffmpeg-fige, cause trouvée) : seulement les sous-titres DANS l'extrait — avant, un extrait de 3 s
        # d'un clip de 48 s empilait ~96 flous (tout le clip) et ffmpeg dépassait 10 min
        if b < 0 or a > fenetre: continue
        x0, y0 = max(0.0, x0 - marge), max(0.0, y0 - marge)
        w, h = min(1.0, x1 + marge) - x0, min(1.0, y1 + marge) - y0
        if w <= 0.01 or h <= 0.005: continue
        morceaux.append((max(0.0, a), b, x0, y0, w, h)); n += 1
    if not morceaux: return ""
    morceaux = regrouper_flous(morceaux, maxi)
    # 11/12 (créateur : « on remarque tellement qu'il y a quelque chose de flouté ») : verre dépoli. Le flou déborde
    # du texte et s'efface en dégradé (plus de rectangle net), et sa force suit la hauteur réelle du texte.
    hs = _hauteur(mp4)
    ch, cur = "null[fsin];", "fsin"
    for i, (a, b, x0, y0, w, h) in enumerate(morceaux):
        fy = min(FONDU * h, 0.03); fx = fy * 0.6
        X0, Y0 = max(0.0, x0 - fx), max(0.0, y0 - fy)
        W, H = min(1.0, x0 + w + fx) - X0, min(1.0, y0 + h + fy) - Y0
        # d'abord EFFACER le texte (médiane plus large que le trait : la lettre disparaît, le décor reste), puis un
        # flou léger : plus de halo gris à la place d'un texte blanc sur une scène sombre
        med = int(max(4, min(24, EFFACE * h * hs)))
        sig = max(3.0, min(14.0, 0.18 * h * hs)); bord = max(2.0, fy * hs * 0.55)
        ch += (f"[{cur}]split[fa{i}][fb{i}];[fb{i}]crop=iw*{W:.4f}:ih*{H:.4f}:iw*{X0:.4f}:ih*{Y0:.4f},split[fc{i}][fm{i}];"
               f"[fc{i}]median=radius={med}:radiusV={med},gblur=sigma={sig:.1f}:steps=2[fg{i}];"
               f"[fm{i}]drawbox=c=black:t=fill,drawbox=x=iw*{(x0 - X0) / W:.3f}:y=ih*{(y0 - Y0) / H:.3f}:"
               f"w=iw*{w / W:.3f}:h=ih*{h / H:.3f}:c=white:t=fill,gblur=sigma={bord:.1f}:steps=2,format=gray,lut=y='clip((val-16)*1.45,0,255)'[fn{i}];"
               f"[fg{i}][fn{i}]alphamerge[fd{i}];"
               f"[fa{i}][fd{i}]overlay=main_w*{X0:.4f}:main_h*{Y0:.4f}:enable='between(t,{a:.2f},{b:.2f})'[fo{i}];")
        cur = f"fo{i}"
    return ch + f"[{cur}]"


def profil(mp4, textes=()):
    """[(t, défaut ou None)] pour tout le clip, en cache. `textes` : [{"t", "texte"}] lus à l'écran (OCR de la veille)."""
    if mp4 in _PROFILS: return _PROFILS[mp4]
    from .placement import nettete
    cap = cv2.VideoCapture(mp4)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / fps
    cap.release()
    brut, instants, t = [], [], 0.0
    while t < total: instants.append(t); t += PAS
    for t, fr in images_aux_instants(mp4, instants):
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        h, w = g.shape
        c = g[int(h * .1):int(h * .9), int(w * .1):int(w * .9)]          # hors bords (bandes, logos)
        petit = cv2.resize(c, (240, int(240 * c.shape[0] / max(1, c.shape[1]))))
        brut.append((round(t, 2), float(c.mean()), float(c.std()), nettete(c),
                     float(cv2.Canny(cv2.GaussianBlur(petit, (5, 5), 0), 60, 150).mean())))
    nets = sorted(x[3] for x in brut if 25 <= x[1] <= 230 and x[2] >= 14)
    ref = nets[len(nets) // 2] if nets else 0
    # 07/12 (silencieux : 4 s de mur vide en fin de vidéo, l'arme sortie du champ) : une image presque sans contours
    # face au reste du clip est « vide » (le sujet est parti) ; défaut comme le flou (≤ 10 % par fenêtre)
    bords = sorted(x[4] for x in brut)
    ref_b = bords[len(bords) // 2] if bords else 0
    out = []
    for t, m, sd, n, eb in brut:
        if m < 25: d = "noir"
        elif m > 230 or (m > 210 and sd < 60): d = "blanc"            # écran blanc, même avec du texte dessus
        elif sd < 14: d = "uni"                     # carton de couleur, fondu
        elif ref_b > 2.0 and eb < 0.15 * ref_b: d = "vide"      # avant le flou : le flou est ignoré sur un début choisi
        elif ref and n < 0.35 * ref: d = "flou"
        else: d = None
        out.append((t, d))
    textes = list(textes or ()) + textes_bas(mp4, total)
    ang = [x["t"] for x in textes or () if len(str(x.get("texte", "")).split()) >= 4
           and len(ANGLAIS.findall(str(x.get("texte", "")))) >= 2]
    fixes = textes_fixes(textes); textes = [x for x in textes or () if not _fixe(x, fixes)]
    sous = [x["t"] for x in textes or () if sous_titre(x)]
    # 07/12 (créateur : « un flou par-dessus les sous-titres, et nos sous-titres par-dessus ») : les sous-titres de la
    # source ne font plus jeter le passage ; la fabrique floute leur bande (leçon flou-sous-titres-source).
    # 07/12 (créateur : « pas plus, pas moins ») : seulement le cadre exact de chaque sous-titre, au moment où il est à l'écran
    bt = [(x["t"], x["boite"]) for x in textes or () if x.get("boite") and (sous_titre(x) or len(ANGLAIS.findall(str(x.get("texte", "")))) >= 2)]
    if bt: BANDES[mp4] = bt
    def marque(t):
        if mp4 in BANDES: return None
        if any(a - 0.5 <= t <= a + 2.0 for a in ang): return "sous-titres anglais"
        if any(a - 0.5 <= t <= a + 2.0 for a in sous): return "sous-titres incrustés"
    if sous or ang: out = [(t, d or marque(t)) for t, d in out]
    _PROFILS[mp4] = out
    return out


def valide(prof, debut, duree):
    # 07/12 (leçon fenetre-dans-le-clip : 37 passages noirs en 3 jours, ex. pick-up GTA, clip de 12,8 s lu de 7 à 15 s) :
    # une fenêtre qui DÉBORDE après la fin du clip n'est pas valide — avant, seules les images existantes étaient
    # vérifiées, et tout ce qui dépassait sortait en noir.
    if not prof or debut < -1e-6 or debut + duree > prof[-1][0] + PAS + 0.15: return False
    f = [d for t, d in prof if debut - 1e-6 <= t < debut + duree]
    if not f: return False
    tete = [d for t, d in prof if debut - 1e-6 <= t < debut + 1.0]
    # 06/12 (Mourinho : 1,2 s d'écran noir en fin de vidéo) : noir, blanc ou uni ne sont JAMAIS tolérés dans la fenêtre
    return not any(tete) and not any(d in UNIS for d in f) and sum(1 for d in f if d) <= 0.1 * len(f)


UNIS = ("noir", "blanc", "uni")


def corriger(mp4, debut, duree, deja=(), textes=(), explicite=False):
    """Début propre le plus proche de `debut` (fenêtre de `duree` secondes de source), hors passages déjà montrés.
    Rend (début, défauts évités) ; si aucun passage du clip n'est propre, rend (début, "aucun").
    05/12 (manège v4, leçon flou-action) : `explicite` = seconde choisie par le rédacteur sur la planche. Le « flou » est
    relatif à la médiane du clip : dans une vidéo au téléphone, l'ACTION (bougé) paraît floue face aux plans calmes et
    tous les plans étaient repoussés après elle. Pour un début explicite, le flou ne compte pas et on ne bouge que de 3 s
    au plus (noir, blanc, carton, sous-titres restent interdits)."""
    try:
        prof = profil(mp4, textes)
    except Exception:
        return debut, None
    if explicite: prof = [(t, None if d == "flou" else d) for t, d in prof]
    if not prof or valide(prof, debut, duree): return debut, None
    fin_clip = prof[-1][0] + PAS
    deja_vu = lambda d: any(d < b and d + duree > a for a, b in deja)
    candidats = sorted((abs(t - debut), t) for t, _ in prof if t + duree <= fin_clip + 0.3 and not deja_vu(t)
                       and (not explicite or abs(t - debut) <= 3.0))
    for _, t in candidats:
        if valide(prof, t, duree):
            evites = sorted({d for x, d in prof if debut <= x < debut + duree and d})
            return t, ", ".join(evites)
    if explicite and not any(d for x, d in prof if debut <= x < debut + 1.0) \
            and not any(d in UNIS + ("vide",) for x, d in prof if debut <= x < debut + duree): return debut, None
    return debut, "aucun"


def repli(mp4, debut, duree, deja=(), textes=()):
    """04/12 (Ronaldo : 9 s d'image figée en fin de vidéo) : quand aucun passage neuf et propre n'existe, on ne fige
    JAMAIS l'image. Dans l'ordre : 1) un passage propre déjà montré (un « replay », recadré plus serré),
    2) un passage propre plus court joué au ralenti fluide (jusqu'à ×1,6).
    → (début, ralenti, "replay" | "ralenti") ou None."""
    try:
        prof = profil(mp4, textes)
    except Exception:
        return None
    if not prof: return None
    fin_clip = prof[-1][0] + PAS
    for lent in (1.0, 1.25, 1.6):
        d = duree / lent
        neufs = [t for t, _ in prof if t + d <= fin_clip + 0.3 and not any(t < b and t + d > a for a, b in deja)]
        tous = [t for t, _ in prof if t + d <= fin_clip + 0.3]
        for liste, mode in ((neufs, "ralenti"), (tous, "replay")):
            for t in sorted(liste, key=lambda x: abs(x - debut)):
                if valide(prof, t, d): return t, lent, (mode if lent > 1 or mode == "replay" else "ralenti")
    return None
