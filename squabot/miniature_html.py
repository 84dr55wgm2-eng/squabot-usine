"""Miniature d'un Short composée comme une affiche (11/12, créateur : « les polices sont nulles, on est en 2027 »).

L'ancienne miniature : trois mots jaunes à gros contour noir posés sur une image prise au hasard du milieu d'un plan.
Ici : 1. on resserre l'image sur le sujet (visage, sinon personne ou animal) ; 2. le texte est rendu par un navigateur,
avec de vraies polices modernes (variables, libres), une par chaîne ; 3. une hiérarchie : une petite ligne d'amorce, puis
un ou deux mots énormes dont UN sur une plaque de couleur ; 4. une ombre portée douce au lieu du contour ; 5. le texte se
place du côté où le sujet n'est pas ; 6. la miniature est relue réduite à 168 px (taille d'un téléphone) : le mot fort
doit y rester lisible, sinon on grossit.
"""
import base64, html, json, os, re
from pathlib import Path
from PIL import Image

ICI = Path(__file__).parent
W, H = 1080, 1920
PETIT = 168                      # largeur d'une miniature dans la grille d'un téléphone
LISIBLE = 11                     # hauteur minimale (px) du mot fort une fois réduit à 168 px

# Une identité par thème. « plaque » : le mot fort. Toutes les polices sont libres (OFL), voir polices/LICENCES.md.
STYLES = {
    "foot": dict(police="BarlowCondensed-BlackItalic.ttf", css="text-transform:uppercase;letter-spacing:-.01em;line-height:.84;",
                 encre="#ffffff", plaque="#FFE500", encre_plaque="#0b0b10", penche=-7, forme="transform:skewX(-9deg);border-radius:10px;",
                 amorce="font-family:Amorce;font-weight:900;letter-spacing:.14em;text-transform:uppercase;", taille=300),
    "jeu": dict(police="Unbounded.ttf", css="font-variation-settings:'wght' 900;text-transform:uppercase;letter-spacing:-.045em;line-height:.9;",
                encre="#ffffff", plaque="linear-gradient(100deg,#39f5ff,#8a5bff 55%,#ff2e88)", encre_plaque="#07040f", penche=0,
                forme="border-radius:22px;box-shadow:0 0 70px rgba(57,245,255,.55);",
                amorce="font-family:Amorce;font-weight:900;letter-spacing:.2em;text-transform:uppercase;", taille=200),
    "wtf": dict(police="BricolageGrotesque.ttf", css="font-variation-settings:'wght' 800,'wdth' 75,'opsz' 96;letter-spacing:-.035em;line-height:.88;",
                encre="#ffffff", plaque="#bf5af2", encre_plaque="#ffffff", penche=-3, forme="transform:rotate(-2.5deg);border-radius:26px;",
                amorce="font-family:Titre;font-variation-settings:'wght' 700,'wdth' 100;letter-spacing:0;", taille=270),
    "cuisine": dict(police="Fraunces-Italic.ttf", css="font-variation-settings:'wght' 900,'SOFT' 100,'WONK' 1,'opsz' 144;letter-spacing:-.035em;line-height:.9;",
                    encre="#fff4e0", plaque="#ff5a1f", encre_plaque="#fff4e0", penche=-2, forme="transform:rotate(-2deg);border-radius:999px;",
                    amorce="font-family:Titre;font-variation-settings:'wght' 500,'SOFT' 100,'opsz' 30;", taille=250),
}
# 12/12 (leçon mise-a-jour-sans-angle-mort) : le style suit l'IDENTITÉ de la chaîne (clé marque de sa fiche), qui ne bouge
# pas quand la niche change. L'ancienne table par thème oubliait les nouveaux thèmes : Frigo Drama et Glitch2fou tombaient
# sur le style violet de WTF Club. Un thème peut encore imposer le sien (style_visuel.miniature.style).
PAR_MARQUE = {"ballon": "foot", "glitch": "jeu", "wtf": "wtf", "frigo": "cuisine"}
PETITS_MOTS = {"le", "la", "les", "un", "une", "des", "de", "du", "d", "l", "et", "à", "a", "au", "aux", "en", "il", "elle",
               "on", "ce", "se", "sa", "son", "ses", "qui", "que", "est", "sur", "par", "pour", "ne", "pas", "y", "the", "of"}


