"""Tri des passages AVANT montage (refonte du 04/12) : on n'utilise jamais un morceau de clip qui raterait le contrôle.

Chaque clip source est profilé une fois (2 images/s) : image noire, blanche ou unie (carton de fin, fondu, écran de
titre), image floue par rapport au reste du clip. Une fenêtre (début, durée) n'est valide que si sa 1re seconde est
propre et qu'au plus 10 % de ses images sont mauvaises. Sinon on prend la fenêtre valide la plus proche.
"""
import re
import cv2, numpy as np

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


CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")


def textes_bas(mp4, total):
    """07/12 (leçon sous-titres-cjk) : la fabrique relit elle-même la bande où vont les sous-titres, chaque seconde.
    L'OCR de la veille ne passait que toutes les 2 s et ratait les sous-titres courts. → [{"t", "texte", "pos"}]"""
    if total > 150: return []
    try:
        from rapidocr import RapidOCR
        ocr = RapidOCR()
    except Exception:
        return []
    out, cap, t = [], cv2.VideoCapture(mp4), 0.5
    while t < total:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
        if not ok: break
        hh, ww = fr.shape[:2]; y0 = int(hh * 0.55)
        try: res = ocr(fr[y0:int(hh * 0.98)])
        except Exception: res = None
        boites = list(res.boxes) if res is not None and getattr(res, "boxes", None) is not None else []
        for txt, conf, b in zip((res.txts or []) if res is not None else [], (res.scores or []) if res is not None else [], boites):
            if conf > 0.6 and len(txt.strip()) > 1:
                out.append({"t": round(t, 2), "texte": txt.strip(),
                            "pos": [round(float(sum(p[0] for p in b)) / 4 / ww, 2), round((y0 + float(sum(p[1] for p in b)) / 4) / hh, 2)]})
        t += 1.0
    cap.release()
    return out


PAS = 0.5
_PROFILS = {}


def profil(mp4, textes=()):
    """[(t, défaut ou None)] pour tout le clip, en cache. `textes` : [{"t", "texte"}] lus à l'écran (OCR de la veille)."""
    if mp4 in _PROFILS: return _PROFILS[mp4]
    from .placement import nettete
    cap = cv2.VideoCapture(mp4)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / fps
    brut, t = [], 0.0
    while t < total:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
        if not ok: break
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        h, w = g.shape
        c = g[int(h * .1):int(h * .9), int(w * .1):int(w * .9)]          # hors bords (bandes, logos)
        petit = cv2.resize(c, (240, int(240 * c.shape[0] / max(1, c.shape[1]))))
        brut.append((round(t, 2), float(c.mean()), float(c.std()), nettete(c),
                     float(cv2.Canny(cv2.GaussianBlur(petit, (5, 5), 0), 60, 150).mean())))
        t += PAS
    cap.release()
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
    sous = [x["t"] for x in textes or () if sous_titre(x)]
    def marque(t):
        if any(a - 0.5 <= t <= a + 2.0 for a in ang): return "sous-titres anglais"
        if any(a - 0.5 <= t <= a + 2.0 for a in sous): return "sous-titres incrustés"
    if sous: out = [(t, d or marque(t)) for t, d in out]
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
