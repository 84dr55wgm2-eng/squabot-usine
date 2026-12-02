"""Moteur de scène 2.5D : place des personnages dessinés dans un décor en respectant le sol, la perspective et la
profondeur, puis écrit un plan HTML + GSAP (rendu par Kinetograph / HyperFrames).

Une scène se décrit en positions RELATIVES AU SOL, jamais en pixels :
    {"decor": "galerie.jpg", "duree": 2.0, "camera": {"zoom": [1.0, 1.08]},
     "acteurs": [
       {"id": "gardien", "image": "gardien.png", "sol": [0.78, 0.92], "hauteur": 0.95, "bouge": "respire"},
       {"id": "voleur", "images": {"profil": "voleur_course.png", "face": "voleur_face.png"},
        "chemin": [[0.5, 0.02], [0.32, 0.9]], "de": 0.0, "a": 1.8, "bouge": "court"}]}
`sol` = [x, p] : x de 0 (bord gauche de l'écran) à 1 (bord droit) ; p de 0 (horizon, très loin) à 1 (bas de l'image, tout près).
Le moteur calcule : pieds posés au sol, taille selon la distance, ordre devant/derrière (le plus proche passe devant),
sens du regard (retourné quand il va vers la gauche), vue de face quand il vient vers la caméra, ombre au sol
opposée à la lumière. Si un point n'est pas sur le sol, il est ramené au point de sol le plus proche."""
import json
from pathlib import Path
from PIL import Image
from . import decor as dec

W, H = 1080, 1920


_ANALYSES = {}


