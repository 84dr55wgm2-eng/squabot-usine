"""Tri des passages AVANT montage (refonte du 04/12) : on n'utilise jamais un morceau de clip qui raterait le contrôle.

Chaque clip source est profilé une fois (2 images/s) : image noire, blanche ou unie (carton de fin, fondu, écran de
titre), image floue par rapport au reste du clip. Une fenêtre (début, durée) n'est valide que si sa 1re seconde est
propre et qu'au plus 10 % de ses images sont mauvaises. Sinon on prend la fenêtre valide la plus proche.
"""
import json, re, subprocess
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


SOUS_AVANT, SOUS_APRES = 0.5, 2.0   # un sous-titre lu à t est à l'écran de t − 0,5 s à t + 2 s (veille : lecture toutes les 2 s)
GLISSE_SOUS = 3.0   # s : un plan propre mais sous-titré glisse au plus de 3 s vers un passage sans texte (même moment montré)
_SOUS = {}          # clip → instants des sous-titres de la source repérés à la fabrication


VEILLE_AVANT, VEILLE_APRES = 1.5, 3.5   # sans relevé complet : un texte n'est noté qu'à sa 1re lecture (toutes les 2 s)
BANDE_Y = 0.04      # écart de hauteur (part de l'image) : un mot seul à la hauteur des sous-titres en est un (« Apple. »)
PLAFOND_VEILLE = 80  # la veille garde au plus 80 textes : au-delà, la suite du clip est inconnue


def _phrase(x):
    txt = str(x.get("texte", ""))
    return sous_titre(x) or (len(txt.split()) >= 4 and len(ANGLAIS.findall(txt)) >= 2)


def _dans_bande_y(p, bandes):
    return 0.15 <= float(p[0]) <= 0.85 and any(abs(float(p[1]) - y) <= BANDE_Y for y in bandes)


def _sous_et_bandes(textes, ratio=9 / 16):
    """(lignes de sous-titres de la source, hauteurs de leur bande), textes fixes (logo, panneau, score) exclus."""
    li = lignes(list(textes or ()), ratio); fixes = textes_fixes(li)
    subs = [x for x in li if not _fixe(x, fixes) and _phrase(x)]
    bandes = sorted({round(float(x["pos"][1]), 2) for x in subs if x.get("pos")})
    # un mot seul posé dans la bande des sous-titres en fait partie (Family Guy : « Orange? / Apple. » toutes les 2 s)
    pris = {id(x) for x in subs}
    subs += [x for x in li if id(x) not in pris and not _fixe(x, fixes) and x.get("pos") and _dans_bande_y(x["pos"], bandes)]
    return subs, bandes


def instants_sous_titres(textes, ratio=9 / 16):
    """12/12 (leçon sous-titres-plage-par-plage) : instants où un sous-titre de la source est lu (toutes langues)."""
    return sorted({round(float(x.get("t", x.get("de", 0)) or 0), 2) for x in _sous_et_bandes(textes, ratio)[0]})


def plages_sans_texte(textes, duree, mini=0.0, ratio=9 / 16, lectures=None):
    """12/12 (leçon sous-titres-plage-par-plage : 304 clips jetés en 10 passages du rédacteur pour quelques secondes de
    sous-titres) : passages du clip SANS sous-titre de la source → [[de, à], …] d'au moins `mini` secondes.
    `lectures` = relevé de la veille [[t, [[x, y], …]], …] à CHAQUE instant lu (vides compris) : on sait alors où il n'y
    a rien. Sans relevé (clips regardés avant), on compte large : chaque texte n'y est noté qu'à sa première lecture."""
    duree = float(duree or 0)
    if duree <= 0: return []
    subs, bandes = _sous_et_bandes(textes, ratio)
    if not subs: out = [[0.0, round(duree, 1)]]
    elif lectures:
        # un texte relu au même endroit ≥ 4 fois sur ≥ 5 s (logo, filigrane, score) n'est pas un sous-titre
        vus = {}
        for t, pts in lectures:
            for p in pts or []:
                if len(p) > 2: vus.setdefault((p[2], round(float(p[0]) / 0.05), round(float(p[1]) / 0.05)), set()).add(float(t))
        fixes_l = {k for k, ts in vus.items() if len(ts) >= FIXE[0] and max(ts) - min(ts) >= FIXE[1]}
        def lu(p): return _dans_bande_y(p, bandes) and not (len(p) > 2 and (p[2], round(float(p[0]) / 0.05), round(float(p[1]) / 0.05)) in fixes_l)
        pris = sorted((float(t), any(lu(p) for p in (pts or []))) for t, pts in lectures if float(t) < duree)
        out, i = [], 0
        while i < len(pris):
            if pris[i][1]: i += 1; continue
            j = i
            while j + 1 < len(pris) and not pris[j + 1][1]: j += 1
            a = 0.0 if i == 0 else max(pris[i - 1][0], pris[i][0] - 0.5)       # entre deux lectures : on reste prudent
            b = duree if j == len(pris) - 1 else min(pris[j + 1][0], pris[j][0] + 0.5)
            out.append([round(a, 1), round(b, 1)]); i = j + 1
    else:
        ons = sorted({float(x.get("t", x.get("de", 0)) or 0) for x in subs})
        occ = [(min(duree, max(0.0, t - VEILLE_AVANT)), min(duree, t + VEILLE_APRES)) for t in ons]   # borné au clip
        if len(textes or ()) >= PLAFOND_VEILLE: occ.append((ons[-1], duree))
        out, a = [], 0.0
        for d, f in sorted(occ):
            if d > a: out.append([round(a, 1), round(d, 1)])
            a = max(a, f)
        if a < duree: out.append([round(a, 1), round(duree, 1)])
    return [p for p in out if p[1] - p[0] >= mini - 1e-6]


def sur_sous_titres(mp4, debut, duree):
    """Le passage [debut ; debut + duree] montre-t-il un sous-titre de la source repéré à la fabrication ?"""
    return any(debut - SOUS_APRES < a < debut + duree + SOUS_AVANT for a in _SOUS.get(str(mp4), ()))


