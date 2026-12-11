"""Habillage en HTML (HyperFrames, Apache-2.0) : titres, cartons, sources, sous-titres mot à mot, barre de progression.

Le moteur Python fabrique l'image « nue » (clips, photos, caméra, son) ; ce module écrit une composition HTML +
GSAP posée par-dessus, et HyperFrames la rend en MP4. Un style par chaîne (style_visuel.habillage_style).

    rendre(v, mots, plans, fond_mp4, dossier, theme) -> chemin du MP4 final
"""
import html, os, re, shutil, subprocess, unicodedata
from pathlib import Path

ICI = Path(__file__).resolve().parent
NOMBRES = {"un": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10}


from . import outils


def _n(w):
    return unicodedata.normalize("NFD", w.lower()).encode("ascii", "ignore").decode().strip(".,!?;:…«»\"' ")


def _e(t):
    return html.escape(str(t), quote=True)


STYLES = {
    # Glitch2fou : interface de jeu, néons cyan/rose, cartons de « clip », barre d'XP
    "jeu": {
        "css": """
#root{font-family:Noir,sans-serif}
.lignes{display:none}
.hud{position:absolute;top:70px;left:56px;right:56px;display:flex;justify-content:space-between;align-items:center;font:30px/1 Mono,monospace;color:#39f5ff;letter-spacing:.06em}
.rec{display:flex;gap:14px;align-items:center;background:rgba(0,0,0,.55);border:2px solid rgba(57,245,255,.6);padding:12px 18px;border-radius:8px}
.rec i{width:18px;height:18px;border-radius:50%;background:#ff2e88;box-shadow:0 0 12px #ff2e88}
.marque{font-size:46px;color:#fff;letter-spacing:.04em;text-shadow:3px 0 #ff2e88,-3px 0 #39f5ff}
.source{position:absolute;top:150px;left:56px;font:28px Mono,monospace;color:#fff;background:rgba(0,0,0,.6);padding:8px 16px;border-radius:6px;opacity:0}
.titre{position:absolute;left:50px;right:50px;top:230px;text-align:center;opacity:0;font-size:84px;line-height:1;color:#fff;text-transform:uppercase;
  text-shadow:5px 0 #ff2e88,-5px 0 #39f5ff,0 10px 30px rgba(0,0,0,.6)}
.carton{position:absolute;left:0;right:0;top:330px;text-align:center;opacity:0}
.carton small{display:inline-block;font:34px Mono,monospace;color:#0a0614;background:#39f5ff;padding:8px 20px;letter-spacing:.2em}
.carton b{display:block;font-size:108px;line-height:1;color:#fff;margin-top:18px;text-transform:uppercase;text-shadow:6px 0 #ff2e88,-6px 0 #39f5ff,0 10px 30px rgba(0,0,0,.6)}
.fleche{position:absolute;width:190px;height:190px;opacity:0;filter:drop-shadow(0 6px 14px rgba(0,0,0,.55))}
.tampon{position:absolute;left:50%;top:1000px;transform:translate(-50%,-50%) rotate(-10deg);font-size:92px;color:#ff2e88;border:9px solid #ff2e88;
  padding:6px 34px;border-radius:18px;text-transform:uppercase;opacity:0;background:rgba(10,6,20,.35)}
.sous{position:absolute;left:60px;right:60px;bottom:300px;text-align:center;font-size:76px;line-height:1.02;color:#fff;text-transform:uppercase;opacity:0;
  -webkit-text-stroke:10px #000;paint-order:stroke fill}
.sous span{display:inline-block;margin:0 .12em}
.sous span.cle{color:#39f5ff}
.xp{position:absolute;left:56px;right:56px;bottom:120px;height:22px;border:3px solid rgba(255,255,255,.85);border-radius:4px;background:rgba(0,0,0,.5)}
.xp i{display:block;height:100%;width:100%;transform-origin:left;transform:scaleX(0);background:linear-gradient(90deg,#39f5ff,#ff2e88)}
.xp em{position:absolute;right:0;top:-48px;font:30px Mono,monospace;color:#fff;font-style:normal}
.flash{position:absolute;inset:0;background:#fff;opacity:0;mix-blend-mode:overlay}""",
        # 04/12 (créateur) : plus de lignes horizontales, de nom de chaîne en coin, d'étiquette « CLIPS X · LIVE » ni de barre XP
        "fixe": '<div class="xp" style="display:none"><i id="xp"></i></div><div class="flash" id="flash"></div>',
    },
    # Style actuel des Shorts (02/12, recherche herk-edit-kit / motionmaxxing) : aucun « habillage de page » (pas de marque
    # dans un coin, pas de barre de progression), sous-titres de 1 à 3 mots dans une même boîte sombre, changement sec,
    # 03/12 (créateur) : sous-titres AU MILIEU (jonction des clips), sans boîte sombre qui mange l'image, contour noir.
    # Montserrat ExtraBold en capitales, accent serif (Abril Fatface) sur les petits mots, couleur sur les mots forts.
    "net": {
        "mot_a_mot": False,
        "css": """
#root{font-family:Mont,sans-serif}
.titre{position:absolute;left:0;right:0;top:210px;text-align:center;opacity:0}
.titre span.b{display:inline-block;font-size:70px;line-height:1.05;color:#fff;text-transform:uppercase;max-width:900px;
  -webkit-text-stroke:10px rgba(0,0,0,.9);paint-order:stroke fill;text-shadow:0 6px 18px rgba(0,0,0,.5)}
.carton{position:absolute;left:0;right:0;top:210px;text-align:center;opacity:0}
.carton small{display:inline-block;font-size:30px;color:#0c0c0e;background:#3de0c8;padding:6px 16px;border-radius:10px;letter-spacing:.08em}
.carton b{display:block;width:max-content;max-width:900px;margin:14px auto 0;font-size:84px;line-height:1.05;color:#fff;text-transform:uppercase;
  background:rgba(12,12,14,.84);border:2px solid rgba(255,255,255,.22);border-radius:20px;padding:14px 30px}
.fleche{position:absolute;width:170px;height:170px;opacity:0;filter:drop-shadow(0 6px 14px rgba(0,0,0,.55))}
.tampon{position:absolute;left:50%;top:300px;transform:translate(-50%,-50%);font-size:70px;color:#3de0c8;text-transform:uppercase;
  letter-spacing:.02em;opacity:0;white-space:nowrap;-webkit-text-stroke:8px rgba(0,0,0,.85);paint-order:stroke fill;
  text-shadow:0 6px 18px rgba(0,0,0,.5)}
.sous{position:absolute;left:0;right:0;top:960px;transform:translateY(-50%);text-align:center;opacity:0}
.sous .boite{display:inline-block;font-size:68px;line-height:1.08;color:#fff;text-transform:uppercase;max-width:900px;
  -webkit-text-stroke:14px #000;paint-order:stroke fill;
  text-shadow:0 0 18px rgba(0,0,0,.95),0 0 36px rgba(0,0,0,.8),0 6px 0 rgba(0,0,0,.9)}
.titre .petit{display:inline-block;font:800 36px Mont,sans-serif;color:#0c0c0e;background:#3de0c8;padding:8px 20px;
  border-radius:10px;letter-spacing:.06em;text-transform:uppercase;margin-bottom:22px;box-shadow:0 6px 18px rgba(0,0,0,.5)}
.sous span{display:inline-block;margin:0 .1em}
.sous.cle .boite{color:#ffd23f}
.sous.serif .boite{font-family:Abril,serif;text-transform:none;font-size:72px;letter-spacing:.01em}
.xp,.flash{display:none}""",
        "fixe": '<div class="xp"><i id="xp"></i></div><div class="flash" id="flash"></div>',
    },
    # 04/12 (créateur) : « net » + titres en 3D (relief Anton, lettres qui basculent une par une, GSAP SplitText),
    # mots forts du sous-titre en relief. Essai sur WTF Club ; Glitch2fou garde « net » pour comparer.
    # Histoires en dessin animé : rien par-dessus le dessin sauf les sous-titres et quelques titres, style conte
    "conte": {
        "css": """
#root{font-family:Noir,sans-serif}
.titre{position:absolute;left:50px;right:50px;top:200px;text-align:center;opacity:0;font-size:88px;line-height:1;color:#fff8e6;text-transform:uppercase;
  -webkit-text-stroke:12px #2a1a10;paint-order:stroke fill}
.carton{position:absolute;left:0;right:0;top:300px;text-align:center;opacity:0}
.carton small{display:none}
.carton b{display:block;font-size:100px;line-height:1;color:#fff8e6;text-transform:uppercase;-webkit-text-stroke:12px #2a1a10;paint-order:stroke fill}
.fleche{position:absolute;width:190px;height:190px;opacity:0}
.tampon{position:absolute;left:50%;top:760px;transform:translate(-50%,-50%) rotate(-8deg);font-size:160px;color:#c8102e;border:14px solid #c8102e;
  padding:4px 44px;border-radius:20px;font-weight:900;text-transform:uppercase;opacity:0;background:rgba(255,248,230,.85)}
.sous{position:absolute;left:60px;right:60px;bottom:260px;text-align:center;font-size:74px;line-height:1.02;color:#fff;text-transform:uppercase;opacity:0;
  -webkit-text-stroke:11px #000;paint-order:stroke fill}
.sous span{display:inline-block;margin:0 .12em}
.sous span.cle{color:#ffd23f}
.xp,.flash{display:none}""",
        "fixe": '<div class="xp"><i id="xp"></i></div><div class="flash" id="flash"></div>',
    },
}


