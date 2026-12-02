"""Vidéos animées en dessins (histoires vraies racontées en dessin animé) : le bot dessine les décors et les personnages,
les détoure, les place au sol dans chaque décor (moteur de scène, scene.py), anime chaque plan, puis la voix, les
sous-titres et la musique sont posés comme pour les autres vidéos.

video.json (« format_visuel »: « anime ») :
  "style": "…" (facultatif), "personnages": {"voleur": {"profil": "description", "face": "description"}},
  "decors": {"galerie": "description"} (ou {"fichier": "data/dessins/…/galerie.jpg"} pour un dessin déjà fait),
  plans : {"a": "…", "type": "illustration", "scene": {"decor": "galerie", "camera": {"zoom": [1, 1.08]},
           "acteurs": [{"id": "gardien", "vue": "assis", "sol": [0.8, 0.55], "bouge": "respire"},
                       {"id": "voleur", "vues": ["profil", "face"], "chemin": [[0.5, 0.05], [0.4, 0.95]],
                        "de": 0.2, "a": 0.9, "bouge": "court"}]}}
  "de"/"a" des acteurs : fractions de la durée du plan (0 = début, 1 = fin), pour suivre la voix.
"""
import hashlib, json, shutil, subprocess
from pathlib import Path
from PIL import Image
from . import config

STYLE = ("full color hand-painted cartoon for 2D animation, clean confident black ink outlines, flat matte gouache colors, "
         "soft warm light, funny storybook illustration, no text, no letters, no signature, no watermark")
PERSO = ("single full-body character, entire figure visible from head to shoes with empty space around, isolated on a "
         "solid flat pure chroma green background (#00FF00), no shadow on the background, no floor, nothing else")
DECOR = "wide empty environment, no people, no characters, clear floor area in the lower half, vertical composition"

_session = []


def _detourer(src, dst):
    """Personnage détouré (rembg, modèle anime) et rogné au plus près."""
    if dst.exists(): return dst
    from rembg import remove, new_session
    if not _session: _session.append(new_session("isnet-anime"))
    o = remove(Image.open(src).convert("RGB"), session=_session[0])
    o.crop(o.getbbox()).save(dst)
    return dst


def _dessin(prompt, sortie, graine):
    from .dessin import dessiner
    for essai in range(3):
        f = dessiner(prompt, sortie, graine + essai)
        if f: return Path(f)
    raise RuntimeError(f"dessin impossible : {sortie.name}")


def preparer(v, dossier):
    """Dessine (ou reprend) décors et personnages dans dossier/anime/. Renvoie ce dossier."""
    a = (Path(dossier) / "anime").resolve(); a.mkdir(exist_ok=True)     # chemins absolus : le rendu tourne ailleurs
    style = v.get("style") or STYLE
    for nom, d in (v.get("decors") or {}).items():
        f = a / f"{nom}.jpg"
        if f.exists(): continue
        if isinstance(d, dict) and d.get("fichier"):
            shutil.copy(config.RACINE / d["fichier"], f); continue
        if isinstance(d, dict) and d.get("commons"):           # vraie œuvre / vrai lieu (Wikimedia Commons, libre)
            from . import images
            src = images.photo_commons(d["commons"], Path(dossier) / "cache")
            if src: shutil.copy(src, f); continue
        _dessin(f"{d}, {DECOR}, {style}", f, int(hashlib.md5(nom.encode()).hexdigest()[:6], 16))
    for nom, vues in (v.get("personnages") or {}).items():
        base = vues.get("base", "")                    # ce qui ne change pas d'une vue à l'autre (même personnage)
        for vue, desc in vues.items():
            if vue == "base": continue
            png = a / f"{nom}_{vue}.png"
            if png.exists(): continue
            if isinstance(desc, dict) and desc.get("fichier"):
                brut = a / f"{nom}_{vue}.jpg"; shutil.copy(config.RACINE / desc["fichier"], brut)
            else:
                brut = _dessin(", ".join(x for x in (base, desc, PERSO, style) if x), a / f"{nom}_{vue}.jpg",
                               int(hashlib.md5(nom.encode()).hexdigest()[:6], 16))    # même graine : même personnage
            _detourer(brut, png)
    return a


