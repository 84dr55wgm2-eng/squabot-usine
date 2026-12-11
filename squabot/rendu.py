"""Rendu image par image d'une vidéo décrite par ses plans. Chaque image ne dépend que de t."""
import os
import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from . import images

W, H, FPS = 1080, 1920, 30
POL = Path(__file__).parent / "polices"
_cache_polices = {}
FICHIERS = {"noir": "InterDisplay-Black.otf", "serif": "Caladea-Bold.ttf", "mono": "JetBrainsMono-Bold.ttf"}


def police(nom, taille):
    fichier = FICHIERS[nom]
    k = (fichier, int(taille))
    if k not in _cache_polices:
        _cache_polices[k] = ImageFont.truetype(str(POL / fichier), max(8, int(taille)))
    return _cache_polices[k]


def hexa(c): c = c.lstrip("#"); return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
def ease(x): x = min(1, max(0, x)); return 1 - (1 - x) ** 3
def rebond(x): x = min(1, max(0, x)); c = 1.9; return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def texte(d, xy, s, f, couleur, contour=0, ancre="mm"):
    d.text(xy, s, font=f, fill=couleur, anchor=ancre, stroke_width=contour, stroke_fill=(0, 0, 0))


def ajuste(s, nom, taille, largeur=940):
    while police(nom, taille).getlength(s) > largeur and taille > 30: taille -= 4
    return police(nom, taille)


def _sources(p):
    """Les médias que montre un plan (liens des clips ou des images), pour savoir si deux plans se suivent dans le même clip."""
    return {str(v.get("x") or v.get("url") or v.get("image") or "") for v in (p.get("visuels") or []) if isinstance(v, dict)} - {""}


TRANSITION_TOUS_LES = 4      # 71 Shorts viraux mesurés (11/12) : la coupe sèche est la règle, l'effet de passage l'exception


def coupes_seches(plans, pas=TRANSITION_TOUS_LES):
    """11/12 (créateur : « des glissés partout, on est en 2016 ») : sur 71 Shorts viraux relevés, presque toutes les
    coupes sont SÈCHES ; la vie vient de ce qui se passe DANS le plan (zoom, secousse, bruitage). Un effet de passage
    tiré au sort ne reste donc qu'une fois sur `pas` ; une transition demandée à la main est toujours gardée.
    → nombre de transitions remplacées par une coupe franche."""
    n, k = 0, 0
    for q in plans[1:]:
        if q.get("transition") or q.get("_transition") in (None, "coupe"): continue
        k += 1
        if k % pas: q["_transition"] = "coupe"; n += 1
    return n


def meme_source(plans):
    """11/12 (créateur, ratons laveurs : « des coupes horizontales qui ne servent à rien, ça dessert le clip ») : entre deux
    plans tirés du MÊME clip, on glissait ou on zoomait comme si l'image changeait — un effet sur rien. Une transition ne
    se pose plus que lorsque le média change vraiment ; dans un même clip, c'est une coupe franche. → nombre retiré."""
    n = 0
    for a, b in zip(plans, plans[1:]):
        if b.get("transition"): continue                    # demandée à la main : on la garde
        sa, sb = _sources(a), _sources(b)
        if sa and sa == sb and b.get("_transition") != "coupe": b["_transition"] = "coupe"; n += 1
    return n