def _clair(h):
    h = h.lstrip("#"); r, g, b = (int(h[k:k + 2], 16) for k in (0, 2, 4)); return 0.299 * r + 0.587 * g + 0.114 * b


OUTILS_CSS = (".badge{position:absolute;left:50%;top:560px;width:250px;height:250px;margin:-125px 0 0 -125px;border-radius:48px;"
              "display:flex;align-items:center;justify-content:center;opacity:0;box-shadow:0 18px 50px rgba(0,0,0,.55)}"
              ".badge svg{width:62%;height:62%}.badge.nu{background:none;box-shadow:none}.badge.nu svg{width:100%;height:100%;"
              "filter:drop-shadow(0 14px 30px rgba(0,0,0,.6))}.badge.drapeau{width:330px;height:248px;margin:-124px 0 0 -165px}"
              ".badge.drapeau svg{border-radius:22px;outline:8px solid #fff}"
              ".graph{position:absolute;left:70px;right:70px;top:330px;padding:34px 38px;border-radius:30px;background:rgba(12,12,14,.86);"
              "opacity:0;font-family:Mont,sans-serif;color:#fff;box-shadow:0 18px 50px rgba(0,0,0,.5)}"
              ".graph h3{margin:0 0 22px;font-size:46px;text-transform:uppercase;letter-spacing:.02em}"
              ".gl{display:flex;align-items:center;gap:18px;margin:16px 0}.gn{width:200px;font-size:40px;text-transform:uppercase}"
              ".gb{flex:1;height:58px;border-radius:14px;background:rgba(255,255,255,.12);overflow:hidden}"
              ".gb i{display:block;height:100%;background:#3de0c8;transform-origin:left center;transform:scaleX(0)}"
              ".gl b{min-width:170px;text-align:right;font-size:46px}"
              # 04/12 (lot 1) : compteur et fiche en style viral (plus de « PowerPoint » PIL) : chiffre géant blanc, unité
              # jaune, légende en boîte blanche ; fiche = bandeau nom qui glisse depuis la gauche
              ".cpt{position:absolute;left:30px;right:30px;top:360px;text-align:center;opacity:0;font-family:Mont,sans-serif}"
              ".cpt b{display:block;font-size:210px;line-height:1;color:#fff;-webkit-text-stroke:12px #000;paint-order:stroke fill;"
              "text-shadow:0 10px 0 #000;letter-spacing:-.02em;white-space:nowrap}.cpt b u{text-decoration:none;color:#FFE500;font-size:.5em;text-transform:uppercase}"
              ".cpt i{display:inline-block;margin-top:22px;font:900 44px Mont,sans-serif;font-style:normal;color:#000;background:#fff;"
              "padding:10px 24px;border-radius:14px;text-transform:uppercase;opacity:0}"
              ".fic{position:absolute;left:0;top:1180px;opacity:0;font-family:Mont,sans-serif;max-width:900px}"
              ".fic small{display:inline-block;font:900 30px Mont,sans-serif;color:#000;background:#FFE500;padding:8px 18px 8px 50px;"
              "text-transform:uppercase}.fic b{display:block;font:900 68px/1.05 Mont,sans-serif;color:#000;background:#fff;"
              "padding:14px 30px 14px 50px;text-transform:uppercase}.fic em{display:block;font:800 36px Mont,sans-serif;font-style:normal;"
              "color:#fff;background:rgba(0,0,0,.78);padding:10px 30px 12px 50px}"
              # 05/12 (Yamal) : tableau de score (plan "score") en style viral, posé sur un clip qui bouge
              ".sco{position:absolute;left:60px;right:60px;top:430px;opacity:0;font-family:Mont,sans-serif;text-align:center}"
              ".sco i{display:inline-block;font:900 46px Mont,sans-serif;font-style:normal;color:#000;background:#FFE500;"
              "padding:10px 28px;border-radius:14px;text-transform:uppercase;margin-bottom:20px}"
              ".sco .bd{display:flex;align-items:center;justify-content:center;background:rgba(10,10,14,.88);border-radius:40px;"
              "padding:34px 16px 30px;box-shadow:0 18px 50px rgba(0,0,0,.55);border:6px solid #fff}"
              ".sco .eq{flex:1;display:flex;flex-direction:column;align-items:center;min-width:0}"
              ".sco .eq b{font-size:230px;line-height:1;color:#fff;font-weight:900}.sco .eq.gagne b{color:#FFE500}"
              ".sco .eq span{font:900 50px Mont,sans-serif;color:#fff;text-transform:uppercase;white-space:nowrap}"
              ".sco .tr{font:900 150px Mont,sans-serif;color:#fff;padding:0 6px 40px}")