FIXE = (4, 5.0)     # vu au moins 4 fois, sur au moins 5 secondes : un texte qui ne change pas n'est pas un dialogue
LEGENDE_LARGE = 0.3  # 12/12 : une ligne aussi large, dans la zone des sous-titres, est une légende, jamais un logo


def _legende_large(x):
    b = x.get("boite")
    return bool(b) and float(b[2]) - float(b[0]) >= LEGENDE_LARGE and 0.4 <= (float(b[1]) + float(b[3])) / 2 <= 0.96


def textes_fixes(textes):
    """11/12 (vidéo « Henry sur Mbappé » regardée en grand : le logo « CBS SPORTS » du micro flouté comme un sous-titre) :
    un sous-titre de dialogue CHANGE toutes les 1 à 3 secondes. Le même texte relu à l'identique au moins 4 fois sur au
    moins 5 secondes est écrit sur un objet ou un décor (logo de micro, panneau, maillot, tableau de score) : on ne le
    floute pas et il ne fait pas jeter le passage. → ensemble des textes fixes (normalisés).
    12/12 : une légende LARGE posée dans la zone des sous-titres (≥ 30 % de la largeur) n'est jamais un logo, même tenue
    longtemps : c'est le texte du créateur d'origine, il est effacé (leçon sous-titres-source-effaces)."""
    vus = {}
    for x in textes or ():
        if _legende_large(x): continue
        k = re.sub(r"[^a-z0-9\u00c0-\uffff]", "", str(x.get("texte", "")).lower())
        if len(k) >= 2: vus.setdefault(k, []).append(float(x.get("t", 0)))
    return {k for k, ts in vus.items() if len(set(ts)) >= FIXE[0] and max(ts) - min(ts) >= FIXE[1]}


def lignes(textes, ratio=9 / 16):
    """12/12 (créateur, Frigo Drama « ballon en chocolat » : « AVELLANAS TOSTADAS » resté lisible, « LUEGO » à moitié
    flouté) : l'OCR coupe souvent une ligne de sous-titre en mots (« AVELLANAS » + « HOSTADAS ») ; un mot seul n'est pas
    un sous-titre, il n'était donc pas effacé. Les lectures d'un même instant posées sur la même ligne et proches
    (écart < 1,5 hauteur de ligne) deviennent UNE lecture, texte joint de gauche à droite. `ratio` = largeur / hauteur
    de l'image (pour comparer un écart horizontal à une hauteur)."""
    par_t, out = {}, []
    for x in textes or ():
        if not x.get("boite"): out.append(x); continue
        par_t.setdefault(round(float(x.get("t", 0)), 2), []).append(x)
    for t, l in sorted(par_t.items()):
        groupes = []
        for x in sorted(l, key=lambda x: float(x["boite"][0])):
            b = [float(v) for v in x["boite"]]; h = b[3] - b[1]
            for g in groupes:
                gb = g["boite"]; gh = gb[3] - gb[1]
                if min(gb[3], b[3]) - max(gb[1], b[1]) > 0.5 * min(gh, h) and (b[0] - gb[2]) * ratio < 1.5 * max(gh, h):
                    g["texte"] = f'{g["texte"]} {str(x.get("texte", "")).strip()}'.strip()
                    g["boite"] = [min(gb[0], b[0]), min(gb[1], b[1]), max(gb[2], b[2]), max(gb[3], b[3])]
                    if "conf" in g or "conf" in x: g["conf"] = min(float(g.get("conf", 1.0)), float(x.get("conf", 1.0)))
                    break
            else:
                groupes.append(dict(x, texte=str(x.get("texte", "")).strip(), boite=b))
        for g in groupes:
            b = g["boite"]; g["pos"] = [round((b[0] + b[2]) / 2, 2), round((b[1] + b[3]) / 2, 2)]
        out += groupes
    return out


class Bande(tuple):
    """(haut, bas) d'une bande de sous-titres ; `x` = (gauche, droite) des sous-titres qui la forment."""
    def __new__(cls, y0, y1, x=None):
        b = super().__new__(cls, (y0, y1)); b.x = x
        return b


COTE = 0.05     # 12/12 : débord toléré (part de la largeur) à gauche et à droite des sous-titres d'une bande


def bandes_recurrentes(lus, mini=3):
    """12/12 : les sous-titres d'un clip reviennent toujours à la même hauteur. → [Bande(haut, bas)] des bandes où au
    moins `mini` sous-titres ont été lus à des instants différents. Dans une telle bande, toute lecture centrée est un
    sous-titre, même un mot seul ou un mot mal lu (« LUEGOE », « ESPOLVOREELOS »), si elle est SOUS les sous-titres et
    non à côté (`Bande.x`, leçon blocs-de-legende-effaces)."""
    bandes = []
    for x in sorted(lus, key=lambda x: float(x.get("t", 0))):
        b = x.get("boite")
        if not b: continue
        for g in bandes:
            if min(g[1], float(b[3])) - max(g[0], float(b[1])) > 0.5 * min(g[1] - g[0], float(b[3]) - float(b[1])):
                g[0], g[1] = min(g[0], float(b[1])), max(g[1], float(b[3])); g[2].add(round(float(x.get("t", 0)), 2))
                g[3], g[4] = min(g[3], float(b[0])), max(g[4], float(b[2])); break
        else:
            bandes.append([float(b[1]), float(b[3]), {round(float(x.get("t", 0)), 2)}, float(b[0]), float(b[2])])
    return [Bande(g[0], g[1], (g[3], g[4])) for g in bandes if len(g[2]) >= mini]


