"""Atelier d'effets autonome (08/12, créateur : « qu'il cherche lui-même tout ce qu'il faut pour un vrai montage »).

À chaque passage, le bot prend quelques effets du catalogue HyperFrames (habillage/catalogue, 448 blocs et composants
sous licence Apache-2.0), demande à une IA de les réécrire en GABARIT VERTICAL paramétrable (1080×1920, GSAP/d3 en
local), les rend pour de vrai, vérifie l'image (pas vide, pas figée), et garde ceux qui marchent dans habillage/effets/.
Le rédacteur reçoit la liste des effets appris (effets_pour_redacteur) et motion.rendre sait les jouer.
État : data/analyse/effets.json (essayés, gardés, ratés : jamais deux fois le même raté).
"""
import json, re, shutil, subprocess
from pathlib import Path
from . import config

ICI = Path(__file__).resolve().parent.parent / "habillage"
CATALOGUE, EFFETS = ICI / "catalogue", ICI / "effets"
PRIORITE = ("transition", "title", "kinetic", "chart", "map", "data", "counter", "number", "caption", "camera", "glitch",
            "3d", "particles", "burst", "callout", "badge", "arrow", "highlight", "reveal", "lower-third", "score")
CONSIGNE = """Tu es motion designer. Réécris l'effet HyperFrames ci-dessous en GABARIT VERTICAL réutilisable pour des Shorts.
Contraintes STRICTES :
- page 1080×1920, fond transparent ou sombre ; textes en français fournis par paramètres {{nom}} (remplacés tels quels, déjà échappés) ;
- scripts autorisés UNIQUEMENT : <script src="gsap.min.js"></script> et, si besoin, d3.min.js ; aucune autre URL, aucune police web ;
- structure obligatoire : <div id="root" data-composition-id="motion" data-width="1080" data-height="1920" data-start="0"
  data-duration="{{duree}}"> … contenu dans <div class="clip" data-start="0" data-duration="{{duree}}" data-track-index="0"> … ;
- une timeline GSAP en pause : var tl=gsap.timeline({paused:true}); … window.__timelines=window.__timelines||{}; window.__timelines["motion"]=tl;
- tout tient en {{duree}} secondes (variable JS D={{duree}}), animations lisibles sur téléphone (textes ≥ 60 px) ;
- police : @font-face{font-family:T;src:url(police.otf)} ; couleur d'accent {{couleur}}.
Réponds en JSON : {"nom": "kebab-case court", "description": "une phrase en français : quand l'utiliser dans une vidéo",
"parametres": {"nom": "valeur d'exemple en français", ...}, "html": "<!doctype html>…"}"""


def etat():
    f = config.RACINE / "data" / "analyse" / "effets.json"
    try: return f, json.loads(f.read_text())
    except Exception: return f, {"essayes": [], "gardes": [], "rates": {}}


def candidats(n=3):
    _, e = etat()
    idx = json.loads((CATALOGUE / "index.json").read_text())
    deja = set(e["essayes"])
    def score(x):
        t = " ".join(x.get("tags", []) + [x["name"], x.get("description", "")]).lower()
        return -sum(k in t for k in PRIORITE)
    return [x for x in sorted(idx, key=score) if x["name"] not in deja and source(x)][:n]


def source(x):
    for f in (CATALOGUE / "compositions" / f"{x['name']}.html", CATALOGUE / "compositions" / "components" / f"{x['name']}.html"):
        if f.exists(): return f
    return None


def remplir(html, params, duree, couleur):
    import html as h
    vals = {**{k: h.escape(str(v)) for k, v in (params or {}).items()}, "duree": f"{duree:.2f}", "couleur": couleur}
    return re.sub(r"\{\{(\w+)\}\}", lambda m: vals.get(m.group(1), ""), html)