class Scene:
    def __init__(self, decor, dossier):
        self.dossier = Path(dossier)
        self.src = self.dossier / decor
        cle = str(self.src.resolve())
        if cle not in _ANALYSES: _ANALYSES[cle] = dec.analyser(self.src)      # un décor n'est analysé qu'une fois
        self.a, self.cartes = _ANALYSES[cle]
        dw, dh = self.a["largeur"], self.a["hauteur"]
        self.k = max(W / dw, H / dh)                     # décor en « cover » dans l'écran vertical
        self.ox, self.oy = (W - dw * self.k) / 2, (H - dh * self.k) / 2

    # --- géométrie -------------------------------------------------------------------------------------------
    def pieds(self, x, p):
        """Position relative au sol → pixels du DÉCOR (pieds), ramenés sur le sol si besoin."""
        a = self.a; hz = a["horizon"]
        X = (x * W - self.ox) / self.k                  # x = fraction de l'ÉCRAN (ce que voit le spectateur)
        Y = hz + max(0.0, min(1.0, p)) * (a["hauteur"] - hz)
        if 0.0 <= x <= 1.0 and not dec.sur_le_sol(a, self.cartes, X, Y):     # hors écran : entrée / sortie de champ
            import numpy as np
            ys, xs = np.nonzero(self.cartes["sol"])
            if len(xs):
                i = int(np.argmin((xs - X) ** 2 + (ys - Y) ** 2)); X, Y = float(xs[i]), float(ys[i])
        return X, Y

    def ecran(self, X, Y):
        return self.ox + X * self.k, self.oy + Y * self.k

    def placement(self, x, p, hauteur=1.0, ratio=0.4):
        """(gauche, haut, largeur, hauteur, z) à l'écran pour un personnage dont les pieds sont au point de sol."""
        X, Y = self.pieds(x, p)
        h = dec.taille_personne(self.a, Y) * hauteur * self.k
        sx, sy = self.ecran(X, Y)
        return {"x": sx, "y": sy, "h": max(8.0, h), "z": int(Y)}

    # --- rendu HTML ------------------------------------------------------------------------------------------
    def html(self, spec, id_plan="P"):
        a = self.a
        lum_x = a["lumiere"][0] / a["largeur"]
        ombre_dx = -1 if lum_x > 0.5 else 1                      # ombre portée du côté opposé à la lumière
        corps, anims = [], []
        dw, dh = a["largeur"] * self.k, a["hauteur"] * self.k
        corps.append(f'<img src="{self.src.name}" style="position:absolute;left:{self.ox:.0f}px;top:{self.oy:.0f}px;'
                     f'width:{dw:.0f}px;height:{dh:.0f}px">')
        for j, ob in enumerate(spec.get("objets", [])):    # objets posés à l'écran (tableau au mur…), sous les acteurs
            oid = f"{id_plan}_o{j}"
            r = Image.open(self.dossier / ob["image"]).size
            l = ob.get("l", 0.3) * W; h = l * r[1] / r[0]
            corps.append(f'<img id="{oid}" src="{ob["image"]}" style="position:absolute;left:{ob["x"] * W - l / 2:.0f}px;'
                         f'top:{ob["y"] * H - h / 2:.0f}px;width:{l:.0f}px;z-index:1;filter:drop-shadow(0 8px 10px rgba(0,0,0,.45))">')
            if "disparait" in ob:
                anims.append(f'tl.set("#{oid}",{{opacity:0}},T+{ob["disparait"]});')
        for ac in spec.get("acteurs", []):
            aid = f"{id_plan}_{ac['id']}"
            vues = ac.get("images") or {"profil": ac["image"]}
            img0 = next(iter(vues.values()))
            ratio = Image.open(self.dossier / img0).size; ratio = ratio[0] / ratio[1]
            chemin = ac.get("chemin") or [ac["sol"]]
            pts = [self.placement(x, p, ac.get("hauteur", 1.0)) for x, p in chemin]
            p0 = pts[0]
            # conteneur ancré aux pieds (bas-centre) : on anime x, y et la taille
            corps.append(f'<div id="{aid}" style="position:absolute;left:0;top:0;width:{p0["h"] * ratio:.0f}px;'
                         f'height:{p0["h"]:.0f}px;transform-origin:50% 100%;z-index:{p0["z"]}">'
                         f'<div style="position:absolute;left:10%;right:10%;bottom:-2%;height:7%;border-radius:50%;'
                         f'background:rgba(20,10,25,.35);filter:blur(6px);transform:translateX({ombre_dx * 12}%)"></div>')
            for nom, f in vues.items():
                vis = 1 if f == img0 else 0
                corps.append(f'<img class="v_{nom}" src="{f}" style="position:absolute;left:0;bottom:0;height:100%;opacity:{vis}">')
            corps.append("</div>")
            de, a_ = ac.get("de", 0.0), ac.get("a", spec.get("duree", 2.0))

            def pose(p, sens=1):
                return (f'{{x:{p["x"] - p["h"] * ratio / 2:.1f},y:{p["y"] - p["h"]:.1f},'
                        f'width:{p["h"] * ratio:.1f},height:{p["h"]:.1f},zIndex:{p["z"]},scaleX:{sens}}}')
            anims.append(f'tl.set("#{aid}",{pose(p0)},T);')
            n = len(pts)
            for i in range(1, n):
                prec, cur = pts[i - 1], pts[i]
                dx, dy = cur["x"] - prec["x"], cur["y"] - prec["y"]
                vers_camera = dy > 0 and abs(dy) > 0.6 * abs(dx)          # il vient surtout vers nous : vue de face
                sens = -1 if dx < -2 and not (vers_camera and "face" in vues) else 1   # vers la gauche : retourné
                t0 = de + (a_ - de) * (i - 1) / (n - 1); dur = (a_ - de) / (n - 1)
                if "face" in vues and vers_camera:
                    anims.append(f'tl.set("#{aid} img",{{opacity:0}},T+{t0}).set("#{aid} .v_face",{{opacity:1}},T+{t0});')
                elif "profil" in vues:
                    anims.append(f'tl.set("#{aid} img",{{opacity:0}},T+{t0}).set("#{aid} .v_profil",{{opacity:1}},T+{t0});')
                anims.append(f'tl.to("#{aid}",{{...{pose(cur, sens)},duration:{dur:.2f},ease:"none"}},T+{t0:.2f});')
            for t, vu in ac.get("change", []):              # changement de pose à un instant (prend le tableau…)
                anims.append(f'tl.set("#{aid} img",{{opacity:0}},T+{t}).set("#{aid} .v_{vu}",{{opacity:1}},T+{t});')
            if "apparait" in ac:
                anims.append(f'tl.set("#{aid}",{{opacity:0}},T);tl.to("#{aid}",{{opacity:1,duration:.25}},T+{ac["apparait"]});')
            if "disparait" in ac:
                anims.append(f'tl.to("#{aid}",{{opacity:0,duration:.2}},T+{ac["disparait"]});')
            bouge = ac.get("bouge")
            if bouge == "court":     # foulées : petits rebonds
                for k in range(int((a_ - de) / 0.18)):
                    anims.append(f'tl.to("#{aid} img",{{y:{-6 if k % 2 else 0},duration:.09,ease:"sine.inOut"}},T+{de + k * .18:.2f});')
            elif bouge == "respire":
                anims.append(f'tl.to("#{aid} img",{{scaleY:1.015,transformOrigin:"50% 100%",duration:1,yoyo:true,'
                             f'repeat:{int(spec.get("duree", 2))},ease:"sine.inOut"}},T);')
        cam = spec.get("camera", {}); z = cam.get("zoom", [1.0, 1.05])
        if cam.get("centre"):                                    # zoom vers un point (le tableau, un visage)
            cx, cy = cam["centre"]; anims.append(f'tl.set("#cam_{id_plan}",{{transformOrigin:"{cx * 100:.0f}% {cy * 100:.0f}%"}},T);')
        anims.append(f'tl.fromTo("#cam_{id_plan}",{{scale:{z[0]}}},{{scale:{z[1]},duration:{spec.get("duree", 2)},ease:"sine.inOut"}},T);')
        return (f'<div class="plan" id="{id_plan}"><div class="cam" id="cam_{id_plan}">' + "".join(corps) + "</div></div>",
                "\n".join(anims))


def plan_html(spec, dossier, id_plan="P", debut=0.0):
    """Un plan complet : (html, js). Le js attend une timeline `tl` ; T = début du plan."""
    s = Scene(spec["decor"], dossier)
    h, js = s.html(spec, id_plan)
    fin = debut + spec.get("duree", 2.0)
    return h, f"{{const T={debut};tl.set('#{id_plan}',{{opacity:1}},T);tl.set('#{id_plan}',{{opacity:0}},{fin});\n{js}}}"