def dans_bande(x, bandes):
    """12/12 (créateur, viande à la bière : l'écriture de la plaque de cuisson, À CÔTÉ de la légende et à la même
    hauteur, était floutée, puis prise pour un sous-titre resté lisible par la relecture) : une lecture est dans la bande
    si elle en partage la hauteur ET si elle tombe sous les sous-titres lus (à `COTE` près), pas à côté."""
    b = x.get("boite")
    if not b or not 0.12 <= (float(b[0]) + float(b[2])) / 2 <= 0.88: return False
    h, w = float(b[3]) - float(b[1]), float(b[2]) - float(b[0])
    for bd in bandes:
        y0, y1 = bd
        if min(y1, float(b[3])) - max(y0, float(b[1])) <= 0.5 * h: continue
        e = getattr(bd, "x", None)
        if e is None or min(float(b[2]), e[1] + COTE) - max(float(b[0]), e[0] - COTE) >= 0.5 * w: return True
    return False


def blocs_empiles(candidats, effaces):
    """12/12 (créateur, Frigo Drama viande à la bière : « COOK » resté lisible au-dessus de « FOR 1 HOUR », effacé) :
    une étiquette tient souvent sur deux lignes, un mot seul en gros au-dessus d'une phrase. La ligne collée au-dessus
    ou au-dessous d'une ligne effacée, lue au même instant, alignée avec elle (recouvrement, même centre ou même bord
    gauche) et de taille voisine, fait partie du même bloc : elle est effacée avec elle, de proche en proche (bloc de
    trois lignes). Jamais un texte qui touche le bord de l'image (écriture du décor). → lectures à effacer en plus"""
    par_t = {}
    for e in effaces:
        if e.get("boite"): par_t.setdefault(round(float(e.get("t", 0)), 2), []).append([float(v) for v in e["boite"]])
    out, reste = [], [c for c in candidats if c.get("boite")]
    for _ in range(3):
        neufs = []
        for c in reste:
            b = [float(v) for v in c["boite"]]; t = round(float(c.get("t", 0)), 2)
            if b[0] <= 0.01 or b[2] >= 0.99: continue
            hc, wc = b[3] - b[1], b[2] - b[0]
            for e in par_t.get(t, ()):
                he, we = e[3] - e[1], e[2] - e[0]
                if not 0.4 <= hc / max(he, 1e-6) <= 3.0: continue
                if not -0.3 * min(hc, he) <= max(b[1] - e[3], e[1] - b[3]) <= 0.8 * max(hc, he): continue
                if min(b[2], e[2]) - max(b[0], e[0]) >= 0.5 * min(wc, we) or abs(b[0] + b[2] - e[0] - e[2]) / 2 <= 0.08 \
                        or abs(b[0] - e[0]) <= ANCRE:
                    neufs.append(c); break
        if not neufs: break
        for c in neufs: par_t.setdefault(round(float(c.get("t", 0)), 2), []).append([float(v) for v in c["boite"]])
        out += neufs; ids = {id(c) for c in neufs}; reste = [c for c in reste if id(c) not in ids]
    return out


DECOR = 15.0     # s : un texte présent sans interruption aussi longtemps est un décor, un score ou un filigrane
ANCRE = 0.035    # écart toléré (part de la largeur) entre les bords gauches, les centres ou les bords droits d'une légende
NETTE = 0.9      # confiance minimale de l'OCR : une légende incrustée est nette, un texte du décor est mal lu
HAUTE = 0.02     # hauteur minimale d'une légende (part de la hauteur de l'image) : les écritures du décor sont petites


def _tri(s):
    import unicodedata
    c = re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower())
    return {c[i:i + 3] for i in range(len(c) - 2)}


def _proches(a, b, seuil=0.5):
    return bool(a and b) and len(a & b) / min(len(a), len(b)) >= seuil


def _decor(ts, trou=6.0):
    """Le texte reste-t-il au moins DECOR secondes sans interruption (trous de plus de `trou` s exceptés) ?"""
    ts = sorted(set(ts))
    if not ts: return False
    debut = ts[0]
    for a, b in zip(ts, ts[1:]):
        if b - a > trou: debut = b
        if b - debut >= DECOR: return True
    return False


def legendes_changeantes(textes):
    """12/12 (Frigo Drama, viande à la bière : « MEAT 1kg / 35oz », « GARLIC 7 cloves », « TOMATO » restés lisibles en
    bas à gauche) : les étiquettes et légendes du créateur d'origine ne sont pas toujours centrées comme des sous-titres.
    Leur signe : au MÊME endroit (même bord gauche, même centre ou même bord droit, même hauteur), au moins 3 textes
    DIFFÉRENTS se succèdent, lus nettement (confiance ≥ 0,9), assez grands, sans toucher les bords de l'image. Un décor,
    un tableau de score ou un filigrane reste au moins 15 s sans changer : il est gardé (les filigranes des clips 𝕏
    restent visibles), comme l'écriture d'une plaque de cuisson, petite, mal lue et coupée par le bord. → lectures à effacer."""
    cands = []
    for x in textes or ():
        b = x.get("boite"); txt = str(x.get("texte", ""))
        if not b or "conf" not in x or float(x["conf"]) < NETTE: continue
        b = [float(v) for v in b]
        if b[3] - b[1] < HAUTE or b[0] <= 0.01 or b[2] >= 0.99: continue
        lettres = sum(ch.isalpha() for ch in txt)
        if lettres < 2 or sum(ch.isdigit() for ch in txt) > lettres: continue      # un score, une horloge : jamais
        cands.append(x)
    groupes = []
    for x in sorted(cands, key=lambda x: float(x.get("t", 0))):
        b = [float(v) for v in x["boite"]]; h = b[3] - b[1]; cy = (b[1] + b[3]) / 2; cx = (b[0] + b[2]) / 2
        for g in groupes:
            a = g["ancre"]
            if abs(cy - a[3]) <= 1.5 * max(h, a[4]) and (abs(b[0] - a[0]) <= ANCRE or abs(cx - a[1]) <= ANCRE
                                                          or abs(b[2] - a[2]) <= ANCRE):
                g["l"].append(x); break
        else:
            groupes.append({"ancre": (b[0], cx, b[2], cy, h), "l": [x]})
    out = []
    for g in groupes:
        familles = []
        for x in g["l"]:
            tg = _tri(x.get("texte", ""))
            for f in familles:
                if _proches(tg, f["tri"]): f["l"].append(x); break
            else:
                familles.append({"tri": tg, "l": [x]})
        decors = [f for f in familles if _decor([float(x.get("t", 0)) for x in f["l"]])]
        vraies = [f for f in familles if f not in decors and f["tri"] and not any(_proches(f["tri"], d["tri"], 0.3) for d in decors)]
        if len(vraies) >= 3 and len({round(float(x.get("t", 0)), 2) for f in vraies for x in f["l"]}) >= 3:
            out += [x for f in vraies for x in f["l"]]
    return out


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