def nom_du_style(reglages=None, compte=None):
    """Nom du style : celui que le thème impose, sinon celui de l'identité de la chaîne, sinon « wtf »."""
    from . import niche
    r = dict(reglages or {})
    return r.get("style") if r.get("style") in STYLES else PAR_MARQUE.get(niche.marque(compte) if compte else None, "wtf")


def style_de(theme, reglages=None, compte=None):
    """Le style d'une chaîne (nom_du_style), puis ce que le thème précise dans `style_visuel.miniature`."""
    r = dict(reglages or {}); n = nom_du_style(r, compte); r.pop("style", None)
    s = dict(STYLES[n]); s.update(r); return s


def decouper(titre):
    """→ (amorce, lignes, mot fort). Le mot fort est le plus chargé : un nombre, un nom propre, sinon le mot le plus long.
    Les petits mots du début partent dans l'amorce (petite ligne), le reste tient en deux lignes énormes au plus."""
    mots = []
    for m in (titre or "").split():
        if mots and (not any(c.isalnum() for c in m) or (m.isdigit() and len(m) <= 2)):
            mots[-1] += " " + m                                               # « ? » et « GTA 6 » restent collés
        else: mots.append(m)
    if not mots: return "", [], ""
    def nu(m): return re.sub(r"[^\wÀ-ÿ]", "", m).lower()
    def poids(i, m):
        n = nu(m)
        if n in PETITS_MOTS or not n: return 0
        return len(n) + (6 if any(c.isdigit() for c in m) else 0) + (4 if m[:1].isupper() and i > 0 else 0)
    fort = max(range(len(mots)), key=lambda i: (poids(i, mots[i]), i))
    k = 0
    while k < len(mots) - 1 and k < fort and nu(mots[k]) in PETITS_MOTS: k += 1
    amorce, reste = (mots[:k], mots[k:]) if len(mots) - k <= 4 and k else ([], mots)
    if len(reste) > 4: amorce, reste = reste[:-3] if not amorce else amorce + reste[:-3], reste[-3:]
    if mots[fort] not in reste: fort = mots.index(max(reste, key=lambda m: poids(1, m)))
    if len(reste) <= 2: lignes = [[m] for m in reste]
    else:                                            # deux lignes de longueurs voisines
        c = min(range(1, len(reste)), key=lambda j: abs(len(" ".join(reste[:j])) - len(" ".join(reste[j:]))))
        lignes = [reste[:c], reste[c:]]
    return " ".join(amorce), lignes, mots[fort]