RELIEF = ",".join(f"{k}px {k}px 0 #0b5f55" for k in range(1, 9)) + ",10px 14px 22px rgba(0,0,0,.55)"
STYLES["net3d"] = {**STYLES["net"], "split": True, "css": STYLES["net"]["css"] + f"""
#root{{perspective:1400px}}
.titre{{top:190px}}
.titre span.b{{font-family:Anton,Mont,sans-serif;font-size:118px;line-height:1.02;letter-spacing:.01em;color:#fff;
  -webkit-text-stroke:0;text-shadow:{RELIEF};transform-style:preserve-3d}}
.titre span.b .ch{{display:inline-block;transform-origin:50% 100% -20px}}
.sous.cle .boite{{color:#ffd23f;-webkit-text-stroke:8px rgba(0,0,0,.9);text-shadow:{",".join(f"{k}px {k}px 0 #5a3d00" for k in range(1, 6))}}}"""}


# 04/12 — style « viral », mesuré sur les Shorts les plus vus de nos thèmes (1 à 20 M de vues, images YouTube hq/sd,
# planche dans docs/style-viral.md) et non plus au goût : sous-titres PETITS (~4 % de la hauteur), 1-2 mots, sans-serif
# très grasse et sobre (Montserrat Black), blanc + contour fin + ombre portée nette (pas de halo flou), mot fort en jaune
# pur #FFE500. Sur-titre façon TikTok : boîte blanche, texte noir (plus de pastille turquoise). Titres : même police,
# blanc, ombre nette. Aucune police « cartoon » : aucun des Shorts viraux étudiés n'en utilise.
JAUNE = "#FFE500"
STYLES["viral"] = {**STYLES["net"], "mots_max": 2, "css": STYLES["net"]["css"] + f"""
#root{{font-family:Mont,sans-serif}}
.sous .boite{{font-size:58px;line-height:1.1;letter-spacing:-.005em;-webkit-text-stroke:9px #000;
  text-shadow:0 5px 0 #000,0 0 6px rgba(0,0,0,.6)}}
.sous.cle .boite{{color:{JAUNE}}}
.sous.serif .boite{{font-family:Mont,sans-serif;text-transform:uppercase;font-size:58px}}
.titre span.b{{font-size:76px;line-height:1.04;-webkit-text-stroke:10px #000;text-shadow:0 6px 0 #000}}
.titre .petit{{font:900 34px Mont,sans-serif;color:#000;background:#fff;padding:10px 22px;border-radius:14px;letter-spacing:0;
  box-shadow:none;display:table;margin:0 auto 16px}}
.tampon{{color:{JAUNE};-webkit-text-stroke:9px #000;text-shadow:0 6px 0 #000}}
.carton small{{color:#000;background:#fff;border-radius:12px;font-weight:900}}
.carton b{{background:#fff;color:#000;border:0}}
.gb i{{background:{JAUNE}}}"""}

# 04/12 (créateur) : couleurs des mots forts variées d'une vidéo à l'autre, et jamais confondues avec le fond du clip
PALETTE = ["#FFE500", "#3BFF6E", "#FFE500", "#2EE6FF", "#FF8A00", "#FFE500", "#FF3DAE", "#B78CFF"]   # jaune (validé) le plus fréquent


def _rgb(h):
    h = h.lstrip("#"); return tuple(int(h[k:k + 2], 16) for k in (0, 2, 4))


def _ecart(c1, c2):
    """Écart perçu entre deux couleurs (teinte + luminosité), 0 à ~1."""
    import colorsys
    h1, l1, s1 = colorsys.rgb_to_hls(*[x / 255 for x in c1]); h2, l2, s2 = colorsys.rgb_to_hls(*[x / 255 for x in c2])
    dh = min(abs(h1 - h2), 1 - abs(h1 - h2)) * 2 * min(1, (s1 + s2) * 1.5)
    return max(dh, abs(l1 - l2) * 1.4)