HAUT_BAS = 0.4      # 12/12 : la relecture commence à 40 % de la hauteur (avant 55 % : les sous-titres centrés des
                    # vidéos TikTok, vers 45-55 %, n'étaient vus que par la veille, toutes les 2 s)
VERSION_BAS = 3     # 12/12 : lectures rangées par instant, avec la confiance de l'OCR
LONG = 150.0        # s : au-delà, le clip est survolé (≤ 60 lectures), puis relu chaque seconde là où on le montre
_LUS = {}           # clip → {instant: [lectures du bas]}
_VEILLE = {}        # clip → textes lus par la veille, gardés pour refaire le repérage après une relecture fine
_DUREES = {}
_OCR = []


def _ocr():
    if not _OCR:
        try:
            from rapidocr import RapidOCR
            _OCR.append(RapidOCR())
        except Exception:
            _OCR.append(None)
    return _OCR[0]


def _duree(mp4):
    k = str(mp4)
    if k not in _DUREES:
        try:
            cap = cv2.VideoCapture(k); n, fps = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS); cap.release()
            _DUREES[k] = float(n) / float(fps) if n > 0 and fps > 0 else 0.0
        except Exception:
            _DUREES[k] = 0.0
    return _DUREES[k]


def _lire(mp4, total, instants):
    """Lit (OCR du bas de l'image) les instants pas encore lus et garde tout à côté du clip : une vidéo remontée ou
    corrigée ne relit rien. → {instant: [lectures]}, ou None sans OCR."""
    k = str(mp4); garde = Path(k + ".textes_bas.json")
    if k not in _LUS:
        _LUS[k] = {}
        try:
            g = json.loads(garde.read_text())
            if g.get("taille") == Path(k).stat().st_size and g.get("total") == round(total, 1) and g.get("version") == VERSION_BAS:
                _LUS[k] = {float(t): l for t, l in g["lus"].items()}
        except Exception:
            pass
    d = _LUS[k]
    neufs = sorted({round(float(t), 2) for t in instants if 0 <= float(t) < total} - set(d))
    if not neufs: return d
    ocr = _ocr()
    if ocr is None: return d or None
    for t, fr in images_aux_instants(k, neufs):
        d[round(t, 2)] = _lire_bas(ocr, fr, t)[0]
    for t in neufs: d.setdefault(t, [])         # instant au-delà de la dernière image : noté lu, vide
    try: garde.write_text(json.dumps({"taille": Path(k).stat().st_size, "total": round(total, 1), "version": VERSION_BAS,
                                      "lus": {str(t): l for t, l in d.items()}}, ensure_ascii=False, default=float))
    except Exception: pass
    return d


def _tout(mp4):
    d = _LUS.get(str(mp4)) or {}
    return [x for t in sorted(d) for x in d[t]]


def _lire_bas(ocr, fr, t):
    hh, ww = fr.shape[:2]; y0 = int(hh * HAUT_BAS)
    try: res = ocr(fr[y0:int(hh * 0.98)])
    except Exception: res = None
    out = []
    boites = list(res.boxes) if res is not None and getattr(res, "boxes", None) is not None else []
    for txt, conf, b in zip((res.txts or []) if res is not None else [], (res.scores or []) if res is not None else [], boites):
        if conf > 0.6 and len(txt.strip()) > 1:
            out.append({"t": round(t, 2), "texte": txt.strip(), "conf": round(float(conf), 3),
                        "pos": [round(float(sum(p[0] for p in b)) / 4 / ww, 2), round((y0 + float(sum(p[1] for p in b)) / 4) / hh, 2)],
                        # 07/12 (créateur : « le flou couvre juste les pixels du sous-titre, pas plus, pas moins ») : cadre exact
                        "boite": [round(float(min(p[0] for p in b)) / ww, 3), round((y0 + float(min(p[1] for p in b))) / hh, 3),
                                  round(float(max(p[0] for p in b)) / ww, 3), round((y0 + float(max(p[1] for p in b))) / hh, 3)]})
    return out, ww / max(1, hh)


def bords_des_passages(lus, bandes, pas=1.0):
    """12/12 : instants à relire en plus (à mi-chemin) au début et à la fin de chaque suite de sous-titres d'une bande,
    et dans ses trous : un sous-titre qui commence 0,9 s avant la 1re lecture restait lisible 0,3 s. → [t]"""
    extra = set()
    for y0, y1 in bandes:
        ts = sorted({round(float(x["t"]), 2) for x in lus if dans_bande(x, [(y0, y1)])})
        if not ts: continue
        suites = [[ts[0]]]
        for t in ts[1:]:
            if t - suites[-1][-1] <= pas + 0.05: suites[-1].append(t)
            elif t - suites[-1][-1] <= 2 * pas + 0.05:            # une seule lecture ratée au milieu : même suite, on la relit
                extra.add(round(suites[-1][-1] + pas, 2)); suites[-1].append(t)
            else: suites.append([t])
        for su in suites:
            extra.add(round(su[0] - pas / 2, 2)); extra.add(round(su[-1] + pas / 2, 2))
    return sorted(t for t in extra if t >= 0)