def _spec(scene, duree):
    """Scène du video.json → spec du moteur (images, temps en secondes)."""
    s = {"decor": f"{scene['decor']}.jpg", "duree": duree, "camera": scene.get("camera", {"zoom": [1.0, 1.06]}), "acteurs": []}
    for ac in scene.get("acteurs", []):
        q = {k: ac[k] for k in ("id", "sol", "chemin", "hauteur", "bouge") if k in ac}
        vues = ac.get("vues") or [ac.get("vue", "profil")]
        q["images"] = {vu: f"{ac['id']}_{vu}.png" for vu in vues}
        if "de" in ac: q["de"] = round(float(ac["de"]) * duree, 2)
        if "a" in ac: q["a"] = round(float(ac["a"]) * duree, 2)
        s["acteurs"].append(q)
    return s


def rendre(v, plans, dossier, duree, mix):
    """Toutes les scènes sur une seule timeline → fond.mp4 (avec le son mixé), prêt pour l'habillage."""
    from .scene import plan_html
    from .habillage_html import outil
    dossier = Path(dossier).resolve()            # le rendu tourne depuis le dossier des outils : chemins absolus
    a = preparer(v, dossier)
    outils = outil()
    if outils is None: raise RuntimeError("kinetograph/hyperframes absent (npm ci dans habillage/)")
    shutil.copy(outils / "node_modules/gsap/dist/gsap.min.js", a / "gsap.min.js")
    corps, js, dernier = [], [], None
    for i, p in enumerate(plans):
        sc = p.get("scene") or dernier             # un plan sans scène garde la précédente
        if not sc: continue
        dernier = sc
        h, j = plan_html(_spec(sc, p["_fin"] - p["_debut"]), a, f"P{i}", p["_debut"])
        corps.append(h); js.append(j)
    html = ("<!doctype html><html><head><meta charset=\"utf-8\"><style>html,body{margin:0;background:#000}"
            "#root{position:relative;width:1080px;height:1920px;overflow:hidden;background:#000}"
            ".plan{position:absolute;inset:0;opacity:0}.cam{position:absolute;inset:0;transform-origin:50% 60%}</style></head><body>"
            f'<div id="root" data-composition-id="root" data-width="1080" data-height="1920" data-fps="30" data-duration="{duree:.2f}">'
            + "".join(corps) + '</div><script src="gsap.min.js"></script><script>const tl=gsap.timeline({paused:true});'
            + "\n".join(js) + f"tl.set({{}},{{}},{duree:.2f});window.__timelines={{root:tl}};</script></body></html>")
    (a / "index.html").write_text(html)
    muet = Path(dossier) / "anime_muet.mp4"
    r = subprocess.run([str(outils / "node_modules/.bin/kinetograph"), "render", str(a / "index.html"), "-o", str(muet),
                        "--crf", "14", "--concurrency", "4"], capture_output=True, text=True, cwd=outils)
    if r.returncode != 0 or not muet.exists(): raise RuntimeError("rendu animé : " + (r.stdout + r.stderr)[-800:])
    fond = Path(dossier) / "fond.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(muet), "-i", str(mix), "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", str(fond)], check=True)
    muet.unlink(missing_ok=True)
    for x in ("node_modules", "index.html", "gsap.min.js"):     # seuls les dessins restent (cache, pas de rendu à rejouer)
        q = a / x
        if q.is_dir(): shutil.rmtree(q, ignore_errors=True)
        else: q.unlink(missing_ok=True)
    fichiers = {i: str(a / f"{(p.get('scene') or {}).get('decor')}.jpg") for i, p in enumerate(plans)
                if (p.get("scene") or {}).get("decor") and (a / f"{p['scene']['decor']}.jpg").exists()}
    return fond, fichiers