class Rendu:
    def __init__(self, video, mots, assets, theme, duree, clips=None, nu=False):
        self.clips, self.lecteurs = clips or {}, {}
        self.nu = nu        # image sans aucun texte : l'habillage (HTML) est posé par-dessus ensuite
        self.v, self.mots, self.assets, self.duree = video, mots, assets, duree
        c = theme["style_visuel"]["couleurs"]
        p = (theme["style_visuel"].get("polices") or {}).get("texte")      # 04/12 : police de la chaîne (fini 2016)
        FICHIERS["noir"] = p if p and (POL / p).exists() else "InterDisplay-Black.otf"
        self.FOND, self.PAPIER, self.ACCENT, self.OR = (hexa(c[k]) for k in ("fond", "papier", "accent", "or"))
        self.ENCRE = (30, 24, 20)
        self.plans = video["_plans"]                      # plans résolus : debut, fin, index des mots
        self.impacts = [p["_tampon_t"] for p in self.plans if p.get("_tampon_t") is not None]
        self.rng = np.random.default_rng(1)
        self.flous = {}
        self.theme = theme
        self.habillage = self._habillage(video)
        tr = self.habillage["transitions"]       # 07/12 : la sorte de chaque passage est connue du mixage (bruitage assorti)
        for i, q in enumerate(self.plans[1:], 1): q["_transition"] = q.get("transition", tr[i % len(tr)])
        meme_source(self.plans)
        coupes_seches(self.plans)
        g = [Image.fromarray(self.rng.normal(128, 18, (H // 2, W // 2)).clip(0, 255).astype("uint8")).resize((W, H)) for _ in range(6)]
        self.grain = [Image.merge("RGB", (x, x, x)) for x in g]
        yy, xx = np.mgrid[0:H, 0:W]
        v = 1 - 0.55 * (((xx - W / 2) / (W * 0.75)) ** 2 + ((yy - H / 2) / (H * 0.7)) ** 2)
        self.vignette = Image.fromarray((v.clip(0.25, 1) * 255).astype("uint8"))
        self._sous_titres()
        # 11/12 (créateur : « montage bloqué en 2016 ») : la vie vient de l'intérieur du plan (leçon geste-dans-le-plan)
        self.gestes, self.foyers = [], {}
        self.suiveurs, self.veilleurs, self.compte = {}, {}, video.get("compte")
        if video.get("gestes", True) is not False and os.environ.get("SQUABOT_GESTES") != "0":
            try:
                from . import gestes
                self.gestes = gestes.decider(self.plans, self.mots, self.cles, duree, self.clips,
                                             gestes.par_minute(video.get("compte")))
                if self.gestes:
                    from collections import Counter
                    print("  gestes dans le plan :", dict(Counter(x["type"] for x in self.gestes)), flush=True)
            except Exception as e: print("  gestes :", str(e)[:120], flush=True)

    # ---------- habillage propre à chaque vidéo (évite l'effet « même moule ») ----------
    def _habillage(self, v):
        """Tiré au sort à partir de l'identifiant de la vidéo (reproductible) ; `habillage` dans video.json l'emporte."""
        import hashlib
        r = np.random.default_rng(int(hashlib.md5(str(v.get("id", "")).encode()).hexdigest()[:8], 16))
        # 07/12 (créateur : « diversifier les effets, une boîte par chaîne ») : la chaîne choisit sa boîte de transitions
        tr = list((getattr(self, "theme", None) or {}).get("transitions") or self.TRANSITIONS); r.shuffle(tr)
        h = {"sous_titres_y": int(r.choice([1340, 1440, 1520])), "sous_titres_taille": float(r.choice([0.9, 1.0, 1.08])),
             "sous_titres_style": "contour", "mot_cle": "or",          # 04/12 : blanc + contour, mot fort jaune pur (Shorts viraux)
             "transitions": tr, "grain": float(r.choice([0.04, 0.06, 0.08]))}
        h.update(v.get("habillage") or {})
        return h

    # ---------- éléments ----------
    def tampon(self, im, mot, t0, t, xy, taille=150, angle=-10):
        if t < t0: return
        k = ease((t - t0) / 0.18); sc = 1.8 - 0.8 * k
        f = ajuste(mot, "noir", taille, 820)
        tw, th = int(f.getlength(mot)) + 80, f.size + 70
        lay = Image.new("RGBA", (tw, th), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        d.text((tw / 2, th / 2 + 4), mot, font=f, fill=(255, 229, 0, 255), anchor="mm", stroke_width=9, stroke_fill=(0, 0, 0, 255))
        a = np.array(lay)                    # 04/12 : plus de cadre rouge « tampon » usé, mot jaune contour noir (style viral)
        lay = Image.fromarray(a).rotate(angle, expand=True, resample=Image.BICUBIC)
        lay = lay.resize((max(1, int(lay.width * sc)), max(1, int(lay.height * sc))), Image.BILINEAR)
        lay.putalpha(lay.split()[3].point(lambda v: int(v * min(1, k * 1.4))))
        im.paste(lay, (int(xy[0] - lay.width / 2), int(xy[1] - lay.height / 2)), lay)

    def fiche(self, lignes, visibles, l=900, h=540, marge_droite=0):
        c = Image.new("RGB", (l, h), self.PAPIER)
        n = np.array(c).astype(np.float32); n *= 0.92 + 0.08 * np.random.default_rng(5).random((h, l, 1))
        c = Image.fromarray(n.astype("uint8")); d = ImageDraw.Draw(c)
        d.rectangle((0, 0, l - 1, h - 1), outline=(150, 135, 110), width=4)
        d.line((40, 120, l - 40, 120), fill=self.ACCENT, width=3)
        y = 50
        for i, (s, taille) in enumerate(lignes):
            d.text((44, y), s[:visibles[i]], font=ajuste(s, "mono", taille, l - 90 - (marge_droite if i else 0)), fill=self.ENCRE)
            y += taille + (70 if i == 0 else 28)
        return c

    def sous_plan(self, p, t):
        for sp in p.get("_sous", []):
            if sp["debut"] <= t < sp["fin"]: return sp
        return p["_sous"][-1] if p.get("_sous") else None

    def image_clip(self, cle, dt):
        """Image de la vidéo réelle à dt secondes du début du plan (lecture en avant, réouverture si on recule)."""
        import cv2
        n = max(0, int(dt * FPS))
        lec = self.lecteurs.get(cle)
        if lec is None or n < lec[1] - 1:
            if lec: lec[0].release()
            lec = self.lecteurs[cle] = [cv2.VideoCapture(self.clips[cle][0]), 0, None]
        cap = lec[0]
        while lec[1] <= n:
            ok, fr = cap.read()
            if not ok: break
            lec[2] = fr; lec[1] += 1
        if lec[2] is None: return self.assets[cle][0]
        return cv2.cvtColor(lec[2], cv2.COLOR_BGR2RGB)

    def fond_image(self, im, p, t):
        """Visuel du sous-plan en cours, caméra 2.5D, ambiance. Renvoie False s'il n'y a rien à montrer."""
        sp = self.sous_plan(p, t)
        if sp is not None and sp["cle"] in self.clips:      # vraie vidéo : lue telle quelle, source affichée
            # chaque clip démarre à son propre passage choisi : temps compté depuis le début du SOUS-plan
            fr = self.image_clip(sp["cle"], t - sp["debut"] + sp.get("decalage", 0))
            if self.gestes:
                from . import gestes
                e, dx, dy = gestes.etat(self.gestes, t)
                if e != 1.0 or dx or dy:
                    ge = next(x for x in self.gestes if x["t"] <= t < x["fin"])
                    if ge["t"] not in self.foyers: self.foyers[ge["t"]] = gestes.foyer(fr)     # le sujet, vu une fois au début du geste
                    fr = gestes.appliquer(fr, e, dx, dy, self.foyers[ge["t"]])
            fr = self.silhouette(fr, p, t)
            im.paste(Image.fromarray(fr))
            self.clip_vu = True       # vraie vidéo : ni vignette ni grain par-dessus
            return True     # 01/12 : plus de badge « @compte sur X » à l'image (la source est dans la description)
            d = ImageDraw.Draw(im); f = police("noir", 40); s = self.clips[sp["cle"]][1]; s += " sur X" if s.startswith("@") else ""
            x1 = 60 + f.getlength(s) + 44
            d.rounded_rectangle((60, 120, x1, 186), radius=33, fill=(0, 0, 0))
            texte(d, (82, 153), s, f, (255, 255, 255), 0, ancre="lm")
            return True
        if sp is None or sp["cle"] not in self.assets:
            return self.fond_flou(im, p, t)
        img, dep, fx, fy = self.assets[sp["cle"]]
        prog = (t - sp["debut"]) / max(0.01, sp["fin"] - sp["debut"])
        if sp["zoom"] > 1: fr = images.camera(img, dep, prog, sp["camera"], fy, fx, sp["zoom"])
        else: fr = images.camera(img, dep, prog, sp["camera"], sp["focus"])
        im.paste(Image.fromarray(images.ambiance(fr, t, poussiere=p.get("poussiere", 1.0))))
        return True

    def silhouette(self, fr, p, t):
        """11/12 : pendant la flèche, le sujet désigné s'illumine selon SA forme et la lueur le suit (silhouette.py)."""
        fl = p.get("fleche")
        if not isinstance(fl, dict) or os.environ.get("SQUABOT_SILHOUETTE", "1") == "0": return fr
        t0 = p["_debut"] + 0.1 + float(fl.get("retard", 0)); t1 = max(t0 + 0.5, p["_fin"] - 0.2)
        if not t0 <= t <= t1: return fr
        from . import silhouette, inspecteur
        cle = p.get("_id", id(p))
        if cle not in self.suiveurs:
            c = fl.get("_cadre") or (float(fl.get("x", .5)), float(fl.get("y", .45)), 0.3, 0.22)
            self.suiveurs[cle] = silhouette.Suiveur(c[:4])
        m = self.suiveurs[cle].suivant(fr)
        if cle not in self.veilleurs: self.veilleurs[cle] = inspecteur.Veilleur()
        tenue, _ = self.veilleurs[cle].juger(m, fr)          # contrôleur indépendant : un masque en défaut n'est pas montré
        if m is None or tenue <= 0.01: return fr
        if not fl.get("_silhouette"):            # l'habillage le sait : plus d'ellipse, et la flèche se pose au bord de la forme
            x1, y1, x2, y2 = silhouette.boite_de(m, 0)
            fl["_silhouette"] = True; fl["x"], fl["y"] = (x1 + x2) / 2, (y1 + y2) / 2
            fl["_cadre"] = (fl["x"], fl["y"], x2 - x1, y2 - y1)
        force = min(1.0, (t - t0) / 0.3, (t1 - t) / 0.2 + 0.05)
        m = silhouette.affiner(fr, m)          # bords fins : le trait épouse le vrai contour du sujet
        return silhouette.eclairer(fr, m, silhouette.couleur_chaine(self.compte), force * tenue)

    def fond_flou(self, im, p, t, sombre=150):
        """Fond des plans de texte : un visuel de l'histoire, flou, assombri, qui dérive lentement. Jamais un aplat."""
        sp = self.sous_plan(p, t)
        if sp is not None and sp.get("cle") in self.clips:       # la vidéo continue derrière le carton (jamais figée)
            self.fond_image(im, p, t)
            im.paste(Image.new("RGB", (W, H), (0, 0, 0)), (0, 0), Image.new("L", (W, H), min(sombre, 95)))
            return True
        cle = p.get("_fond")
        if cle is None or cle not in self.assets:
            im.paste(Image.new("RGB", (W, H), self.FOND)); return False
        if cle not in self.flous:
            img, dep = self.assets[cle][:2]
            import cv2
            self.flous[cle] = (img, dep)        # 01/12 (créateur) : plus de flou, l'image nette juste assombrie
        img, dep = self.flous[cle]
        prog = (t - p["_debut"]) / max(0.01, p["_fin"] - p["_debut"])
        fr = images.ambiance(images.camera(img, dep, prog, "avance"), t, poussiere=1.4, vacillement=0.06)
        im.paste(Image.fromarray(fr))
        im.paste(Image.new("RGB", (W, H), (0, 0, 0)), (0, 0), Image.new("L", (W, H), min(sombre, 95)))
        return True

    def texte_anime(self, d, p, t, y=300):      # 02/12 (créateur) : plus haut et plus petit, l'image reste dégagée
        """Les mots arrivent un par un : ils tombent légèrement et se posent (rebond), avec un trait qui se trace."""
        mots = p["texte"].split(); t0 = p["_debut"] + 0.08
        f = ajuste(p["texte"], "noir", 112, 860)
        largeurs = [f.getlength(m + " ") for m in mots]; total = sum(largeurs) - f.getlength(" ")
        x = W / 2 - total / 2
        for i, m in enumerate(mots):
            k = (t - t0 - i * 0.09) / 0.32
            if k <= 0: x += largeurs[i]; continue
            dy = (1 - rebond(k)) * -60
            d.text((x, y + dy), m, font=f, fill=self.OR, anchor="lm", stroke_width=8, stroke_fill=(0, 0, 0))
            x += largeurs[i]
        k = ease((t - t0 - len(mots) * 0.09) / 0.4)
        if k > 0: d.line((W / 2 - total / 2, y + f.size * 0.62, W / 2 - total / 2 + total * k, y + f.size * 0.62), fill=self.ACCENT, width=7)

    # ---------- plans ----------
    def plan(self, p, t, im):
        d = ImageDraw.Draw(im); typ = p["type"]; t0 = p["_debut"]
        if self.nu:                          # titres, fiches, compteurs et textes : dessinés par l'habillage
            self.fond_image(im, p, t); return
        if typ in ("illustration", "photo") or typ == "titre" and not p.get("grand"):    # titre sans texte : simple image
            self.fond_image(im, p, t)
        elif typ == "titre":
            self.fond_flou(im, p, t, 115)
            k = ease((t - t0 - 0.05) / 0.35); d = ImageDraw.Draw(im)
            if p.get("petit"): texte(d, (W / 2, 700), p["petit"].upper(), police("noir", 44), self.PAPIER, 4)
            texte(d, (W / 2, 900), p["grand"].upper(), ajuste(p["grand"].upper(), "noir", 150, 960), self.PAPIER, 6)   # 04/12 : plus de serif ni de barre rouge
        elif typ == "fiche":
            self.fond_flou(im, p, t, 105)
            lignes = [(s, 40 if i == 0 else (62 if i == 1 else 44)) for i, s in enumerate(p["lignes"])]
            n = int(max(0, t - t0 - 0.2) * 34); vis = []
            for s, _ in lignes: vis.append(max(0, min(len(s), n))); n -= len(s)
            k = ease((t - t0) / 0.4)
            c = self.fiche(lignes, vis, marge_droite=320 if p.get("_cles") else 0).convert("RGBA")
            if p.get("_cles"):                       # photo d'identité épinglée sur la fiche
                img = self.assets[p["_cles"][0]][0]
                hh, ww = img.shape[:2]; cw = int(min(ww, hh * 0.78)); x0 = (ww - cw) // 2
                ph = Image.fromarray(img[int(hh * 0.05):int(hh * 0.05) + int(cw / 0.78), x0:x0 + cw]).resize((250, 320))
                cadre = Image.new("RGB", (270, 340), (245, 242, 235)); cadre.paste(ph, (10, 10))
                c.paste(cadre.rotate(4, expand=True, fillcolor=self.PAPIER), (c.width - 300, 150))
            c = c.rotate(-3 + 3 * (1 - k), expand=True, resample=Image.BICUBIC)
            im.paste(c, (int(W / 2 - c.width / 2), int(470 + 300 * (1 - k))), c)
        elif typ == "compteur":
            self.fond_flou(im, p, t, 115)
            d = ImageDraw.Draw(im)
            k = ease((t - t0 - 0.2) / max(0.5, (p["_fin"] - t0) * 0.6))
            val = p.get("de", 0) + (p["a_valeur"] - p.get("de", 0)) * k
            s = f"{p.get('prefixe', '')}{int(round(val)):,}".replace(",", " ") + f" {p.get('unite', '')}".rstrip()
            texte(d, (W / 2, 700), s, ajuste(s, "noir", 300), self.PAPIER)
            if p.get("legende") and k > 0.5: texte(d, (W / 2, 930), p["legende"], ajuste(p["legende"], "mono", 50), self.OR)
        elif typ == "score":
            self.score(im, p, t)
        # surimpressions communes
        d = ImageDraw.Draw(im)
        if p.get("texte"):
            self.texte_anime(d, p, t)
        if p.get("sous_texte"):
            texte(d, (W / 2, 560), p["sous_texte"], ajuste(p["sous_texte"], "mono", 52), self.PAPIER, 4)
        if p.get("_tampon_t") is not None:
            self.tampon(im, p["tampon"]["texte"].upper(), p["_tampon_t"], t, (W / 2, 1150), 160, p["tampon"].get("angle", -10))
        self.badge(im, p, t)
        self.graphique(im, p, t)
        self.vo(d, p, t)

    def vo(self, d, p, t):
        """08/12 (créateur, Twitch : « les anciens clips sur MTV, la voix anglaise en dessous, la francophone par-dessus ») :
        passage VO — la réplique étrangère traduite, en boîte jaune au-dessus des sous-titres, le temps du plan."""
        tr = p.get("vo")
        if isinstance(tr, dict): tr = tr.get("traduction") or tr.get("texte")
        if not tr: return
        dt = t - p["_debut"]
        if dt < 0.05: return
        txt = "« " + str(tr).strip(" «»\"") + " »"
        f = ajuste(txt, "noir", 56)
        y = self.habillage["sous_titres_y"] - 230
        x0, y0, x1, y1 = d.textbbox((W / 2, y), txt, font=f, anchor="mm")
        d.rounded_rectangle((x0 - 30, y0 - 20, x1 + 30, y1 + 20), radius=18, fill=(255, 214, 0))
        d.rounded_rectangle((x0 - 30, y0 - 62, x0 + 70, y0 - 22), radius=10, fill=(0, 0, 0))
        texte(d, (x0 + 20, y0 - 42), "VO", ajuste("VO", "noir", 30), (255, 214, 0), 0)
        texte(d, (W / 2, y), txt, f, (0, 0, 0), 0)

    # ---------- boîte à outils (règle 8) : mêmes badges et graphiques que l'habillage HTML ----------
    def badge(self, im, p, t):
        """Logo de marque, drapeau ou émoji (outils.badge) : carte qui rebondit en haut à droite, 2,6 s."""
        dt = t - p["_debut"] - 0.05
        if not p.get("badge") or dt < 0 or dt > 2.6: return
        if not hasattr(self, "_badges"): self._badges = {}
        cle = str(p["badge"])
        if cle not in self._badges:
            self._badges[cle] = None
            try:
                import cairosvg, io
                from . import outils
                b = outils.badge(p["badge"])
                if b:
                    svg = Path(b["svg"]).read_text()
                    sombre = b["mono"] and sum(hexa(b["fond"])) / 3 < 60
                    if b["mono"]: svg = svg.replace("<svg ", f'<svg fill="{b["fond"] if sombre else "#fff"}" ', 1)
                    ic = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=170 if b["mono"] else 220))).convert("RGBA")
                    if b["mono"]:
                        carte = Image.new("RGBA", (250, 250), (0, 0, 0, 0))
                        ImageDraw.Draw(carte).rounded_rectangle((0, 0, 249, 249), 46, fill=(255, 255, 255) if sombre else hexa(b["fond"]))
                        carte.alpha_composite(ic, ((250 - ic.width) // 2, (250 - ic.height) // 2)); ic = carte
                    self._badges[cle] = ic
            except Exception as e: print("  badge :", e, flush=True)
        ic = self._badges[cle]
        if ic is None: return
        k = rebond(dt / 0.35) if dt < 0.35 else 1
        z = max(0.05, 0.3 + 0.7 * k)
        x = ic.resize((int(ic.width * z), int(ic.height * z)))
        a = 1 - ease((dt - 2.4) / 0.2) if dt > 2.4 else 1
        if a < 1: x.putalpha(x.getchannel("A").point(lambda v: int(v * a)))
        y = 360 - (14 * abs(math.sin(dt * 5.2)) if dt > 0.4 else 0)
        im.paste(x, (int(W - 200 - x.width / 2), int(y - x.height / 2)), x)

    def graphique(self, im, p, t):
        """Barres animées avec compteur (chiffres VRAIS du script seulement), au milieu de l'écran."""
        g = p.get("graphique")
        if not isinstance(g, dict) or not g.get("barres"): return
        barres = [(str(x[0]), float(x[1])) for x in g["barres"][:5] if isinstance(x, (list, tuple)) and len(x) >= 2]
        if not barres: return
        dt = t - p["_debut"]; mx = max(v for _, v in barres) or 1; u = g.get("unite", "")
        a = ease(dt / 0.3)
        voile = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(voile)
        haut = 130 * len(barres) + (100 if g.get("titre") else 0) + 60
        y0 = int(960 - haut / 2 + 40 * (1 - a))
        d.rounded_rectangle((70, y0, W - 70, y0 + haut), 30, fill=(0, 0, 0, int(185 * a)))
        y = y0 + 40
        if g.get("titre"):
            texte(d, (W / 2, y + 30), g["titre"], ajuste(g["titre"], "noir", 64, 880), self.PAPIER); y += 100
        for k, (n, v) in enumerate(barres):
            e = ease((dt - 0.25 - 0.18 * k) / 0.7)
            texte(d, (110, y + 20), n.upper(), ajuste(n.upper(), "mono", 40, 600), self.PAPIER, ancre="lm")
            d.rounded_rectangle((110, y + 50, 110 + max(14, int(640 * v / mx * e)), y + 100), 12, fill=self.ACCENT)
            val = f"{round(v * e, 1):,}".replace(",", " ").replace(".", ",").removesuffix(",0") + u
            texte(d, (W - 110, y + 75), val, police("noir", 54), self.PAPIER, ancre="rm")
            y += 130
        im.paste(voile, (0, 0), voile)

    def score(self, im, p, t):
        """Tableau de score posé sur la vidéo qui continue derrière (créateur, 02/12 : « on veut voir le score »).
        Le bandeau glisse, les chiffres défilent jusqu'au score, le vainqueur s'allume."""
        self.fond_flou(im, p, t, 70)
        t0 = p["_debut"]; k = ease((t - t0) / 0.35); kc = ease((t - t0 - 0.3) / 0.7)
        eq = [str(e).upper() for e in (p.get("equipes") or ["", ""])][:2] + ["", ""]
        sc = [int(x) for x in (p.get("score") or [0, 0])][:2] + [0, 0]
        l, h = 980, 420; y = int(560 + (1 - k) * -700)
        carte = Image.new("RGBA", (l, h), (0, 0, 0, 0)); d = ImageDraw.Draw(carte)
        d.rounded_rectangle((0, 0, l, h), radius=44, fill=(12, 12, 18, 235), outline=self.OR, width=6)
        if p.get("legende"):
            texte(d, (l / 2, 58), str(p["legende"]).upper(), ajuste(str(p["legende"]).upper(), "mono", 46, l - 80), self.OR)
        gagnant = 0 if sc[0] > sc[1] else (1 if sc[1] > sc[0] else -1)
        for j, cx in enumerate((l * 0.27, l * 0.73)):
            val = str(int(round(sc[j] * kc)))
            coul = self.PAPIER if gagnant in (-1, j) or kc < 1 else (150, 150, 160)
            texte(d, (cx, 215), val, police("noir", 200), self.OR if gagnant == j and kc >= 1 else coul, 6)
            texte(d, (cx, 360), eq[j], ajuste(eq[j], "noir", 54, l * 0.44), coul, 4)
        texte(d, (l / 2, 215), "-", police("noir", 140), self.PAPIER, 4)
        im.paste(carte, (W // 2 - l // 2, y), carte)

    # ---------- sous-titres ----------
    PETITS = {"le", "la", "les", "de", "des", "du", "d'une", "d'un", "ne", "est", "a", "un", "une", "sa", "son", "ses", "ce",
              "en", "à", "au", "aux", "il", "elle", "qui", "et", "dans", "chez", "sous", "sur", "s'en", "c'est", "plus", "pour", "par", "on"}

    def _sous_titres(self):
        self.groupes, cur = [], []
        for i, m in enumerate(self.mots):
            cur.append(i)
            fin = m["w"][-1] in ".,!?;:"
            petit = m["w"].lower() in self.PETITS
            if fin or (not petit and (len(cur) >= 2 or len(m["w"]) > 8)) or len(cur) == 4:
                self.groupes.append(cur); cur = []
        if cur: self.groupes.append(cur)
        self.cles = {x.lower() for x in self.v.get("mots_cles", [])}

    def sous_titre(self, t, d):
        if self.v.get("sous_titres", True) is False: return
        for gi, g in enumerate(self.groupes):
            s = self.mots[g[0]]["s"]; e = self.mots[g[-1]]["e"] + 0.12
            if gi + 1 < len(self.groupes): e = min(max(e, s + 0.3), self.mots[self.groupes[gi + 1][0]]["s"])
            if s <= t < e:
                txt = " ".join(self.mots[i]["w"].strip(".,!?;:«»\"") for i in g if self.mots[i]["s"] <= t + 0.02).upper()
                cle = any(self.mots[i]["w"].strip(".,!?;:«»\"").lower() in self.cles for i in g)
                k = rebond((t - s) / 0.12) if cle else 1
                h = self.habillage; y = h["sous_titres_y"]
                # 04/12 : taille mesurée sur les Shorts viraux (~4 % de la hauteur), plus 96 px
                f = ajuste(txt, "noir", 66 * h["sous_titres_taille"] * (0.85 + 0.15 * k))
                couleur = (self.OR if h["mot_cle"] == "or" else self.ACCENT) if cle else (255, 255, 255)
                if h["sous_titres_style"] == "boite":
                    x0, y0, x1, y1 = d.textbbox((W / 2, y), txt, font=f, anchor="mm")
                    d.rounded_rectangle((x0 - 26, y0 - 18, x1 + 26, y1 + 18), radius=22, fill=(0, 0, 0))
                    texte(d, (W / 2, y), txt, f, couleur, 0)
                else:
                    texte(d, (W / 2, y), txt, f, couleur, 9)

    # ---------- image finale ----------
    TRANSITIONS = ["zoom", "glisse", "flash", "coupe", "brulure", "zoom", "glisse", "coupe"]
    DUREE_TR = 0.32

    def image(self, t):
        im = Image.new("RGB", (W, H), self.FOND)
        idx = 0; self.clip_vu = False
        for i, p in enumerate(self.plans):
            if p["_debut"] <= t < p["_fin"] or p is self.plans[-1] and t >= p["_debut"]:
                idx = i; self.plan(p, t, im); break
        p = self.plans[idx]
        k = (t - p["_debut"]) / self.DUREE_TR
        if idx > 0 and 0 <= k < 1:
            tr = self.habillage["transitions"]
            sorte = p.get("_transition") or p.get("transition", tr[idx % len(tr)])
            if sorte != "coupe":
                avant = Image.new("RGB", (W, H), self.FOND)
                self.plan(self.plans[idx - 1], p["_debut"] - 0.001, avant)
                im = self.transition(sorte, avant, im, k)
        # 01/12 (créateur) : ni vignette ni grain, sur aucune image
        dx = dy = 0
        for s in self.impacts:
            if s <= t <= s + 0.35:
                a = 18 * (1 - (t - s) / 0.35); dx += int(a * math.sin(t * 90)); dy += int(a * math.cos(t * 77))
        if dx or dy: im = im.transform((W, H), Image.AFFINE, (1, 0, -dx, 0, 1, -dy), fillcolor=self.FOND)
        if not self.nu: self.sous_titre(t, ImageDraw.Draw(im))
        return im

    def transition(self, sorte, a, b, k):
        """a : fin du plan précédent, b : début du nouveau, k : 0..1."""
        e = ease(k)
        if sorte == "zoom":          # l'ancien plan grossit et s'efface : on « traverse » l'image
            z = 1 + 0.6 * e
            x0, y0 = int((W * z - W) / 2), int((H * z - H) / 2)
            a2 = a.resize((int(W * z), int(H * z)), Image.BILINEAR).crop((x0, y0, x0 + W, y0 + H))
            return Image.blend(a2, b, min(1, e * 1.3))
        if sorte == "glisse":        # panoramique filé : l'ancien part à gauche, le nouveau arrive
            x = int(W * e); out = Image.new("RGB", (W, H))
            out.paste(a, (-x, 0)); out.paste(b, (W - x, 0))
            return out
        if sorte == "flash":         # éclair blanc
            f = Image.new("RGB", (W, H), (255, 250, 240))
            return Image.blend(f, b, e) if k > 0.15 else Image.blend(a, f, k / 0.15)
        if sorte == "brulure":       # lumière orangée de pellicule qui passe
            m = np.zeros((H, W), np.float32)
            yy, xx = np.ogrid[0:H, 0:W]
            cx = -300 + (W + 600) * e
            m = np.exp(-(((xx - cx) / 420.0) ** 2 + ((yy - H * 0.45) / 900.0) ** 2))
            base = np.array(Image.blend(a, b, e)).astype(np.float32)
            base += m[..., None] * np.array([255, 150, 60]) * 0.9 * math.sin(math.pi * k)
            return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
        if sorte == "whip":          # whip-pan : filé horizontal très flou, l'image change au milieu
            x = int(W * e); out = Image.new("RGB", (W, H))
            out.paste(a, (-x, 0)); out.paste(b, (W - x, 0))
            f = 2 + int(28 * math.sin(math.pi * k))          # flou de bougé : on écrase puis on réétire en largeur
            return out.resize((max(8, W // f), H), Image.BILINEAR).resize((W, H), Image.BILINEAR)
        if sorte == "zoomin":        # punch-in : l'ancien plan fonce vers nous, le nouveau arrive en dézoomant
            if k < 0.5:
                z = 1 + 1.2 * ease(k * 2); src = a
            else:
                z = 1 + 0.5 * (1 - ease((k - 0.5) * 2)); src = b
            x0, y0 = int((W * z - W) / 2), int((H * z - H) / 2)
            return src.resize((int(W * z), int(H * z)), Image.BILINEAR).crop((x0, y0, x0 + W, y0 + H))
        if sorte == "glitch":        # décalage RVB + tranches déplacées, l'image change à mi-chemin
            src = np.array(a if k < 0.5 else b)
            g = np.random.default_rng(int(k * 1000))
            force = math.sin(math.pi * k)
            d = int(40 * force)
            out = src.copy()
            out[..., 0] = np.roll(src[..., 0], d, 1); out[..., 2] = np.roll(src[..., 2], -d, 1)
            for _ in range(int(10 * force)):
                y = int(g.integers(0, H - 60)); h = int(g.integers(12, 90)); dx = int(g.integers(-160, 160) * force)
                out[y:y + h] = np.roll(out[y:y + h], dx, 1)
            return Image.fromarray(out)
        if sorte == "pixel":         # pixelisation qui grossit puis se résout sur le nouveau plan
            src = a if k < 0.5 else b
            n = max(1, int(1 + 60 * math.sin(math.pi * k)))
            return src.resize((max(1, W // n), max(1, H // n)), Image.BILINEAR).resize((W, H), Image.NEAREST)
        return Image.blend(a, b, e)   # fondu

    def planche(self, chemin, pas=1.0):
        ts = list(np.arange(0.5, self.duree, pas))
        vign = [self.image(t).resize((216, 384)) for t in ts]
        p = Image.new("RGB", (216 * 8, 384 * math.ceil(len(vign) / 8)))
        for i, x in enumerate(vign): p.paste(x, ((i % 8) * 216, (i // 8) * 384))
        p.save(chemin, quality=85)
