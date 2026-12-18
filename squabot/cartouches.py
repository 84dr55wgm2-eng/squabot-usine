"""18/12 (Claude Chef ; DA du 15/12 jamais branchée) : les cartouches d'habillage des maquettes Gemini (titre, score,
mercato, duel, citation, breaking), une fiche par chaîne. Les fiches (zones en px sur 1080×1920, couleurs, polices,
logos, animations) vivent dans le dépôt PRIVÉ, `recettes/cartouches.yaml` (clé = identifiant de la chaîne), jamais ici.

    spec(compte, sorte) -> fiche ou None
    html(i, sorte, fiche, plan) -> (html, css, js_entree_sortie(t, fin))
Les logos de clubs sont autorisés (Claude Chef, 18/12) : posés aux zones de la maquette quand le plan en donne l'image
(`logos` : [chemin ou adresse, …] dans l'ordre des équipes) ; sans image, rien (un rond aux initiales cachait les noms).
"""
import html as _h
import re

SORTES = ("titre", "score", "mercato", "duel", "citation", "breaking")
# polices des fiches → fichiers du catalogue (squabot/polices) ; une police absente retombe sur Barlow Condensed
POLICES = {"CaX": "BarlowCondensed-ExtraBold.ttf", "CaN": "BarlowCondensed-BlackItalic.ttf"}


def spec(compte, sorte):
    """La fiche du cartouche `sorte` pour la chaîne, ou None (chaîne sans maquette : l'habillage d'avant reste)."""
    from . import recette
    try: ch = (recette.yaml("cartouches") or {}).get(compte) or {}
    except Exception: return None
    f = (ch.get("cartouches") or {}).get(sorte)
    if not (isinstance(f, dict) and isinstance(f.get("zone_px"), dict)): return None
    pal = ch.get("palette") or {}     # palette de la chaîne (bible DA) : prime sur les couleurs des maquettes (Chef, 18/12)
    if pal:
        f = {**f, "couleurs": {**(f.get("couleurs") or {}), **(pal.get("couleurs") or {})},
             "effets": {**(f.get("effets") or {}), **{k: pal[k] for k in ("lueur", "ombre") if k in pal}}}
    return f


def _lueur(f, rayon, c):
    """Halo néon d'un texte ; « lueur: false » (style presse imprimée) = aucun halo."""
    return "none" if (f.get("effets") or {}).get("lueur") is False else f"0 0 {rayon}px {c}"


def _e(t):
    return _h.escape(str(t), quote=True)


def _c(f, *cles, defaut="#FFFFFF"):
    c = f.get("couleurs") or {}
    v = next((c[k] for k in cles if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(c.get(k, "")))), defaut)
    return v


def _police(f):
    p = f.get("police") or {}
    return "CaN" if p.get("italique") or int(p.get("graisse") or 800) >= 900 else "CaX"


def _taille(f, cle, texte, largeur, mini=28):
    """La taille de la fiche, réduite si le texte ne tient pas dans la largeur (≈ 0,5 em par caractère condensé)."""
    t = int((f.get("taille_texte_px") or {}).get(cle) or 72)
    n = max(1, len(str(texte)))
    return max(mini, min(t, int(largeur / (0.5 * n))))


def _ombre(f, neon):
    e = f.get("effets") or {}
    o = str(e.get("ombre") or "0 8px 18px rgba(0,0,0,.65)")
    return o if e.get("lueur") is False else f"{o},0 0 22px {neon}"


def _logo(cls, src, x, y, l, h):
    return f'<img class="{cls}" src="{_e(src)}" style="left:{x}px;top:{y}px;width:{l}px;height:{h}px">'


def _zone(f):
    z = f["zone_px"]
    return int(z["x"]), int(z["y"]), int(z["largeur"]), int(z["hauteur"])