def textes_bas(mp4, total):
    """07/12 (leçon sous-titres-cjk) : la fabrique relit elle-même la bande où vont les sous-titres, chaque seconde.
    L'OCR de la veille ne passait que toutes les 2 s et ratait les sous-titres courts. → [{"t", "texte", "pos", "boite", "conf"}]
    12/12 (leçon sous-titres-source-effaces) : relue dès 40 % de la hauteur, puis une 2e passe à mi-chemin au début, à
    la fin et dans les trous de chaque suite de sous-titres, pour connaître leurs bords à 0,5 s près.
    12/12 (leçon textes-source-partout-effaces, recette de 180 s) : un clip de plus de 150 s n'était PAS relu du tout,
    ses étiquettes restaient lisibles. Il est survolé (au plus 60 lectures) ; l'extrait montré est relu chaque seconde
    juste avant d'être effacé (`_assurer`)."""
    pas = 1.0 if total <= LONG else total / 60
    if _lire(mp4, total, [0.5 + i * pas for i in range(int(max(0.0, total - 0.5) / pas) + 1)]) is None: return []
    if total <= LONG:
        ws, hs = _taille(mp4); li = lignes(_tout(mp4), ws / hs)
        st = [x for x in li if sous_titre(x)]
        _lire(mp4, total, bords_des_passages(li, bandes_recurrentes(st, mini=2)))
    return _tout(mp4)


PAS = 0.5
_PROFILS = {}
BANDES = {}     # clip → (haut, bas) en fraction de hauteur : bande des sous-titres de la source, à flouter
TEXTES_EFFACES = {}   # 12/12 : clip → textes des sous-titres effacés (le contrôle vérifie qu'aucun ne reste lisible)
LEGENDES = {}         # 12/12 : clip → [(t, cadre)] des étiquettes du clip d'origine, effacées comme ses sous-titres
RENFORT = [False]     # 12/12 : 2e montage d'une vidéo où un sous-titre restait lisible → bande effacée pendant tout l'extrait


MAX_FLOUS = 12
EFFACE = 0.3    # rayon de la médiane qui efface le texte, en part de la hauteur de la ligne
FONDU = 0.45    # débord du flou autour du texte, en part de sa hauteur : c'est là que le flou s'efface


_TAILLES = {}


def _taille(mp4):
    """(largeur, hauteur) en pixels ; (405, 720) si le fichier ne s'ouvre pas."""
    k = str(mp4)
    if k not in _TAILLES:
        try:
            cap = cv2.VideoCapture(k); w, h = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT); cap.release()
            # OpenCV rend -1 pour un fichier absent : jamais de taille négative
            _TAILLES[k] = (float(w), float(h)) if w > 0 and h > 0 else (405.0, 720.0)
        except Exception:
            _TAILLES[k] = (405.0, 720.0)
    return _TAILLES[k]


def _hauteur(mp4):
    return _taille(mp4)[1]


TROU = 1.2      # 12/12 : deux lectures de la même ligne séparées par une lecture ratée restent UN flou continu


def regrouper_flous(morceaux, maxi=MAX_FLOUS, trou=0.3):
    """10/12 (leçon flous-regroupes) : un sous-titre lu chaque seconde donnait un flou PAR lecture (71 flous enchaînés
    pour 5 s d'extrait : ffmpeg dépassait 10 min et toute la fabrication tombait). Les lectures du même sous-titre
    (même endroit, moments qui se suivent) deviennent UN flou tenu ; au-delà de `maxi`, on fusionne par ligne."""
    def fusion(tol_x):
        groupes = []
        for a, b, x0, y0, w, h in sorted(morceaux):
            for g in groupes:
                rec_y = min(g[3] + g[5], y0 + h) - max(g[3], y0)
                rec_x = min(g[2] + g[4], x0 + w) - max(g[2], x0)
                if a <= g[1] + trou and rec_y > 0.5 * min(g[5], h) and (tol_x or rec_x > 0.3 * min(g[4], w)):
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
    _assurer(mp4, debut, duree)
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


def zones_effacees(mp4, debut=0.0, marge=0.008, fenetre=120.0, maxi=MAX_FLOUS):
    """[(de, à, x0, y0, l, h)] : ce qui est effacé dans l'extrait qui commence à `debut` (secondes de l'extrait,
    fractions de l'image source). Sert au filtre ET à la vérification (leçon sous-titres-source-effaces)."""
    _assurer(mp4, debut, fenetre)
    bt = list(BANDES.get(str(mp4)) or []) + list(LEGENDES.get(str(mp4)) or [])
    if not bt: return []
    morceaux, n = [], 0
    ws, hs = _taille(mp4)
    for t, (x0, y0, x1, y1) in sorted(bt):
        a, b = t - 0.6 - debut, t + 0.6 - debut
        # 08/12 (leçon ffmpeg-fige, cause trouvée) : seulement les sous-titres DANS l'extrait — avant, un extrait de 3 s
        # d'un clip de 48 s empilait ~96 flous (tout le clip) et ffmpeg dépassait 10 min
        if b < 0 or a > fenetre: continue
        # 12/12 (ballon en chocolat : surlignage bleu derrière le mot, plus large que les lettres) : la marge suit la
        # hauteur du texte — un quart de ligne en haut et en bas, près d'une demi-ligne sur les côtés
        th = float(y1) - float(y0)
        my, mx = max(marge, 0.25 * th), max(marge, 0.45 * th * hs / ws)
        x0, y0 = max(0.0, float(x0) - mx), max(0.0, float(y0) - my)
        w, h = min(1.0, float(x1) + mx) - x0, min(1.0, float(y1) + my) - y0
        if w <= 0.01 or h <= 0.005: continue
        morceaux.append((max(0.0, a), b, x0, y0, w, h)); n += 1
    if RENFORT[0]:
        # 12/12 (leçon sous-titres-source-effaces) : remontage après un sous-titre resté lisible — chaque bande où les
        # sous-titres reviennent est effacée pendant TOUT l'extrait, sur toute la largeur où ils ont été lus
        lus = [{"t": t, "boite": bb} for t, bb in bt]
        for y0b, y1b in bandes_recurrentes(lus, mini=2):
            dedans = [(t, bb) for t, bb in bt if min(y1b, float(bb[3])) - max(y0b, float(bb[1])) > 0.5 * (float(bb[3]) - float(bb[1]))]
            # 12/12 (leçon blocs-de-legende-effaces) : seulement une bande lue pendant CET extrait, ou avant ET après lui (elle
            # continue entre les deux). Avant : toutes les bandes du clip, floutées tout l'extrait même vides — l'étiquette du
            # milieu de l'image (« COOK ») floutait le milieu de plans où elle n'était pas.
            ici = [(t, bb) for t, bb in dedans if debut - 1.5 <= t <= debut + fenetre + 1.5]
            avant, apres = any(t < debut for t, _ in dedans), any(t > debut + fenetre for t, _ in dedans)
            if not ici and not (avant and apres): continue
            # une bande lue seulement dans l'extrait est effacée de 1 s avant sa 1re lecture à 1 s après sa dernière
            de = 0.0 if avant or not ici else max(0.0, min(t for t, _ in ici) - debut - 1.0)
            a_ = fenetre if apres or not ici else min(fenetre, max(t for t, _ in ici) - debut + 1.0)
            dedans = [bb for _, bb in ici] or [bb for _, bb in dedans]
            th = y1b - y0b; my, mx = max(marge, 0.25 * th), max(marge, 0.45 * th * hs / ws)
            x0 = max(0.0, min(float(bb[0]) for bb in dedans) - mx); x1 = min(1.0, max(float(bb[2]) for bb in dedans) + mx)
            y0 = max(0.0, y0b - my); y1 = min(1.0, y1b + my)
            morceaux.append((de, a_, x0, y0, x1 - x0, y1 - y0))
    if not morceaux: return []
    return regrouper_flous(morceaux, maxi, trou=TROU)