def couleur_mot(fond_rgb, base=0):
    """Couleur du mot fort : celle de la vidéo (base) si elle ressort sur le fond, sinon la plus éloignée de la palette."""
    ordre = PALETTE[base:] + PALETTE[:base]
    if not fond_rgb: return ordre[0]
    for c in ordre:
        if _ecart(_rgb(c), fond_rgb) >= 0.35: return c
    return max(ordre, key=lambda c: _ecart(_rgb(c), fond_rgb))


ZONE_FLECHE = (70, 340, 1010, 1380)      # où une flèche peut vivre : sous le titre, au-dessus des sous-titres
ANGLES_FLECHE = (-135, -45, 180, 0, -90, 135, 45, 90)      # d'où elle arrive, par ordre de préférence (0 = de la droite)


def placer_fleche(x, y, l=None, h=None, interdits=()):
    """11/12 (créateur, ratons : « la flèche est sur la tête du chat ») : la flèche ne touche JAMAIS le sujet. Elle s'arrête
    au bord de l'ovale qui l'entoure et arrive du côté libre (8 côtés essayés : dans l'image, hors titre, hors sous-titres,
    hors des autres sujets `interdits` = [(x1, y1, x2, y2)] en pixels). → {"pointe", "queue", "rx", "ry", "angle"} (pixels)."""
    import math
    cx, cy = float(x) * 1080, float(y) * 1920
    rx = min(420, max(90, (float(l) if l else 0.17) * 1080 / 2 + 34))
    ry = min(420, max(90, (float(h) if h else 0.095) * 1920 / 2 + 34))
    x1, y1, x2, y2 = ZONE_FLECHE
    hors = lambda px, py: max(0, x1 - px, px - x2) + max(0, y1 - py, py - y2)
    dans = lambda px, py: any(a <= px <= c and b <= py <= d for a, b, c, d in interdits)
    mieux = None
    for rang, ang in enumerate(ANGLES_FLECHE):
        c, si = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        k = min(rx / max(1e-6, abs(c)), ry / max(1e-6, abs(si)))        # bord du RECTANGLE du sujet : jamais dans un coin
        pointe = (cx + k * c, cy + k * si); queue = (pointe[0] + 210 * c, pointe[1] + 210 * si)
        cout = rang + 3 * hors(*pointe) + hors(*queue) + 1000 * (dans(*pointe) + dans(*queue))
        if mieux is None or cout < mieux[0]: mieux = (cout, pointe, queue, ang)
    return {"pointe": mieux[1], "queue": mieux[2], "rx": rx, "ry": ry, "angle": mieux[3]}


def fleche_html(i, f, t, fin, accent="#fff"):
    """Flèche fine qui se dessine + sujet qui s'illumine (le reste de l'image baisse un peu) : (html, [lignes gsap])."""
    import math
    x, y = float(f.get("x", .5)), float(f.get("y", .45))
    cadre = f.get("_cadre") or ()
    pl = placer_fleche(x, y, *(cadre[2:4] if len(cadre) >= 4 else ()))
    (px, py), (qx, qy), rx, ry = pl["pointe"], pl["queue"], pl["rx"], pl["ry"]
    cx, cy = x * 1080, y * 1920
    nx, ny = -(py - qy) / 210, (px - qx) / 210                       # la courbe : un trait de main, pas une règle
    kx, ky = (px + qx) / 2 + nx * 46, (py + qy) / 2 + ny * 46
    d = math.atan2(py - ky, px - kx)
    tete = "".join(f"M{px:.0f} {py:.0f} L{px - 36 * math.cos(d + s):.0f} {py - 36 * math.sin(d + s):.0f} " for s in (.5, -.5))
    trait = 'fill="none" stroke-linecap="round" stroke-linejoin="round"'
    sil = 'display:none;' if f.get("_silhouette") else ''      # la forme du sujet est déjà éclairée dans l'image (silhouette.py)
    html = (f'<div id="l{i}" style="{sil}position:absolute;left:0;top:0;width:1080px;height:1920px;opacity:0;background:radial-gradient('
            f'ellipse {rx * 2.3:.0f}px {ry * 2.3:.0f}px at {cx:.0f}px {cy:.0f}px,rgba(0,0,0,0) 0,rgba(0,0,0,0) 52%,rgba(0,0,0,.46) 100%)"></div>'
            f'<div id="h{i}" style="{sil}position:absolute;left:{cx - rx:.0f}px;top:{cy - ry:.0f}px;width:{2 * rx:.0f}px;height:{2 * ry:.0f}px;'
            'border-radius:50%;opacity:0;mix-blend-mode:screen;background:radial-gradient(ellipse at center,rgba(255,255,255,.26),'
            f'rgba(255,255,255,.08) 60%,rgba(255,255,255,0) 74%);box-shadow:0 0 0 2px rgba(255,255,255,.32),0 0 64px 12px {accent}"></div>'
            f'<svg class="fleche" id="f{i}" viewBox="0 0 1080 1920" style="left:0;top:0;width:1080px;height:1920px;'
            'filter:drop-shadow(0 3px 8px rgba(0,0,0,.6))">'
            f'<path class="tr" pathLength="1" d="M{qx:.0f} {qy:.0f} Q{kx:.0f} {ky:.0f} {px:.0f} {py:.0f}" stroke="#fff" stroke-width="7" '
            f'stroke-dasharray="1" stroke-dashoffset="1" {trait}/>'
            f'<path class="te" d="{tete}" stroke="#fff" stroke-width="7" opacity="0" {trait}/></svg>')
    t0 = t + .1 + float(f.get("retard", 0)); f1 = max(t0 + .5, fin - .2)
    js = [f'tl.fromTo("#l{i}",{{opacity:0}},{{opacity:1,duration:.3,ease:"power2.out"}},{t0:.2f});',
          f'tl.fromTo("#h{i}",{{opacity:0,scale:1.3}},{{opacity:1,scale:1,duration:.32,ease:"back.out(1.6)"}},{t0:.2f});',
          f'tl.to("#h{i}",{{scale:1.05,duration:.5,repeat:3,yoyo:true,ease:"sine.inOut"}},{t0 + .32:.2f});',
          f'tl.set("#f{i}",{{opacity:1}},{t0 + .08:.2f});',
          f'tl.to("#f{i} .tr",{{attr:{{"stroke-dashoffset":0}},duration:.26,ease:"power2.out"}},{t0 + .08:.2f});',
          f'tl.to("#f{i} .te",{{attr:{{opacity:1}},duration:.08}},{t0 + .3:.2f});',
          f'tl.to("#h{i},#l{i}",{{opacity:0,duration:.2}},{f1:.2f});',
          # sujet suivi par sa silhouette : la flèche le désigne 1 s puis s'efface (il bouge, elle non) ; la lueur, elle, le suit
          f'tl.to("#f{i}",{{opacity:0,duration:.2}},{min(f1, t0 + 1.0) if f.get("_silhouette") else f1:.2f});']
    return html, js