def html(i, sorte, f, p):
    """→ (html, js(t, fin)) du cartouche `sorte` pour le plan `p`. Le contenu vient du plan :
    titre : texte/grand (+ petit) ; score : equipes, score, legende ; mercato : label/petit, montant/grand ;
    duel : equipes ou joueurs (+ stats) ; citation : citation/texte, auteur ; breaking : label/petit, texte/grand, sous."""
    x, y, l, h = _zone(f)
    fond = _c(f, "fond", "fond_centre", "fond_dom", "fond_gauche", defaut="#1C1F24")
    bord = _c(f, "bordure_acier", "bordure_titane", defaut="#8C95A0")
    neon = _c(f, "neon_gauche", "neon_haut", "neon_dom", "separateur_lime", "barre_gauche", "pilule_bg", defaut="#FF2A2A")
    neon2 = _c(f, "neon_droite", "neon_bas", "neon_ext", "separateur_lime", defaut=neon)
    texte = _c(f, "texte", "titre", "texte_ligne1", "titre_ligne2", "label", defaut="#FFFFFF")
    acc = _c(f, "texte_ligne2", "montant_or", "valeur", "titre_ligne1", "auteur", "stat_accent", "guillemets", "badge_vs", defaut=neon)
    pol = _police(f)
    incl = float(f.get("angle_inclinaison_deg") or 0)
    casse = "uppercase" if (f.get("police") or {}).get("casse", "uppercase") == "uppercase" else "none"
    boite = (f'position:absolute;left:{x}px;top:{y}px;width:{l}px;height:{h}px;box-sizing:border-box;background:{fond};'
             f'border:4px solid {bord};border-radius:14px;box-shadow:{_ombre(f, neon)}' + ('' if (f.get("effets") or {}).get("lueur") is False else f',inset 0 0 0 2px {neon2}55') + ';'
             f'transform:skewX({incl:g}deg);font-family:{pol},sans-serif;text-transform:{casse};color:{texte};'
             f'display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center;opacity:0;overflow:hidden')
    lu = (f.get("logo_club") or {})
    inner = []
    if sorte == "score":
        eq = [str(e) for e in (p.get("equipes") or ["", ""])][:2] + ["", ""]
        sc = [str(s) for s in (p.get("score") or ["", ""])][:2] + ["", ""]
        fs = _taille(f, "score", f"{sc[0]}-{sc[1]}", l * .45)
        ft = _taille(f, "trigramme", max(eq[:2], key=len), l * .3)
        inner.append(f'<div class="cart-l" style="display:flex;width:100%;justify-content:space-around;align-items:center">'
                     f'<b style="font-size:{ft}px">{_e(eq[0])}</b><b style="font-size:{fs}px;text-shadow:{_lueur(f, 22, neon)}">{_e(sc[0])}</b>'
                     f'<i style="font-size:{fs // 2}px;color:{_c(f, "separateur", "separateur_lime", defaut=neon2)}">–</i>'
                     f'<b style="font-size:{fs}px;text-shadow:{_lueur(f, 22, neon2)}">{_e(sc[1])}</b><b style="font-size:{ft}px">{_e(eq[1])}</b></div>')
        if p.get("legende"): inner.append(f'<small style="font-size:34px;opacity:.85">{_e(p["legende"])}</small>')
        logos = [lu.get("dom"), lu.get("ext")]
    elif sorte == "duel":
        eq = [str(e) for e in (p.get("joueurs") or p.get("equipes") or ["", ""])][:2] + ["", ""]
        st = [str(s) for s in (p.get("stats") or [])][:2]
        fn = _taille(f, "nom_joueur" if "nom_joueur" in (f.get("taille_texte_px") or {}) else "nom", max(eq[:2], key=len), l * .36)
        vs = (f'<b style="font-size:{int((f.get("taille_texte_px") or {}).get("vs") or 76)}px;color:{acc}">VS</b>')
        cote = lambda j: (f'<div style="display:flex;flex-direction:column;align-items:center;width:40%">'
                          + (f'<b style="font-size:{_taille(f, "stat", st[j], l * .3)}px;color:{acc}">{_e(st[j])}</b>' if len(st) == 2 else "")
                          + f'<b style="font-size:{fn}px">{_e(eq[j])}</b></div>')
        inner.append(f'<div class="cart-l" style="display:flex;width:100%;justify-content:space-around;align-items:flex-end">{cote(0)}{vs}{cote(1)}</div>')
        logos = [lu.get("gauche"), lu.get("droite")]
    elif sorte == "citation":
        cit = str(p.get("citation") or p.get("texte") or "")
        fc = _taille(f, "citation", cit, l * 2.2)
        inner.append(f'<div style="border-left:10px solid {_c(f, "barre_gauche", defaut=neon)};padding:0 34px;text-align:left;width:100%;box-sizing:border-box">'
                     f'<b style="font-size:{int(fc * 1.6)}px;color:{_c(f, "guillemets", "auteur", defaut=acc)};line-height:.6">«</b>'
                     f'<div style="font-size:{fc}px;line-height:1.05">{_e(cit)}</div>'
                     + (f'<small style="display:block;margin-top:14px;font-size:{_taille(f, "auteur", p["auteur"], l)}px;color:{acc}">— {_e(p["auteur"])}</small>'
                        if p.get("auteur") else "") + "</div>")
        logos = [lu]
    elif sorte == "mercato":
        lab = str(p.get("label") or p.get("petit") or "MERCATO")
        mt = str(p.get("montant") or p.get("grand") or p.get("texte") or "")
        cl = "label" if "label" in (f.get("taille_texte_px") or {}) else "onglet"
        cm = "montant" if "montant" in (f.get("taille_texte_px") or {}) else "corps"
        inner.append(f'<b style="font-size:{_taille(f, cl, lab, l * .9)}px;background:{_c(f, "onglet_bg", defaut=fond)};'
                     f'color:{_c(f, "onglet_txt", "label", defaut=texte)};padding:4px 22px;border-radius:8px">{_e(lab)}</b>'
                     f'<b style="font-size:{_taille(f, cm, mt, l * .9)}px;color:{acc};text-shadow:{_lueur(f, 18, neon)}">{_e(mt)}</b>')
        logos = [lu]
    else:                                        # titre, breaking
        lab = str(p.get("label") or p.get("petit") or ("INFO" if sorte == "breaking" else ""))
        l1 = str(p.get("grand") or p.get("texte") or "")
        l2 = str(p.get("sous") or "")
        tt = f.get("taille_texte_px") or {}
        cp = "pilule" if "pilule" in tt else "breaking"
        c1 = "ligne1" if "ligne1" in tt else "titre"
        if lab:
            inner.append(f'<b style="font-size:{_taille(f, cp, lab, l * .8)}px;background:{_c(f, "pilule_bg", "bandeau_breaking", defaut=neon)};'
                         f'color:{_c(f, "pilule_txt", defaut="#111315")};padding:4px 24px;border-radius:40px;margin-bottom:10px">{_e(lab)}</b>')
        inner.append(f'<b style="font-size:{_taille(f, c1, l1, l * 1.9)}px;line-height:1;color:{_c(f, "titre_ligne1", "texte_ligne1", "titre", defaut=texte)}">{_e(l1)}</b>')
        if l2: inner.append(f'<b style="font-size:{_taille(f, "ligne2", l2, l * .95)}px;line-height:1;'
                            f'color:{_c(f, "titre_ligne2", "texte_ligne2", defaut=acc)}">{_e(l2)}</b>')
        logos = [lu]
    out = f'<div class="cart cart-{sorte}" id="ca{i}" style="{boite}">' + "".join(inner) + "</div>"
    for z, src in zip(logos, [x for x in (p.get("logos") or []) if x]):
        if isinstance(z, dict) and z.get("largeur"):
            out += _logo(f"cart-logo ca{i}-logo", src, int(z["x"]), int(z["y"]), int(z["largeur"]), int(z["hauteur"]))
    an = f.get("animation") or {}
    ent, sor = (an.get("entree") or {}), (an.get("sortie") or {})

    def js(t, fin):
        de = max(.12, min(.6, int(ent.get("duree_ms") or 260) / 1000))
        ds = max(.1, min(.5, int(sor.get("duree_ms") or 180) / 1000))
        cible = f'"#ca{i},.ca{i}-logo"'
        return [f'tl.fromTo({cible},{_depart(ent.get("type"))},{{opacity:1,x:0,y:0,scale:1,scaleX:1,rotationX:0,clipPath:"inset(0% 0% 0% 0%)",'
                f'duration:{de:.2f},ease:"power3.out"}},{t + .05:.2f});',
                f'tl.to({cible},{{...{_depart(sor.get("type"))},duration:{ds:.2f},ease:"power2.in"}},{max(t + .6, fin - ds):.2f});']
    return out, js


def _depart(type_):
    """État hors écran d'une animation de fiche (« slam_3d_perspective », « wipe_haut », « slide_gauche_snap »…)."""
    t = str(type_ or "").lower()
    if "wipe" in t: return '{opacity:1,clipPath:"inset(0% 100% 0% 0%)"}'
    if "slam" in t: return "{opacity:0,scale:1.6,rotationX:-40}"
    if "split" in t or "collapse" in t or "clash" in t: return "{opacity:0,scaleX:0}"
    if "slide_gauche" in t or "glisse" in t or "flash" in t: return "{opacity:0,x:-1100}"
    if "slide_droite" in t: return "{opacity:0,x:1100}"
    if "slide_haut" in t: return "{opacity:0,y:-300}"
    if "slide_bas" in t or "vertical" in t: return "{opacity:0,y:300}"
    if "pop" in t or "zoom" in t or "expand" in t or "scale" in t: return "{opacity:0,scale:.4}"
    return "{opacity:0}"


CSS = (".cart b,.cart small,.cart i{display:block;font-style:normal}"
       ".cart-logo{position:absolute;object-fit:contain;opacity:0;filter:drop-shadow(0 6px 10px rgba(0,0,0,.6))}")