def flou_bande(mp4, debut=0.0, marge=0.008, fenetre=120.0, maxi=MAX_FLOUS):
    """Début de chaîne ffmpeg qui floute UNIQUEMENT le cadre de chaque sous-titre de la source, pendant qu'il est à
    l'écran (OCR chaque seconde : ±0,6 s autour de la lecture). Vide s'il n'y en a pas. `debut` = seconde de source où
    commence l'extrait (l'horloge du filtre repart de 0)."""
    morceaux = zones_effacees(mp4, debut, marge, fenetre, maxi)
    if not morceaux: return ""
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
    ratio = (cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 9) / (cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 16)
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
    _VEILLE[mp4] = list(textes or ())
    ang, sous = _reperer(mp4, list(textes or ()) + textes_bas(mp4, total), ratio)
    def marque(t):
        if mp4 in BANDES: return None
        if any(a - SOUS_AVANT <= t <= a + SOUS_APRES for a in ang): return "sous-titres anglais"
        if any(a - SOUS_AVANT <= t <= a + SOUS_APRES for a in sous): return "sous-titres incrustés"
    if sous or ang: out = [(t, d or marque(t)) for t, d in out]
    _PROFILS[mp4] = out
    return out


def _reperer(mp4, textes, ratio):
    """Ce qu'il faut effacer dans le clip : sous-titres, tout texte de la bande où ils reviennent, légendes qui changent
    au même endroit → BANDES, LEGENDES, TEXTES_EFFACES. Rend (instants de phrases anglaises, instants de sous-titres)."""
    textes = lignes(textes, ratio)      # 12/12 : une ligne coupée en mots = une ligne
    ang = [x["t"] for x in textes if len(str(x.get("texte", "")).split()) >= 4
           and len(ANGLAIS.findall(str(x.get("texte", "")))) >= 2]
    fixes = textes_fixes(textes); tous = textes; textes = [x for x in textes if not _fixe(x, fixes)]
    sous = [x["t"] for x in textes if sous_titre(x)]
    # 07/12 (créateur : « un flou par-dessus les sous-titres, et nos sous-titres par-dessus ») : les sous-titres de la
    # source ne font plus jeter le passage ; la fabrique floute leur bande (leçon flou-sous-titres-source).
    # 07/12 (créateur : « pas plus, pas moins ») : seulement le cadre exact de chaque sous-titre, au moment où il est à l'écran
    st = [x for x in textes if x.get("boite") and (sous_titre(x) or len(ANGLAIS.findall(str(x.get("texte", "")))) >= 2)]
    # 12/12 (leçon sous-titres-source-effaces) : dans la bande où les sous-titres du clip reviennent, TOUT texte centré
    # est effacé, même un mot seul ou mal lu (avant : « AVELLANAS » + « HOSTADAS », deux mots seuls, restaient lisibles)
    bandes = bandes_recurrentes(st); pris = {id(x) for x in st}
    st += [x for x in textes if x.get("boite") and id(x) not in pris and dans_bande(x, bandes)]
    # 12/12 (leçon textes-source-partout-effaces) : les étiquettes du créateur d'origine, même à gauche et tenues
    # plusieurs secondes (« MEAT 1kg / 35oz »), sont effacées ; elles ne servent pas à placer nos sous-titres
    pris = {id(x) for x in st}; leg = [x for x in legendes_changeantes(tous) if id(x) not in pris]
    # 12/12 (leçon blocs-de-legende-effaces) : la ligne empilée sur une ligne effacée (« COOK » sur « FOR 1 HOUR ») part avec
    pris |= {id(x) for x in leg}
    leg += blocs_empiles([x for x in textes if id(x) not in pris], st + leg)
    bt = [(x["t"], x["boite"]) for x in st]
    if bt: BANDES[mp4] = bt
    else: BANDES.pop(mp4, None)
    if leg: LEGENDES[mp4] = [(x["t"], x["boite"]) for x in leg]
    else: LEGENDES.pop(mp4, None)
    eff = sorted({str(x.get("texte", "")) for x in st + leg if len(str(x.get("texte", ""))) >= 4})
    if eff: TEXTES_EFFACES[mp4] = eff
    _SOUS[str(mp4)] = sorted(set(ang) | set(sous) | {float(x["t"]) for x in st})   # 12/12 : pour glisser hors des sous-titres
    return ang, sous