def _base(v):
    import hashlib
    return int(hashlib.md5(str(v.get("id", "")).encode()).hexdigest(), 16) % len(PALETTE)


def _css_portraits():
    from . import portraits
    return portraits.CSS


def composition(v, mots, plans, duree, style="jeu", marque="", etiquette="CLIPS X · LIVE", sources=None):
    """Le HTML de l'habillage. sources : [(début, fin, « @compte »)] pour les badges de source."""
    st = STYLES[style]
    cles = {_n(m) for m in (v.get("mots_cles") or [])}
    corps, js = [], ["const tl=gsap.timeline({paused:true});", f'tl.to("#xp",{{scaleX:1,duration:{duree:.2f},ease:"none"}},0);']
    # badges de source
    sources = []          # 01/12 (créateur) : pas de nom d'utilisateur à l'image (la source reste dans la description)
    for k, (a, b, nom) in enumerate(sources or []):
        corps.append(f'<div class="source" id="s{k}">{_e(nom)}{" sur X" if nom.startswith("@") else ""}</div>')
        js.append(f'tl.set("#s{k}",{{opacity:1}},{a:.2f}).set("#s{k}",{{opacity:0}},{b:.2f});')
    # cartons « numéro N », titres de plan, tampons
    total = sum(1 for p in plans if re.match(r"(?:et )?num[ée]ro \w+", p.get("a", ""), re.I))
    k = 0
    for i, p in enumerate(plans):
        t, fin = p["_debut"], p["_fin"]
        m = re.match(r"(?:et )?num[ée]ro (\w+)", p.get("a", ""), re.I)
        if m and total > 1:
            n = NOMBRES.get(m.group(1).lower(), m.group(1))
            titre = p.get("texte") or p.get("titre_carton") or ""
            corps.append(f'<div class="carton" id="c{i}"><small>CLIP {n}/{total}</small>' + (f'<b>{_e(titre)}</b>' if titre else "") + "</div>")
            js += [f'tl.to("#flash",{{opacity:.3,duration:.06}},{t:.2f}).to("#flash",{{opacity:0,duration:.25}},{t + .06:.2f});',
                   f'tl.fromTo("#c{i}",{{opacity:0,scale:1.4,x:-40}},{{opacity:1,scale:1,x:0,duration:.25,ease:"back.out(2)"}},{t:.2f});',
                   f'tl.to("#c{i}",{{x:8,duration:.05,repeat:5,yoyo:true}},{t + .3:.2f});',
                   f'tl.to("#c{i}",{{opacity:0,y:-40,duration:.25}},{min(fin, t + 2.2) - .25:.2f});']
            k += 1
        elif p.get("_y3d") and p.get("type") not in ("titre", "fiche", "compteur", "score"):
            pass                                     # 10/12 : le plan 3D porte déjà son texte, pas de titre posé dessus
        elif p.get("texte") or p.get("type") == "titre":
            txt = p.get("texte") or p.get("grand") or ""
            petit = p.get("petit")
            yt = p.get("_y_titre")               # 10/12 : un texte du clip occupe le haut → notre titre est posé dessous
            corps.append(f'<div class="titre" id="t{i}"' + (f' style="top:{int(yt)}px"' if yt else "") + '>' + (f'<div class="petit">{_e(petit)}</div>' if petit else "")
                         + f'<span class="b">{_e(txt)}</span></div>')
            if t < 0.1:
                # 11/12 (créateur : « rendre la première seconde plus attrayante, avec du texte ») : la toute première
                # image d'un Short est celle que le fil YouTube montre avant le son. Le titre d'accroche y est DÉJÀ,
                # entier ; il ne fait que se poser (léger recul), au lieu d'arriver après 8 images sur une image nue.
                js.append(f'tl.set("#t{i}",{{opacity:1}},0);tl.fromTo("#t{i}",{{scale:1.14}},{{scale:1,duration:.35,ease:"power3.out"}},0);')
            elif st.get("split"):            # lettres qui basculent en 3D une par une (SplitText, gratuit depuis 2025)
                js += [f'tl.set("#t{i}",{{opacity:1}},{t:.2f});',
                       f'(function(){{const c=SplitText.create("#t{i} .b",{{type:"words,chars",charsClass:"ch"}}).chars;'
                       f'tl.fromTo(c,{{opacity:0,rotationX:-100,y:60,z:-200}},{{opacity:1,rotationX:0,y:0,z:0,duration:.45,'
                       f'ease:"back.out(1.8)",stagger:.035}},{t + .05:.2f});'
                       f'tl.to("#t{i} .b",{{rotationY:6,rotationX:4,duration:1.2,ease:"sine.inOut",yoyo:true,repeat:1}},{t + .5:.2f});}})();']
            else: js.append(f'tl.fromTo("#t{i}",{{opacity:0,y:30,scale:.9}},{{opacity:1,y:0,scale:1,duration:.3,ease:"back.out(2)"}},{t + .05:.2f});')
            js += [
                   f'tl.to("#t{i}",{{opacity:0,duration:.2}},{max(t + .4, fin - .2):.2f});']
        if p.get("type") == "compteur" and p.get("a_valeur") is not None and not p.get("texte"):
            de, a = float(p.get("de", 0)), float(p["a_valeur"]); pre, un = _e(p.get("prefixe", "")), _e(p.get("unite", ""))
            ech, suf = (1e6, " M") if a >= 1e6 else (1e3, " k") if a >= 1e5 else (1, "")    # 12 000 000 → « 12 M »
            de, a = de / ech, a / ech
            dec = 1 if ech > 1 and a < 10 and a != int(a) else 0
            larg = len(f"{a:,.{dec}f}{suf}") + (len(p.get("prefixe", "")) + 0.5 * len(p.get("unite", "")) + 1 if un else 0)
            fs = int(min(210, 1500 / max(1, larg)))
            corps.append(f'<div class="cpt" id="k{i}"><b style="font-size:{fs}px">{pre}<span id="kv{i}">{de:.{dec}f}</span>{suf}' + (f' <u>{un}</u>' if un else "")
                         + "</b>" + (f'<i id="kl{i}">{_e(p["legende"])}</i>' if p.get("legende") else "") + "</div>")
            dur = max(.5, min(1.4, (fin - t) * .55))
            js += [f'tl.fromTo("#k{i}",{{opacity:0,scale:.6}},{{opacity:1,scale:1,duration:.25,ease:"back.out(2.4)"}},{t + .05:.2f});',
                   f'(function(){{const o={{v:{de}}},e=document.getElementById("kv{i}");tl.to(o,{{v:{a},duration:{dur:.2f},ease:"expo.out",'
                   f'onUpdate:()=>{{e.textContent=o.v.toLocaleString("fr-FR",{{maximumFractionDigits:{dec},minimumFractionDigits:{dec}}})}}}},{t + .1:.2f});}})();',
                   f'tl.fromTo("#k{i}",{{scale:1}},{{scale:1.08,duration:.12,yoyo:true,repeat:1}},{t + .1 + dur:.2f});',
                   f'tl.to("#k{i}",{{opacity:0,duration:.2}},{max(t + .6, fin - .2):.2f});']
            if p.get("legende"): js.append(f'tl.fromTo("#kl{i}",{{opacity:0,y:20}},{{opacity:1,y:0,duration:.25}},{t + .2 + dur:.2f});')
        if p.get("type") == "fiche" and p.get("lignes") and not p.get("texte"):
            L = [str(x) for x in p["lignes"]] + ["", "", ""]
            corps.append(f'<div class="fic" id="h{i}">' + (f'<small>{_e(L[0])}</small>' if L[0] else "") + f'<b>{_e(L[1])}</b>'
                         + (f'<em>{_e(L[2])}</em>' if L[2] else "") + "</div>")
            js += [f'tl.fromTo("#h{i} > *",{{x:-1000}},{{x:0,duration:.35,ease:"power4.out",stagger:.08}},{t + .05:.2f});',
                   f'tl.set("#h{i}",{{opacity:1}},{t + .05:.2f});',
                   f'tl.to("#h{i} > *",{{x:-1000,duration:.25,ease:"power3.in",stagger:.05}},{max(t + .8, fin - .3):.2f});']
        if p.get("type") == "score" and p.get("score") and not p.get("texte"):
            eq = [str(e) for e in (p.get("equipes") or ["", ""])][:2] + ["", ""]
            sc = [int(x) for x in p["score"]][:2] + [0, 0]
            g = 0 if sc[0] > sc[1] else 1 if sc[1] > sc[0] else -1
            corps.append(f'<div class="sco" id="s{i}">' + (f'<i>{_e(p["legende"])}</i>' if p.get("legende") else "") + '<div class="bd">'
                         + "".join(f'<div class="eq{" gagne" if g == j else ""}"><b id="s{i}_{j}">{sc[j]}</b>'
                                   f'<span style="font-size:{int(min(50, 700 / max(1, len(eq[j]))))}px">{_e(eq[j])}</span></div>'
                                   + ('<div class="tr">-</div>' if j == 0 else "") for j in range(2)) + "</div></div>")
            js += [f'tl.fromTo("#s{i}",{{opacity:0,y:-260,scale:.85}},{{opacity:1,y:0,scale:1,duration:.4,ease:"back.out(1.8)"}},{t + .05:.2f});',
                   f'tl.fromTo("#s{i} .gagne b",{{scale:1.6}},{{scale:1,duration:.45,ease:"elastic.out(1,.5)"}},{t + .4:.2f});',
                   f'tl.to("#s{i}",{{opacity:0,y:-60,duration:.25}},{max(t + .8, fin - .25):.2f});']
        for kp, pt in enumerate(p.get("_portraits") or []):      # personne citée : portrait détouré au mot (portraits.py)
            from . import portraits
            h_, j_ = portraits.html(i, kp, pt, _e); corps.append(h_); js += j_
        f = p.get("fleche")
        if isinstance(f, dict):              # flèche fine à côté du sujet, qui s'illumine (leçon fleche-a-cote-sujet-eclaire)
            h_, j_ = fleche_html(i, f, t, fin, PALETTE[_base(v)]); corps.append(h_); js += j_
        b = outils.badge(p.get("badge"))       # logo de marque, drapeau ou émoji (boîte à outils, règle 8)
        if b:
            svg = re.sub(r"<title>.*?</title>", "", Path(b["svg"]).read_text())
            sombre = b["mono"] and _clair(b["fond"]) < 60
            if b["mono"]:
                svg = svg.replace("<svg ", f'<svg fill="{b["fond"] if sombre else "#fff"}" ', 1)
                corps.append(f'<div class="badge" id="b{i}" style="background:{"#fff" if sombre else b["fond"]}">{svg}</div>')
            else:
                corps.append(f'<div class="badge nu{" drapeau" if "flag" in str(b["svg"]) else ""}" id="b{i}">{svg}</div>')
            js += [f'tl.fromTo("#b{i}",{{opacity:0,scale:.3,rotation:-12}},{{opacity:1,scale:1,rotation:0,duration:.35,ease:"back.out(2.2)"}},{t + .05:.2f});',
                   f'tl.to("#b{i}",{{y:-14,duration:.6,repeat:3,yoyo:true,ease:"sine.inOut"}},{t + .4:.2f});',
                   f'tl.to("#b{i}",{{opacity:0,scale:.8,duration:.2}},{min(max(t + .6, fin - .2), t + 2.6):.2f});']
        g = p.get("graphique")
        if isinstance(g, dict) and g.get("barres"):     # barres animées (chiffres VRAIS du script seulement)
            barres = [(str(x[0]), float(x[1])) for x in g["barres"][:5] if isinstance(x, (list, tuple)) and len(x) >= 2]
            mx = max((v for _, v in barres), default=1) or 1
            u = _e(g.get("unite", ""))
            lignes = "".join(f'<div class="gl"><span class="gn">{_e(n)}</span><div class="gb"><i id="gb{i}_{k}"></i></div>'
                             f'<b id="gv{i}_{k}">0{u}</b></div>' for k, (n, _) in enumerate(barres))
            corps.append(f'<div class="graph" id="gr{i}">' + (f'<h3>{_e(g["titre"])}</h3>' if g.get("titre") else "") + lignes + "</div>")
            js.append(f'tl.fromTo("#gr{i}",{{opacity:0,y:40}},{{opacity:1,y:0,duration:.3,ease:"power3.out"}},{t + .05:.2f});')
            for k, (_, v) in enumerate(barres):
                d0 = t + .25 + .18 * k
                js += [f'tl.fromTo("#gb{i}_{k}",{{scaleX:0}},{{scaleX:{v / mx:.3f},duration:.7,ease:"power3.out"}},{d0:.2f});',
                       f'(function(){{const o={{v:0}},e=document.getElementById("gv{i}_{k}");tl.to(o,{{v:{v},duration:.7,ease:"power3.out",'
                       f'onUpdate:()=>{{e.textContent=(Math.round(o.v*10)/10).toLocaleString("fr-FR")+"{u}"}}}},{d0:.2f});}})();']
            js.append(f'tl.to("#gr{i}",{{opacity:0,duration:.25}},{max(t + 1.5, fin - .25):.2f});')
        if p.get("_tampon_t") is not None:
            tc = f' style="color:{couleur_mot(p.get("_fond_rgb"), _base(v))}"' if style == "viral" else ""
            corps.append(f'<div class="tampon" id="p{i}"{tc}>{_e(p["tampon"]["texte"])}</div>')
            tt = p["_tampon_t"]
            js += [f'tl.fromTo("#p{i}",{{opacity:0,scale:2}},{{opacity:1,scale:1,duration:.18,ease:"power4.in"}},{tt:.2f});',
                   f'tl.to("#p{i}",{{opacity:0,duration:.2}},{min(max(tt + .5, fin - .2), tt + 1.6):.2f});']
    # sous-titres mot à mot, par groupes de 1 à 3 mots
    groupes, cur = [], []
    for i, m in enumerate(mots):
        if not m["w"].strip(".,!?;:…«»\"'- "):          # ponctuation seule (« : ») : jamais de boîte vide
            if cur and m["w"].strip() and m["w"].strip()[-1] in ".!?;:…": groupes.append(cur); cur = []
            continue
        cur.append(i)
        if m["w"][-1] in ".,!?;:…" or len(cur) == st.get("mots_max", 3): groupes.append(cur); cur = []
    if cur: groupes.append(cur)
    net = st.get("mot_a_mot", True) is False
    DOUX = {"et", "mais", "sauf", "puis", "enfin", "alors", "bref", "que", "qui", "le", "la", "les", "un", "une", "de", "du",
            "des", "à", "au", "en", "il", "elle", "on", "ce", "cette", "son", "sa", "ses", "avec", "pour", "par"}
    serif_avant = False
    base = _base(v)
    for g, idx in enumerate(groupes):
        spans = "".join(f'<span class="{"cle" if _n(mots[i]["w"]) in cles else ""}" id="w{i}">{_e(mots[i]["w"].strip(".,!?;:…«»"))}</span>' for i in idx)
        a = mots[idx[0]]["s"]; b = mots[groupes[g + 1][0]]["s"] if g + 1 < len(groupes) else duree
        b = min(b, mots[idx[-1]]["e"] + 0.6)        # pendant une pause (le clip respire), plus de sous-titre figé
        if net:
            # un seul look : la boîte sombre ; mots forts en couleur ; petits mots en serif (jamais deux fois de suite)
            classe = "cle" if any(_n(mots[i]["w"]) in cles for i in idx) else ""
            if not classe and not serif_avant and all(_n(mots[i]["w"]) in DOUX for i in idx) and len(idx) <= 2:
                classe = "serif"
            serif_avant = classe == "serif"
            # 04/12 : hauteur choisie par plan sur le fond sans texte (ne cache ni visage ni sujet ; milieu par défaut)
            y = next((q.get("_y") for q in plans if q.get("_debut", 0) <= a < q.get("_fin", 0)), None) or 960
            if any(q.get("type") == "score" and q.get("_debut", 0) <= a < q.get("_fin", 0) for q in plans):
                y = max(y, 1250)                     # 05/12 (Yamal) : sous le tableau de score, jamais dedans (texte-sur-texte)
            y = y_3d(plans, a) or y                 # 10/12 : pendant un plan 3D, la hauteur libre de ce modèle
            k = next((q.get("_echelle") for q in plans if q.get("_debut", 0) <= a < q.get("_fin", 0)), None)
            pos = ";".join(x for x in (f"top:{y}px" if y != 960 else "", f"transform:translateY(-50%) scale({k})" if k else "") if x)
            pos = f' style="{pos}"' if pos else ""
            coul = ""
            if classe == "cle" and style == "viral":
                fr = next((q.get("_fond_rgb") for q in plans if q.get("_debut", 0) <= a < q.get("_fin", 0)), None)
                coul = f' style="color:{couleur_mot(fr, base)}"'
            corps.append(f'<div class="sous {classe}" id="g{g}"{pos}><span class="boite"{coul}>{spans}</span></div>')
            b = min(b, b - 0.066) if g + 1 < len(groupes) else b       # le suivant arrive 2 images en avance : jamais 2 boîtes à la fois
            js.append(f'tl.set("#g{g}",{{opacity:1}},{max(0, a - 0.066):.2f}).set("#g{g}",{{opacity:0}},{b:.2f});')   # changement sec, 2 images en avance
            continue
        corps.append(f'<div class="sous" id="g{g}">{spans}</div>')
        js.append(f'tl.set("#g{g}",{{opacity:1}},{a:.2f}).set("#g{g}",{{opacity:0}},{b:.2f});')
        for i in idx:
            js.append(f'tl.fromTo("#w{i}",{{scale:.6,opacity:0}},{{scale:1,opacity:1,duration:.12,ease:"back.out(3)"}},{mots[i]["s"]:.2f});')
    js.append('window.__timelines=window.__timelines||{};window.__timelines["root"]=tl;')
    return ("<!doctype html><html><head><meta charset=\"utf-8\"><style>"
            "@font-face{font-family:Noir;src:url(Noir.otf)}@font-face{font-family:Mono;src:url(Mono.ttf)}"
            "@font-face{font-family:Anton;src:url(Anton.woff2)}@font-face{font-family:Mont;src:url(Mont.ttf)}@font-face{font-family:Abril;src:url(Abril.ttf)}"
            "html,body{margin:0;background:#000}#root{position:relative;width:1080px;height:1920px;overflow:hidden;background:#000}"
            "#fond{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}"
            ".petit{font:34px Mono,monospace;color:#39f5ff;letter-spacing:.2em;margin-bottom:14px}" + OUTILS_CSS + _css_portraits() + st["css"] + "</style></head><body>"
            '<div id="root" data-composition-id="root" data-width="1080" data-height="1920" data-fps="30">'
            f'<video id="fond" class="clip" src="fond.mp4" data-start="0" data-duration="{duree:.2f}" data-has-audio="true"></video>'
            + st["fixe"].format(marque=_e(marque.upper()), etiquette=_e(etiquette)) + "".join(corps)
            + '</div><script src="gsap.min.js"></script>' + ('<script src="SplitText.min.js"></script>' if st.get("split") else "") + '<script>' + "\n".join(js) + "</script></body></html>")