def cadre_sujet(image, zoom_max=1.7):
    """Resserre l'image sur son sujet : → (boîte de recadrage 9:16 en pixels, centre vertical du sujet dans le cadre 0..1).
    Visage d'abord, sinon le plus grand être vivant. Le sujet est posé un peu sous le milieu quand il est petit, pour
    laisser le haut au texte. Zoom plafonné (une image trop agrandie devient floue). Sans sujet : image entière."""
    L, Ht = image.size
    cible = W / H
    l0 = min(L, int(Ht * cible)); h0 = int(l0 / cible)
    boite, haut, visage = None, 0.0, False
    try:
        import cv2, numpy as np
        from . import suivi
        im = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
        vs = suivi.visages(im) or []
        if vs:
            cx, cy, l, h = max(vs, key=lambda v: v[2] * v[3])[:4]
            boite, haut = (cx - l * 1.6, cy - h * 1.3, cx + l * 1.6, cy + h * 2.6), h * 3.9
            visage = True
        else:
            ds = [d for d in suivi.detecter(im, 0.35) if int(d[5]) in suivi.VIVANTS]
            if ds:
                d = max(ds, key=lambda d: (d[2] - d[0]) * (d[3] - d[1])); boite, haut = (d[0], d[1], d[2], d[3]), d[3] - d[1]
    except Exception: pass
    if not boite: return ((L - l0) // 2, (Ht - h0) // 2, (L - l0) // 2 + l0, (Ht - h0) // 2 + h0), None
    # le sujet doit occuper ~55 % de la hauteur du cadre
    # 11/12 : on n'agrandit que ce qui a du détail à montrer (image molle → pas de zoom, image très nette → zoom entier)
    try:
        from . import miniature as _m
        zoom_max = min(zoom_max, max(1.0, 0.6 + 0.6 * _m.detail_fin(image)))
    except Exception: pass
    z = min(zoom_max, max(1.0, 0.55 / max(0.05, haut * Ht / h0)))
    l, h = l0 / z, h0 / z
    cx, cy = (boite[0] + boite[2]) / 2 * L, (boite[1] + boite[3]) / 2 * Ht
    x = min(max(0, cx - l / 2), L - l); y = min(max(0, cy - h * 0.56), Ht - h)
    # la bande de la TÊTE dans le cadre (0 = tout en haut) : le visage lui-même, sinon le tiers haut du sujet
    hb = boite[3] - boite[1]
    y0, y1 = (boite[1] + hb / 3.9 * 0.8, boite[1] + hb / 3.9 * 1.8) if visage else (boite[1], boite[1] + hb * 0.3)
    t0, t1 = (y0 * Ht - y) / h, (y1 * Ht - y) / h
    SOMMET[0] = (float(t0), float(t1))
    return (int(x), int(y), int(x + l), int(y + h)), float((cy - y) / h)


SOMMET = [None]
ZONE_HAUT, ZONE_BAS = (0.08, 0.52), (0.40, 0.86)      # où se pose le bloc de texte (parts de la hauteur), mesuré sur les rendus


def _b64(chemin, mime):
    return f"data:{mime};base64," + base64.b64encode(Path(chemin).read_bytes()).decode()


def page(image_b64, titre, s, texte_en_bas=False, echelle=1.0):
    amorce, lignes, fort = decouper(titre)
    e = html.escape
    def ligne(ms):
        out = []
        for m in ms:
            if m == fort: out.append(f'<span class="plaque"><span>{e(m)}</span></span>')
            else: out.append(f"<span>{e(m)}</span>")
        return '<div class="l"><div class="in">' + " ".join(out) + "</div></div>"
    place = "bottom:300px" if texte_en_bas else "top:150px"
    voile = ("linear-gradient(0deg,rgba(0,0,0,.82) 0%,rgba(0,0,0,.5) 34%,rgba(0,0,0,0) 58%)" if texte_en_bas
             else "linear-gradient(180deg,rgba(0,0,0,.8) 0%,rgba(0,0,0,.48) 32%,rgba(0,0,0,0) 56%)")
    plaque_fond = s["plaque"]
    return f"""<!doctype html><html><head><meta charset="utf8"><style>
@font-face{{font-family:Titre;src:url({_b64(ICI / 'polices' / s['police'], 'font/ttf')})}}
@font-face{{font-family:Amorce;src:url({_b64(ICI / 'polices' / 'InterDisplay-Black.otf', 'font/otf')})}}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:{W}px;height:{H}px;overflow:hidden;background:#000;position:relative}}
.img{{position:absolute;inset:0;background:url({image_b64}) center/cover;filter:contrast(1.1) saturate(1.18) brightness(1.02)}}
.voile{{position:absolute;inset:0;background:{voile}}}
.vignette{{position:absolute;inset:0;background:radial-gradient(120% 80% at 50% 50%,rgba(0,0,0,0) 55%,rgba(0,0,0,.42) 100%)}}
.bloc{{position:absolute;left:54px;right:54px;{place};display:flex;flex-direction:column;align-items:center;gap:18px;
  transform:rotate({s['penche'] / 3:.2f}deg);filter:drop-shadow(0 7px 0 rgba(0,0,0,.34)) drop-shadow(0 22px 44px rgba(0,0,0,.6))}}
.amorce{{{s['amorce']}font-size:{int(74 * echelle)}px;color:{s['encre']};opacity:.96;white-space:nowrap;margin-bottom:4px}}
.l{{font-family:Titre;{s['css']}font-size:{int(s['taille'] * echelle)}px;color:{s['encre']};white-space:nowrap;text-align:center}}
.l .in{{display:inline-block;transform-origin:50% 50%}}
.plaque{{display:inline-block;background:{plaque_fond};padding:.02em .16em .06em;margin:.05em 0;{s['forme']}}}
.plaque>span{{display:inline-block;color:{s['encre_plaque']};{'transform:skewX(9deg);' if 'skewX' in s['forme'] else ''}}}
</style></head><body><div class="img"></div><div class="vignette"></div><div class="voile"></div>
<div class="bloc">{f'<div class="amorce">{e(amorce)}</div>' if amorce else ''}{''.join(ligne(l) for l in lignes)}</div>
<script>
// chaque ligne est ramenée à la largeur utile : les lignes courtes grossissent (plafond), les longues rétrécissent
const utile={W - 120};
window.ajuster=async()=>{{await document.fonts.ready;
for(const l of document.querySelectorAll('.l')){{const i=l.querySelector('.in');const w=i.getBoundingClientRect().width;
  const k=Math.min(1.45,utile/w);l.style.fontSize=(parseFloat(getComputedStyle(l).fontSize)*k)+'px';}}
const a=document.querySelector('.amorce');if(a){{const w=a.getBoundingClientRect().width;if(w>utile)a.style.fontSize=(parseFloat(getComputedStyle(a).fontSize)*utile/w)+'px';}}
const p=document.querySelector('.plaque');const b=document.querySelector('.bloc').getBoundingClientRect();
return {{fort:p?p.getBoundingClientRect().height:0,haut:b.top,bas:b.bottom}};}};
</script></body></html>"""


def composer(sortie, image, titre, theme, reglages=None, compte=None):
    """Compose la miniature. → dict des mesures (hauteur du mot fort réduit, côté du texte, recadrage).
    Lève une exception si le navigateur manque : l'appelant retombe sur l'ancienne miniature."""
    from playwright.sync_api import sync_playwright
    sortie = Path(sortie); s = style_de(theme, reglages, compte)
    im = Image.open(image).convert("RGB")
    SOMMET[0] = None
    boite, cy = cadre_sujet(im)
    im = im.crop(boite).resize((W, H), Image.LANCZOS)
    fond = sortie.with_name(sortie.stem + "_fond.jpg"); im.save(fond, quality=93)
    # 11/12 (miniatures regardées : « DE » posé sur la tête du joueur, puis le bloc du bas posé sur les joueurs) : le texte va
    # du côté où il couvre le MOINS la tête. Bloc du haut ≈ 8-52 % de la hauteur, bloc du bas ≈ 40-86 %.
    couvert, en_bas = 0.0, cy is not None and cy < 0.42
    if SOMMET[0]:
        t0, t1 = SOMMET[0]; part = lambda a, b: max(0.0, min(t1, b) - max(t0, a)) / max(0.01, t1 - t0)
        en_bas = part(*ZONE_BAS) < part(*ZONE_HAUT) - 0.05
        couvert = part(*(ZONE_BAS if en_bas else ZONE_HAUT))
    mesure = {}
    with sync_playwright() as pw:
        b = pw.chromium.launch(**({"executable_path": os.environ["SQUABOT_CHROMIUM"]} if os.environ.get("SQUABOT_CHROMIUM") else {}))
        pg = b.new_page(viewport={"width": W, "height": H})
        echelle = 1.0
        for _ in range(3):
            pg.set_content(page(_b64(fond, "image/jpeg"), titre, s, en_bas, echelle)); mesure = pg.evaluate("window.ajuster()") or {}; pg.wait_for_timeout(120)
            petit = mesure.get("fort", 0) * PETIT / W
            if petit >= LISIBLE or not mesure.get("fort"): break
            echelle *= min(1.5, LISIBLE / max(1.0, petit))      # le mot fort illisible en petit : on grossit
        pg.screenshot(path=str(sortie), type="jpeg", quality=93); b.close()
    fond.unlink(missing_ok=True)
    return {"fort_petit": round(mesure.get("fort", 0) * PETIT / W, 1), "texte": "bas" if en_bas else "haut", "tete_couverte": round(couvert, 2),
            "recadre": list(boite), "style": nom_du_style(reglages, compte)}