def _assurer(mp4, debut, duree):
    """12/12 (leçon textes-source-partout-effaces) : un clip long n'est que survolé ; avant d'en effacer un extrait,
    celui-ci est relu chaque seconde (et à mi-chemin aux bords de chaque suite de lectures), puis le repérage est refait."""
    k = str(mp4); total = _duree(k)
    if total <= LONG or k not in _VEILLE: return
    a, b = max(0.0, float(debut) - 1.0), min(total, float(debut) + min(float(duree), 12.0) + 1.0)
    if _lire(k, total, [a + i for i in range(int(b - a) + 1)]) is None: return
    ws, hs = _taille(k); li = lignes(_tout(k), ws / hs)
    st = [x for x in li if sous_titre(x)] + legendes_changeantes(li)
    _lire(k, total, [t for t in bords_des_passages(li, bandes_recurrentes(st, mini=2)) if a - 1.0 <= t <= b + 1.0])
    _reperer(k, _VEILLE[k] + _tout(k), ws / hs)


def valide(prof, debut, duree, fin=None):
    # 07/12 (leçon fenetre-dans-le-clip : 37 passages noirs en 3 jours, ex. pick-up GTA, clip de 12,8 s lu de 7 à 15 s) :
    # une fenêtre qui DÉBORDE après la fin du clip n'est pas valide — avant, seules les images existantes étaient
    # vérifiées, et tout ce qui dépassait sortait en noir.
    # 13/12 (réponse 29 de Chat) : `fin` = fin réelle du flux (PTS) ; sans elle, la dernière lecture + 0,65 s était tolérée.
    limite = fin + 0.05 if fin else (prof[-1][0] + PAS + 0.15 if prof else 0)
    if not prof or debut < -1e-6 or debut + duree > limite: return False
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
        return debut, "inconnu"         # 13/12 (réponse 29 de Chat) : inconnu ≠ valide ; la fabrique vérifie image par image
    if explicite: prof = [(t, None if d == "flou" else d) for t, d in prof]
    if not prof: return debut, "inconnu"
    fr = fin_reelle(mp4)
    fin_clip = fr or prof[-1][0] + PAS
    valide_ = lambda p, a, b: valide(p, a, b, fin=fr or None)
    deja_vu = lambda d: any(d < b and d + duree > a for a, b in deja)
    if valide_(prof, debut, duree):
        # 12/12 (leçon sous-titres-plage-par-plage) : un passage propre mais sous-titré glisse vers le passage SANS texte le
        # plus proche (≤ 3 s : c'est toujours le même moment) ; sinon il reste où il est et ses sous-titres sont effacés.
        if sur_sous_titres(mp4, debut, duree):
            lim = GLISSE_SOUS if explicite else 2 * GLISSE_SOUS          # début choisi par le rédacteur : on bouge moins
            for _, t in sorted((abs(t - debut), t) for t, _ in prof if 0 < abs(t - debut) <= lim
                               and t + duree <= fin_clip + 0.3 and not deja_vu(t)):
                if valide_(prof, t, duree) and not sur_sous_titres(mp4, t, duree): return t, "sous-titres de la source"
        return debut, None
    candidats = sorted((abs(t - debut), t) for t, _ in prof if t + duree <= fin_clip + 0.3 and not deja_vu(t)
                       and (not explicite or abs(t - debut) <= 3.0))
    for _, t in candidats:
        if valide_(prof, t, duree):
            evites = sorted({d for x, d in prof if debut <= x < debut + duree and d})
            return t, ", ".join(evites)
    if explicite and debut + duree <= fin_clip + 0.05 and not any(d for x, d in prof if debut <= x < debut + 1.0) \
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
    fr = fin_reelle(mp4)
    fin_clip = fr or prof[-1][0] + PAS
    for lent in (1.0, 1.25, 1.6):
        d = duree / lent
        neufs = [t for t, _ in prof if t + d <= fin_clip + 0.3 and not any(t < b and t + d > a for a, b in deja)]
        tous = [t for t, _ in prof if t + d <= fin_clip + 0.3]
        for liste, mode in ((neufs, "ralenti"), (tous, "replay")):
            for t in sorted(liste, key=lambda x: abs(x - debut)):
                if valide(prof, t, d, fin=fr or None): return t, lent, (mode if lent > 1 or mode == "replay" else "ralenti")
    return None



# 13/12 (réponse 29 de Chat, leçon fenetre-verifiee-image-par-image) : le profil ne lit qu'une image toutes les 0,5 s, avec
# l'horloge des numéros d'image ; un fondu au noir de 0,3 s, ou la dernière image noire d'un clip tenue par tpad, passaient
# entre deux lectures (27 écrans noirs dans les 68 vidéos jetées du 10 au 13/12, tous À L'INTÉRIEUR d'un plan de clip).
# Avant de monter un plan, sa fenêtre EXACTE est décodée image par image avec ses vrais temps (PTS) : couverture complète,
# aucun noir / blanc / uni qui tient, pas d'image noire tenue après la fin du clip. Une lecture impossible est « inconnu »,
# jamais « valide ».
_FINS = {}
TENU = 0.25      # s : un noir, un blanc ou un uni qui dure au moins ça casse l'écran (le contrôle final juge à ±0,4 s)
TROU_PTS = 0.5   # s : plus de temps que ça entre deux images décodées = trou dans la source