def rendre(gabarit, params, duree, sortie, couleur="#ffd60a"):
    """Joue un effet appris (habillage/effets/<nom>.json). → mp4 ou None."""
    from .habillage_html import outil, ICI as POL
    outils = outil()
    if outils is None: return None
    projet = Path(sortie).resolve().parent / f"effet_{Path(sortie).stem}"; shutil.rmtree(projet, ignore_errors=True); projet.mkdir(parents=True)
    nm = outils / "node_modules"
    shutil.copy(nm / "gsap/dist/gsap.min.js", projet / "gsap.min.js")
    if (nm / "d3/dist/d3.min.js").exists(): shutil.copy(nm / "d3/dist/d3.min.js", projet / "d3.min.js")
    shutil.copy(POL / "polices" / "InterDisplay-Black.otf", projet / "police.otf")
    (projet / "index.html").write_text(remplir(gabarit["html"], params or gabarit.get("parametres"), duree, couleur))
    r = subprocess.run([str(nm / ".bin/hyperframes"), "render", str(projet), "-o", str(Path(sortie).resolve()), "-f", "30", "--quiet"],
                       capture_output=True, text=True, cwd=outils, timeout=600)
    if r.returncode != 0 or not Path(sortie).exists():
        print("  effet non rendu :", ((r.stdout or "") + (r.stderr or ""))[-300:], flush=True); return None
    return Path(sortie)


def vivant(mp4):
    """L'image bouge et n'est pas vide : écarts entre 3 images et contenu non uni."""
    import numpy as np
    ims = []
    for t in (0.4, 1.2, 2.2):
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(mp4), "-frames:v", "1", "-vf", "scale=108:192",
                            "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
        if len(r.stdout) == 108 * 192: ims.append(np.frombuffer(r.stdout, np.uint8).astype(float))
    if len(ims) < 3: return False
    return max(i.std() for i in ims) > 12 and max(abs(ims[k] - ims[k + 1]).mean() for k in range(2)) > 1.5


def apprendre(n=3):
    """Un passage de l'atelier : n effets essayés, ceux qui marchent sont gardés. → noms gardés."""
    from .llm import demander
    f, e = etat(); EFFETS.mkdir(exist_ok=True); gardes = []
    for x in candidats(n):
        e["essayes"].append(x["name"])
        src = source(x).read_text()[:14000]
        try:
            rep, qui = demander([{"role": "system", "content": CONSIGNE},
                                 {"role": "user", "content": f"Effet « {x['name']} » : {x.get('description', '')}\n\n{src}"}],
                                json_attendu=True, max_tokens=7000, gros=True)
            g = json.loads(rep[rep.find("{"):rep.rfind("}") + 1])
            assert "{{duree}}" in g["html"] and "__timelines" in g["html"] and not re.search(r"https?://", g["html"])
            nom = re.sub(r"[^a-z0-9-]", "", g["nom"].lower())[:40] or x["name"]
            mp4 = rendre(g, g.get("parametres"), 3.5, f"/tmp/effet_{nom}.mp4")
            if mp4 and vivant(mp4):
                g.update({"source": x["name"], "licence": "Apache-2.0 (HyperFrames)", "ecrit_par": qui})
                (EFFETS / f"{nom}.json").write_text(json.dumps(g, ensure_ascii=False, indent=1))
                e["gardes"].append(nom); gardes.append(nom); print("  effet appris :", nom, "←", x["name"], flush=True)
            else: e["rates"][x["name"]] = "rendu vide ou figé"
        except Exception as ex:
            e["rates"][x["name"]] = str(ex)[:160]; print("  effet raté :", x["name"], str(ex)[:120], flush=True)
    f.write_text(json.dumps(e, ensure_ascii=False, indent=1))
    return gardes


def effets_pour_redacteur(n=40):
    """Texte pour le rédacteur : les effets appris, avec leurs paramètres."""
    if not EFFETS.exists(): return ""
    l = []
    for f in sorted(EFFETS.glob("*.json"))[:n]:
        try: g = json.loads(f.read_text()); l.append(f"- {f.stem} : {g.get('description', '')} — paramètres {json.dumps(g.get('parametres', {}), ensure_ascii=False)}")
        except Exception: continue
    return ("EFFETS APPRIS (visuel {\"motion\": {\"modele\": \"<nom>\", …paramètres}}) :\n" + "\n".join(l)) if l else ""