def outil():
    """Le dossier où hyperframes et gsap sont installés (npm), sinon None."""
    for d in [os.environ.get("SQUABOT_HYPERFRAMES"), str(ICI.parent / "habillage"), "/tmp/hf"]:
        if d and ((Path(d) / "node_modules/.bin/kinetograph").exists() or (Path(d) / "node_modules/.bin/hyperframes").exists()):
            return Path(d)
    return None


def y_3d(plans, a):
    """Hauteur imposée au sous-titre qui commence à l'instant `a` s'il tombe pendant un plan 3D, sinon None."""
    return next((y for q in plans for d, f, y in q.get("_y3d") or [] if d - 0.05 <= a < f), None)


def rendre(v, mots, plans, fond_mp4, dossier, style="jeu", marque="", sources=None, polices=None):
    outils = outil()
    if outils is None: raise RuntimeError("hyperframes absent (npm ci dans habillage/)")
    dossier = Path(dossier).resolve()          # hyperframes tourne depuis son propre dossier : chemins absolus
    projet = dossier / "habillage"
    if projet.exists(): shutil.rmtree(projet)
    projet.mkdir(parents=True)
    shutil.copy(fond_mp4, projet / "fond.mp4")
    shutil.copy(outils / "node_modules/gsap/dist/gsap.min.js", projet / "gsap.min.js")
    shutil.copy(outils / "node_modules/gsap/dist/SplitText.min.js", projet / "SplitText.min.js")
    shutil.copy(outils / "node_modules/@fontsource/anton/files/anton-latin-400-normal.woff2", projet / "Anton.woff2")
    shutil.copy(ICI / "polices/InterDisplay-Black.otf", projet / "Noir.otf")
    shutil.copy(ICI / "polices/JetBrainsMono-Bold.ttf", projet / "Mono.ttf")
    shutil.copy(ICI / "polices/Montserrat-ExtraBold.ttf", projet / "Mont.ttf")
    shutil.copy(ICI / "polices/AbrilFatface-Regular.ttf", projet / "Abril.ttf")
    # 04/12 (créateur : « polices de 2016 ») : police par chaîne. Le texte remplace Mont et Noir, le titre remplace Anton
    # (le navigateur reconnaît le woff2 par son contenu, quel que soit le nom du fichier).
    for role, noms in (("texte", ("Mont.ttf", "Noir.otf")), ("titre", ("Anton.woff2",))):
        p = (polices or {}).get(role)
        if p and (ICI / "polices" / p).exists():
            for n in noms: shutil.copy(ICI / "polices" / p, projet / n)
    duree = _duree(fond_mp4)
    (projet / "index.html").write_text(composition(v, mots, plans, duree, style, marque, sources=sources))
    sortie = dossier / "video.mp4"
    # Kinetograph (MIT, sans navigateur, ~1,6× plus rapide ici), sinon HyperFrames en secours
    kino = outils / "node_modules/.bin/kinetograph"
    erreurs = ""
    if kino.exists():
        r = subprocess.run([str(kino), "render", str(projet / "index.html"), "-o", str(sortie), "--crf", "16",
                            "--concurrency", str(min(4, os.cpu_count() or 2)), "--x264-preset", "medium"],
                           capture_output=True, text=True, cwd=outils)
        if r.returncode != 0 or not sortie.exists():
            erreurs = f"kinetograph (code {r.returncode}) : " + ((r.stdout or "") + (r.stderr or ""))[-1200:]
            print("  " + erreurs + " → HyperFrames", flush=True)
    if not sortie.exists() and (outils / "node_modules/.bin/hyperframes").exists():
        r = subprocess.run([str(outils / "node_modules/.bin/hyperframes"), "render", str(projet), "-o", str(sortie), "-q", "standard"],
                           capture_output=True, text=True, cwd=outils)
        if r.returncode != 0: erreurs += f"\nHyperFrames (code {r.returncode}) : " + ((r.stdout or "") + (r.stderr or ""))[-1200:]
    if not sortie.exists():
        raise RuntimeError("rendu de l'habillage : " + erreurs)
    shutil.rmtree(projet, ignore_errors=True)        # copie du fond (lourde) : inutile dans le dépôt
    return sortie


def _duree(mp4):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)], capture_output=True, text=True)
    return float(r.stdout.strip())