def fin_reelle(mp4):
    """Fin réelle du flux vidéo depuis son début (dernier paquet : PTS + durée), en cache ; 0.0 si illisible."""
    k = str(mp4)
    if k in _FINS: return _FINS[k]
    fin, debut = 0.0, None
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time,duration_time",
                            "-of", "csv=p=0", k], capture_output=True, text=True, timeout=60)
        for ligne in r.stdout.split():
            p = ligne.split(",")
            try: t = float(p[0])
            except ValueError: continue
            try: dur = float(p[1]) if len(p) > 1 else 0.0
            except ValueError: dur = 0.0
            fin = max(fin, t + dur); debut = t if debut is None else min(debut, t)
    except Exception: fin = 0.0
    _FINS[k] = round(max(0.0, fin - (debut or 0.0)), 3)
    return _FINS[k]


def classe_image(g):
    """« noir », « blanc », « uni » ou None pour une image en gris (cadre sans les bords). Noir : la règle du contrôle
    final (95 % des points sous 22, avec ou sans texte) ; une scène sombre où l'on voit le sujet n'est pas noire."""
    if float((g < 22).mean()) > 0.95: return "noir"
    m, e = float(g.mean()), float(g.std())
    if m > 225 and e < 40: return "blanc"
    if e < 8: return "uni"
    return None


def fenetre_saine(mp4, debut, duree):
    """La fenêtre [debut, debut + duree] de la source, décodée image par image.
    → {"statut": "valide" | "a_reparer" | "inconnu", "raison", "fin", "defauts": [(t0, t1, sorte)]}"""
    k = str(mp4); fin = fin_reelle(k)
    if fin <= 0: return {"statut": "inconnu", "raison": "durée du clip illisible", "fin": 0.0, "defauts": []}
    debut, duree = max(0.0, float(debut)), max(0.1, float(duree))
    if debut >= fin - 0.2: return {"statut": "a_reparer", "raison": "départ après la fin du clip", "fin": fin, "defauts": []}
    b = min(debut + duree, fin)
    try:
        r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info", "-ss", f"{debut:.3f}", "-i", k,
                            "-t", f"{b - debut:.3f}", "-map", "0:v:0", "-vf", "crop=iw*0.8:ih*0.8,scale=160:-2,format=gray,showinfo",
                            "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True, timeout=180)
        pts = [float(x) for x in re.findall(rb"pts_time:\s*(-?[\d.]+)", r.stderr)]
        taille = re.search(rb"\bs:(\d+)x(\d+)", r.stderr)
        if r.returncode != 0 or not pts or not taille: raise ValueError("rien décodé")
        w, h = int(taille.group(1)), int(taille.group(2))
        n = min(len(pts), len(r.stdout) // (w * h))
        if n < 1: raise ValueError("images manquantes")
        ims = np.frombuffer(r.stdout[:n * w * h], np.uint8).reshape(n, h, w)
    except Exception as e:
        return {"statut": "inconnu", "raison": f"lecture impossible ({str(e)[:60]})", "fin": fin, "defauts": []}
    pts = [p - pts[0] for p in pts[:n]]
    pas = float(np.median(np.diff(pts))) if n > 1 else 1 / 30
    pas = pas if 0 < pas < 0.5 else 1 / 30
    defauts, run = [], None                      # run = [début, sorte] d'une suite d'images noires, blanches ou unies
    for t, g in zip(pts, ims):
        c = classe_image(g)
        if run is not None and c != run[1]:
            if t - run[0] >= TENU: defauts.append((round(debut + run[0], 2), round(debut + t, 2), run[1]))
            run = None
        if c and run is None: run = [t, c]
    if run is not None and pts[-1] + pas - run[0] >= TENU:
        defauts.append((round(debut + run[0], 2), round(debut + pts[-1] + pas, 2), run[1]))
    trous = [(pts[i], pts[i + 1]) for i in range(n - 1) if pts[i + 1] - pts[i] > TROU_PTS]
    couvert = pts[-1] + pas >= (b - debut) - 0.15
    # au-delà de la fin du clip, tpad tient la DERNIÈRE image : si elle est noire, blanche ou unie, l'écran l'est aussi
    if debut + duree > fin + 0.05 and classe_image(ims[-1]):
        defauts.append((round(fin, 2), round(debut + duree, 2), f"dernière image {classe_image(ims[-1])} tenue"))
    if defauts:
        return {"statut": "a_reparer", "raison": ", ".join(f"{x[2]} {x[0]:g}-{x[1]:g} s" for x in defauts[:3]),
                "fin": fin, "defauts": defauts}
    if trous or not couvert:
        return {"statut": "inconnu", "raison": "trou dans la source" if trous else "fenêtre lue en partie", "fin": fin,
                "defauts": [(round(debut + a, 2), round(debut + b2, 2), "trou") for a, b2 in trous]}
    return {"statut": "valide", "raison": "", "fin": fin, "defauts": []}


def passage_sain(mp4, debut, duree, deja=(), textes=(), rayon=6.0, essais=8, ralentis=(1.0, 1.25, 1.6)):
    """Le début le plus proche de `debut` (± rayon : le même moment du récit) dont la fenêtre est saine image par image,
    hors passages déjà montrés ; au besoin un peu ralenti. → (début, ralenti) ou None (jamais un plan noir)."""
    fin = fin_reelle(mp4)
    if fin <= 0: return None
    try: prof = profil(mp4, textes)
    except Exception: prof = []
    cands = sorted({round(t, 2) for t, _ in prof} | {round(debut + x, 2) for x in (-1.5, -1.0, -0.5, 0.5, 1.0, 1.5)},
                   key=lambda t: abs(t - debut))
    for lent in ralentis:            # un plan accéléré (vitesse > 1) ne se ralentit pas : seulement ×1
        d = duree / lent; vus = 0
        for t in cands:
            if abs(t - debut) > rayon or t < 0 or t + d > fin - 0.05: continue
            if any(t < b2 and t + d > a for a, b2 in deja): continue
            if prof and not valide(prof, t, d, fin=fin): continue
            vus += 1
            if vus > essais: break
            if fenetre_saine(mp4, t, d)["statut"] == "valide": return t, lent
    return None

