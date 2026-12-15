"""Atelier d'effets autonome (08/12, créateur : « qu'il cherche lui-même tout ce qu'il faut pour un vrai montage »).

À chaque passage, le bot prend quelques effets du catalogue HyperFrames (habillage/catalogue, 448 blocs et composants
sous licence Apache-2.0), demande à une IA de les réécrire en GABARIT VERTICAL paramétrable (1080×1920, GSAP/d3 en
local), les rend pour de vrai, vérifie l'image (pas vide, pas figée), et garde ceux qui marchent dans habillage/effets/.
Le rédacteur reçoit la liste des effets appris (effets_pour_redacteur) et motion.rendre sait les jouer.
État : data/analyse/effets.json (essayés, gardés, ratés : jamais deux fois le même raté).
"""
import json, re, shutil, subprocess
from pathlib import Path
from . import config, recette

ICI = Path(__file__).resolve().parent.parent / "habillage"
CATALOGUE, EFFETS = ICI / "catalogue", ICI / "effets"
PRIORITE = ("transition", "title", "kinetic", "chart", "map", "data", "counter", "number", "caption", "camera", "glitch",
            "3d", "particles", "burst", "callout", "badge", "arrow", "highlight", "reveal", "lower-third", "score")


import os, zlib
TRANCHE = int(os.environ.get("SQUABOT_TRANCHE", "0")); TRANCHES = int(os.environ.get("SQUABOT_TRANCHES", "1"))


def etat():
    """État fusionné de toutes les tranches ; on écrit dans celle de cette machine (pas de conflit en parallèle)."""
    d = config.RACINE / "data" / "analyse" / "effets"; d.mkdir(parents=True, exist_ok=True)
    tout = {"essayes": [], "gardes": [], "rates": {}, "inventes_essayes": [], "gemini_vus": []}
    for g in [config.RACINE / "data" / "analyse" / "effets.json"] + sorted(d.glob("*.json")):
        try:
            x = json.loads(g.read_text())
            for k in ("essayes", "gardes", "inventes_essayes", "gemini_vus"): tout[k] += x.get(k, [])
            tout["rates"].update(x.get("rates", {}))
        except Exception: pass
    f = d / f"tranche{TRANCHE}.json"
    try: mien = json.loads(f.read_text())
    except Exception: mien = {"essayes": [], "gardes": [], "rates": {}, "inventes_essayes": [], "gemini_vus": []}
    for k in ("essayes", "gardes", "inventes_essayes", "gemini_vus"): tout["_avant_" + k] = list(tout[k])
    return f, {**tout, "_mien": mien}


def _a_moi(nom): return zlib.crc32(nom.encode()) % TRANCHES == TRANCHE


def candidats(n=3):
    _, e = etat()
    idx = json.loads((CATALOGUE / "index.json").read_text())
    deja = set(e["essayes"])
    def score(x):
        t = " ".join(x.get("tags", []) + [x["name"], x.get("description", "")]).lower()
        return -sum(k in t for k in PRIORITE)
    return [x for x in sorted(idx, key=score) if x["name"] not in deja and _a_moi(x["name"]) and source(x)][:n]


def source(x):
    for f in (CATALOGUE / "compositions" / f"{x['name']}.html", CATALOGUE / "compositions" / "components" / f"{x['name']}.html"):
        if f.exists(): return f
    return None


def lire(rep):
    """Réponse de l'IA → gabarit : JSON des métadonnées + html brut entre <<<HTML … HTML>>> (ou ancien JSON complet)."""
    if "<<<HTML" in rep:
        h = rep.split("<<<HTML", 1)[1].split("HTML>>>", 1)[0].strip()
        tete = rep.split("<<<HTML", 1)[0]
        g = json.loads(tete[tete.find("{"):tete.rfind("}") + 1]); g["html"] = re.sub(r"^```\w*\n?|```$", "", h).strip()
        return g
    return json.loads(rep[rep.find("{"):rep.rfind("}") + 1])


def textes(gabarit):
    """Paramètres de TEXTE d'un effet appris (ni couleur, ni nombre, ni durée) : ce que le rédacteur doit écrire lui-même.
    13/12 (Inoxtag : « focus-rack-vertical » reçu avec sa seule durée, rendu en deux cartes blanches vides) : un effet
    à qui il manque un de ses textes n'est jamais rendu (motion.manque), le plan garde son clip."""
    out = []
    for k, v in ((gabarit or {}).get("parametres") or {}).items():
        x = str(v).strip()
        if k in ("duree", "couleur") or x.startswith("#") or re.fullmatch(r"-?\d+(?:[.,]\d+)?", x): continue
        out.append(k)
    return out


def remplir(html, params, duree, couleur, defauts=None):
    import html as h
    # les réglages non textuels gardent leur valeur par défaut (couleur d'accent…) ; un texte n'en a jamais (pas d'« Avant »)
    base = {k: v for k, v in (defauts or {}).items() if k not in textes({"parametres": defauts or {}})}
    vals = {**{k: h.escape(str(v)) for k, v in {**base, **(params or {})}.items()}, "duree": f"{duree:.2f}", "couleur": couleur}
    return re.sub(r"\{\{(\w+)\}\}", lambda m: vals.get(m.group(1), ""), html)


def place_hors_visages(visages, haut=420, hauteur=1040, H=1920, marge=60, plus_grande=0.62, *, stricte=False):
    """Carte d'effet qui ne couvre aucun visage → (décalage vertical, échelle). Créateur 14/12 : carte « trop grosse »,
    jamais plus de 62 % de sa taille d'origine ; centrée dans la plus grande place libre."""
    if stricte:
        import math
        # Garder une petite marge pour l'arrondi du CSS et l'extension probable du menton.
        libres, debut, fin = [], marge + 2, H - marge - 2
        for _, y, _, h in sorted(visages, key=lambda v: v[1]):
            a, b = max(debut, math.floor(y - 26)), min(fin, math.ceil(y + h * 1.15 + 26))
            if b <= debut:
                continue
            if a > debut:
                libres.append((debut, min(a, fin)))
            debut = max(debut, b)
            if debut >= fin:
                break
        if debut < fin:
            libres.append((debut, fin))
        if not libres:
            return None
        a, b = max(libres, key=lambda t: t[1] - t[0])
        k = min(plus_grande, math.floor((b - a) * 10000 / hauteur) / 10000)
        if k < 0.58:
            return None  # pas d'effet > carte illisible ou visage recouvert
        top = math.floor(a + (b - a - hauteur * k) / 2)
        return top - haut, round(k, 4)
    genes = sorted((y - 20, y + h * 1.15 + 20) for (x, y, w, h) in visages)
    libres, debut = [], marge
    for a, b in genes:
        if a > debut: libres.append((debut, a))
        debut = max(debut, b)
    if H - marge > debut: libres.append((debut, H - marge))
    if not libres: libres = [(marge, H - marge)]
    a, b = max(libres, key=lambda z: z[1] - z[0])
    k = max(0.45, min(plus_grande, (b - a) / hauteur))
    top = a + max(0, (b - a - hauteur * k) / 2)
    return int(round(top - haut)), round(k, 4)


def _lum(c):
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _sat(c):
    if not c: return -1
    v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return max(v) - min(v)


def fond_equipe(e):
    """Fond d'une moitié de carte : la couleur la plus sombre de l'équipe, assombrie jusqu'à ce que le texte blanc se lise."""
    c = e.get("c1") if _sat(e.get("c1")) >= 0.3 else max((e.get("c1"), e.get("c2")), key=_sat)   # couleur principale, sinon la plus vive
    r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
    k = 1.0
    while 0.2126 * (r * k / 255) + 0.7152 * (g * k / 255) + 0.0722 * (b * k / 255) > 0.2 and k > 0.15: k -= 0.05
    return "#%02x%02x%02x" % (int(r * k), int(g * k), int(b * k))


def params_equipes(params):
    """Couleurs (cg/cg2, cd/cd2) et logos des deux équipes d'un duel ; une équipe inconnue garde le style par défaut."""
    from . import outils
    out = {}
    for cote, cle in (("g", "gauche"), ("d", "droite")):
        e = outils.equipe(params.get(cle)) if params.get(cle) else None
        if not e: continue
        out["c" + cote] = fond_equipe(e)
        out["c" + cote + "2"] = e["c2"] if e.get("c2") != e.get("c1") or _lum(e["c1"]) > 0.2 else e["c1"]
        out["t" + cote] = max((e.get("c1"), e.get("c2")), key=lambda x: _sat(x) + _lum(x) / 2 if x else -1)   # chiffre gagnant : couleur vive du club
        if e.get("logo"): out["logo_" + cote] = e["logo"]
    return out


def _texte_borne(v, car, mots_min=1, mots_max=6):
    if not isinstance(v, str) or not 1 <= len(v.strip()) <= car:
        return False
    if not all(x.isprintable() for x in v) or not any(x.isalnum() for x in v):
        return False
    # Pas de ligne forcée ni de token impraticable même en affichage mobile.
    t = v.split()
    return (mots_min <= len(t) <= mots_max and max(map(len, t)) <= 15
            and all(x.isalnum() or x in " ’'-.?!,&:€+%/" for x in v))


def manque_calque(nom, m):
    if nom == "compteur-argent":
        n = m.get("montant")
        if not re.fullmatch(r"[1-9][0-9]{0,3}", str(n)):
            return "montant entier de 1 à 9999 requis"
        if m.get("unite") not in ("€", "k €", "M €", "Md €") or not _texte_borne(m.get("legende"), 20, 1, 4):
            return "unité monétaire explicite et légende courte requises"
    if nom == "alerte-geante" and not _texte_borne(m.get("texte"), 19, 2, 5):
        return "alerte de 2 à 5 mots (19 caractères au plus)"
    if nom == "chat-live":
        mm = [m.get(f"message{i}") for i in range(1, 6)]
        n = sum(v not in ("", None) for v in mm)
        if not 3 <= n <= 5 or not all(_texte_borne(v, 21, 1, 5) for v in mm[:n]) or any(mm[n:]):
            return "3 à 5 messages courts consécutifs requis"
        if len({v.strip().casefold() for v in mm[:n]}) != n:
            return "messages distincts requis"
    if nom == "avis-public":
        a, b = m.get("choix_a"), m.get("choix_b")
        if not _texte_borne(m.get("question"), 25, 2, 6):
            return "question courte requise"
        if not all(_texte_borne(x, 11, 1, 3) for x in (a, b)) or a.strip().casefold() == b.strip().casefold():
            return "deux choix courts et distincts requis"

    if nom == "loupe-de-preuve":
        if not all(re.fullmatch(r"0|[1-9][0-9]{0,3}", str(m.get(k))) and lo <= int(m[k]) <= hi
                   for k, lo, hi in (("x", 180, 900), ("y", 180, 1740))):
            return "centre de loupe hors cadre ou absent"
        if len(str(m.get("etiquette") or "").split()) not in (1, 2):
            return "étiquette de un ou deux mots requise"
    if nom == "duel-de-chiffres":
        if not all(re.fullmatch(r"0|[1-9][0-9]{0,2}", str(m.get(k))) for k in ("g", "d")):
            return "scores g et d entiers de 0 à 999 requis"
    return ""


def rendre(gabarit, params, duree, sortie, couleur="#ffd60a", *, image=None, fond="#0b1020", polices=None, video=None, rapport=None, compte=None, sous_titres=None):
    """Joue un effet appris (habillage/effets/<nom>.json). → mp4 ou None."""
    if gabarit.get("temporel"):
        from . import effets_temps
        return effets_temps.rendre(gabarit,params,video,sortie,couleur,rapport=rapport)
    from .habillage_html import outil, ICI as POL
    outils = outil()
    if outils is None: return None
    if gabarit.get("placement_action"):
        from . import effets_2027
        return effets_2027.rendre(gabarit, params, duree, sortie, outils, video=video,
                                 compte=compte, sous_titres=sous_titres, rapport=rapport)
    strict = gabarit.get("cadre_strict")
    if strict:
        from math import isfinite
        if not (image and Path(image).is_file() and isinstance(duree, (int, float))
                and isfinite(duree) and strict["duree_min"] <= duree <= 60
                and all(re.fullmatch(r"#[0-9a-fA-F]{6}", str(x)) for x in (couleur, fond))):
            return None
    projet = Path(sortie).resolve().parent / f"effet_{Path(sortie).stem}"; shutil.rmtree(projet, ignore_errors=True); projet.mkdir(parents=True)
    nm = outils / "node_modules"
    shutil.copy(nm / "gsap/dist/gsap.min.js", projet / "gsap.min.js")
    if (nm / "d3/dist/d3.min.js").exists(): shutil.copy(nm / "d3/dist/d3.min.js", projet / "d3.min.js")
    calque = gabarit.get("calque")
    police = POL / "polices" / "InterDisplay-Black.otf"
    cible = Path(sortie).resolve()
    if calque:
        if manque_calque(gabarit["nom"], params) or any(not str(params.get(k) or "").strip() for k in textes(gabarit)):
            return None
        choix = POL / "polices" / Path((polices or {}).get("texte") or police.name).name
        if choix.is_file(): police = choix
        params = {**params, "fond": fond}
        cible = projet / "calque.mov"
        cadre = projet / "cadre.png"
        if image and Path(image).is_file():
            r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(image), "-frames:v", "1", "-vf",
                                "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1", str(cadre)])
            if r.returncode: return None
        elif gabarit["nom"] == "loupe-de-preuve":
            return None
        else:
            from PIL import Image
            Image.new("RGB", (1080, 1920), fond).save(cadre)
    if calque and "{{dy}}" in gabarit["html"] and cadre.is_file():
        # M1-10 : la carte ne couvre jamais un visage (on la déplace ou la réduit)
        import cv2
        from .placement import visages
        fr = cv2.imread(str(cadre))
        if strict:
            if fr is None:
                return None
            try:
                pos = place_hors_visages(visages(fr, strict=True), haut=strict["haut"],
                                         hauteur=strict["hauteur"], stricte=True)
            except RuntimeError:
                return None
            if pos is None:
                return None
            dy, k = pos
        else:
            dy, k = place_hors_visages(visages(fr) if fr is not None else [])
        params = {**params, "dy": dy, "echelle": k}
    if calque and "{{cg}}" in gabarit["html"]:
        params = {**params_equipes(params), **params}       # créateur 14/12 : couleurs et logo des équipes
    shutil.copy(police, projet / "police.otf")
    (projet / "index.html").write_text(remplir(gabarit["html"], params, duree, couleur, {**gabarit.get("reglages", {}), **gabarit.get("parametres", {})}))
    r = subprocess.run([str(nm / ".bin/hyperframes"), "render", str(projet), "-o", str(cible), "-f", "30", "--quiet",
                        *(["--format", "mov"] if calque else [])],
                       capture_output=True, text=True, cwd=outils, timeout=600)
    if calque and not r.returncode:
        if not cible.exists(): return None
        # Le montage attend un MP4. Le MOV intermédiaire conserve le canal alpha.
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-framerate", "30", "-i", str(cadre),
                            "-i", str(cible), "-filter_complex", "overlay=shortest=1", "-pix_fmt", "yuv420p",
                            "-crf", "16", str(sortie)], capture_output=True, text=True, timeout=600)
        if not r.returncode: cible.unlink()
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


def juge_mecanique(mp4):
    """10/12 (créateur : « il n'a pas de quoi valider sans les IA ? ») : contrôle SANS IA, sur les pixels. Un effet est
    refusé s'il est vide, s'il couvre presque tout l'écran (cache la vidéo) ou si son contenu est coupé par les bords."""
    import numpy as np
    for t in (1.0, 2.0, 3.0):
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(mp4), "-frames:v", "1", "-vf", "scale=108:192",
                            "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
        if len(r.stdout) != 108 * 192: return False, "image illisible"
        im = np.frombuffer(r.stdout, np.uint8).reshape(192, 108).astype(float)
        plein = im > 40
        if plein.mean() > 0.7: return False, "cache presque tout l'écran"
        cotes = (plein[:3].mean(), plein[-3:].mean(), plein[:, :2].mean(), plein[:, -2:].mean())
        if t >= 2.0 and plein.mean() > 0.02 and max(cotes) > 0.15: return False, "contenu coupé par les bords (ou pleine largeur)"
    return True, ""


def juge2(mp4):
    """→ (ok, défaut, par) : l'IA de vision d'abord ; si AUCUNE ne répond, contrôle mécanique (au lieu de tout refuser,
    1 198 effets perdus ainsi). L'effet est marqué « mecanique » et revu par une IA dès qu'il y en a une (rejuger)."""
    ok, defaut = juge(mp4)
    if not ok and defaut.startswith(("juge indisponible", "aucune image")):
        ok, defaut = juge_mecanique(mp4)
        return ok, defaut, "mecanique"
    return ok, defaut, "ia"


def juge(mp4):
    """Juge visuel (08/12, mots collés « SUCCÈSEST », pièces sur le chiffre) : une IA de vision regarde 3 images.
    → (True, '') si propre, sinon (False, raison). Sans IA disponible : refus (on ne garde rien d'invérifié)."""
    import base64
    from .llm import demander
    imgs = []
    for t in (0.8, 1.8, 3.0):
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(mp4), "-frames:v", "1", "-vf", "scale=540:960",
                            "-f", "image2", "-c:v", "mjpeg", "-"], capture_output=True)
        if r.stdout: imgs.append("data:image/jpeg;base64," + base64.b64encode(r.stdout).decode())
    if not imgs: return False, "aucune image"
    try:
        rep, _ = demander([{"role": "user", "content": [{"type": "text", "text": recette.texte("atelier_effets.JUGE")}] +
                            [{"type": "image_url", "image_url": {"url": u}} for u in imgs]}],
                          json_attendu=True, vision=True, max_tokens=400, temperature=0.1)
        j = json.loads(rep[rep.find("{"):rep.rfind("}") + 1])
        return bool(j.get("ok")), str(j.get("defaut") or "")
    except Exception as e:
        return False, f"juge indisponible : {e}"[:120]


def apprendre(n=3):
    """Un passage de l'atelier : n effets essayés, ceux qui marchent sont gardés. → noms gardés."""
    from .llm import demander
    f, e = etat(); EFFETS.mkdir(exist_ok=True); gardes = []
    for x in candidats(n):
        e["essayes"].append(x["name"])
        src = source(x).read_text()[:14000]
        try:
            rep, qui = demander([{"role": "system", "content": recette.texte("atelier_effets.CONSIGNE")},
                                 {"role": "user", "content": f"Effet « {x['name']} » : {x.get('description', '')}\n\n{src}"}],
                                max_tokens=8000, gros=True)
            g = lire(rep)
            assert "{{duree}}" in g["html"] and "__timelines" in g["html"] and not re.search(r"https?://", g["html"])
            nom = re.sub(r"[^a-z0-9-]", "", g["nom"].lower())[:40] or x["name"]
            mp4 = rendre(g, g.get("parametres"), 3.5, f"/tmp/effet_{nom}.mp4")
            ok, defaut, par = juge2(mp4) if mp4 and vivant(mp4) else (False, "rendu vide ou figé", "")
            if ok:
                g.update({"source": x["name"], "licence": "Apache-2.0 (HyperFrames)", "ecrit_par": qui, "verifie": par})
                (EFFETS / f"{nom}.json").write_text(json.dumps(g, ensure_ascii=False, indent=1))
                e["gardes"].append(nom); gardes.append(nom); print("  effet appris :", nom, "←", x["name"], flush=True)
            else: e["rates"][x["name"]] = defaut
        except Exception as ex:
            e["rates"][x["name"]] = str(ex)[:160]; print("  effet raté :", x["name"], str(ex)[:120], flush=True)
    _sauver(f, e)
    return gardes


def effets_pour_redacteur(n=80):        # 14/12 : à 42, les derniers par ordre alphabétique (worley-cells, zoom-b-b) n étaient jamais proposés
    """Texte pour le rédacteur : les effets appris, avec leurs paramètres."""
    if not EFFETS.exists(): return ""
    l = []
    for f in sorted(EFFETS.glob("*.json")):
        if len(l) >= n: break
        try:
            g = json.loads(f.read_text())
            if g.get("laboratoire"): continue
            t = textes(g)
            usage = (f" — quand : {g['quand']}" if g.get("quand") else "") + (f" — éviter : {g['eviter']}" if g.get("eviter") else "")
            l.append(f"- {f.stem} : {g.get('description', '')}{usage} — paramètres {json.dumps(g.get('parametres', {}), ensure_ascii=False)}"
                     + (f" — À ÉCRIRE soi-même (sinon l'effet n'est pas monté) : {', '.join(t)}" if t else ""))
        except Exception: continue
    return ("EFFETS APPRIS (visuel {\"motion\": {\"modele\": \"<nom>\", …paramètres}}) :\n" + "\n".join(l)) if l else ""


def ranger_quand(texte):
    """14/12 : lignes « [GEMINI-QUAND] nom ; quand le prendre ; quand l'éviter » de Gemini → champs quand/eviter de chaque
    effet appris (choix par intention). → noms des effets changés."""
    faits = []
    for l in str(texte or "").splitlines():
        m = re.match(r"\s*\[GEMINI-QUAND\]\s*([\w-]+)\s*;\s*([^;]+?)\s*(?:;\s*(.+?))?\s*$", l)
        if not m: continue
        f = EFFETS / f"{m.group(1)}.json"
        if not f.is_file(): continue
        g = json.loads(f.read_text())
        neuf = {"quand": m.group(2)[:160], **({"eviter": m.group(3)[:120]} if m.group(3) else {})}
        if all(g.get(k) == v for k, v in neuf.items()): continue
        g.update(neuf); f.write_text(json.dumps(g, ensure_ascii=False, indent=1) + "\n"); faits.append(m.group(1))
    return faits


def voulus():
    """Liste de courses : effets vus dans les vidéos de référence (école de montage) ou demandés, absents du catalogue.
    data/analyse/effets_voulus.txt : une ligne = un effet décrit en français."""
    f = config.RACINE / "data" / "analyse" / "effets_voulus.txt"
    _, e = etat()
    l = [x.strip("- ").strip() for x in (f.read_text().splitlines() if f.exists() else []) if x.strip() and not x.startswith("#")]
    return [x for x in l if x not in e.get("inventes_essayes", []) and _a_moi(x)]


def inspirations(desc, n=2):
    """Les sources du catalogue les plus proches d'une description (mots communs) : matière à combiner."""
    idx = json.loads((CATALOGUE / "index.json").read_text())
    try:                                   # le catalogue est en anglais : une petite IA choisit les plus proches
        from .llm import demander
        noms = ", ".join(x["name"] for x in idx)
        rep, _ = demander([{"role": "user", "content": f"Effet voulu : {desc}\nCatalogue : {noms}\nRéponds en JSON "
                            f'{{"choix": [{n} noms exacts du catalogue dont les techniques aident à le construire]}}'}],
                          json_attendu=True, leger=True, max_tokens=300)
        ch = [x for x in idx if x["name"] in json.loads(rep[rep.find("{"):rep.rfind("}") + 1]).get("choix", []) and source(x)]
        if ch: return ch[:n]
    except Exception: pass
    mots = set(re.findall(r"[a-zà-ÿ]{4,}", desc.lower()))
    def score(x): return -len(mots & set(re.findall(r"[a-z]{4,}", (x["name"] + " " + x.get("description", "") + " " + " ".join(x.get("tags", []))).lower())))
    return [x for x in sorted(idx, key=score) if source(x)][:n]


def inventer(n=2):
    """Gemini (ou le relais) CRÉE un effet absent du catalogue en combinant ce qu'on a. → noms gardés."""
    from .llm import demander
    f, e = etat(); EFFETS.mkdir(exist_ok=True); e.setdefault("inventes_essayes", []); gardes = []
    for desc in voulus()[:n]:
        e["inventes_essayes"].append(desc)
        ins = inspirations(desc)
        matiere = "\n\n".join(f"--- inspiration « {x['name']} » : {x.get('description','')}\n{source(x).read_text()[:6000]}" for x in ins)
        try:
            rep, qui = demander([{"role": "system", "content": recette.texte("atelier_effets.CONSIGNE")},
                                 {"role": "user", "content": f"Effet à INVENTER (il n'existe pas encore) : {desc}\n"
                                  f"Combine et adapte les techniques des inspirations suivantes :\n{matiere}"}],
                                max_tokens=8000, gros=True)
            g = lire(rep)
            assert "{{duree}}" in g["html"] and "__timelines" in g["html"] and not re.search(r"https?://", g["html"])
            nom = re.sub(r"[^a-z0-9-]", "", g["nom"].lower())[:40]
            mp4 = rendre(g, g.get("parametres"), 3.5, f"/tmp/effet_{nom}.mp4")
            ok, defaut, par = juge2(mp4) if mp4 and vivant(mp4) else (False, "rendu vide ou figé", "")
            if ok:
                g.update({"source": "inventé : " + desc, "inspirations": [x["name"] for x in ins], "ecrit_par": qui, "verifie": par})
                (EFFETS / f"{nom}.json").write_text(json.dumps(g, ensure_ascii=False, indent=1))
                e["gardes"].append(nom); gardes.append(nom); print("  effet inventé :", nom, "←", desc, flush=True)
            else: e["rates"]["inventé : " + desc] = defaut
        except Exception as ex:
            e["rates"]["inventé : " + desc] = str(ex)[:160]; print("  invention ratée :", desc, str(ex)[:120], flush=True)
    _sauver(f, e)
    return gardes


def adopter_gemini(n=2):
    """10/12 : les effets HTML/GSAP écrits par Gemini dans la passerelle (gemini_effets.jsonl) n'étaient lus par personne.
    Une IA les adapte au gabarit du moteur, puis même contrôle que les autres. → noms gardés."""
    from .llm import demander
    f, e = etat(); EFFETS.mkdir(exist_ok=True); e.setdefault("gemini_vus", []); gardes = []
    src = config.RACINE / "data" / "analyse" / "gemini_effets.jsonl"
    lignes = []
    for l in (src.read_text().splitlines() if src.exists() else []):
        try: lignes.append(json.loads(l))
        except Exception: pass
    for x in [x for x in lignes if x.get("nom") not in e["gemini_vus"] and _a_moi(x.get("nom", ""))][:n]:
        e["gemini_vus"].append(x["nom"])
        try:
            rep, qui = demander([{"role": "system", "content": recette.texte("atelier_effets.CONSIGNE")},
                                 {"role": "user", "content": f"Effet « {x['nom']} » écrit par Gemini : adapte-le au gabarit du moteur "
                                  f"(une seule animation, {{{{duree}}}}, window.__timelines, aucun lien externe).\n\n{x['html'][:9000]}"}],
                                max_tokens=8000, gros=True)
            g = lire(rep)
            assert "{{duree}}" in g["html"] and "__timelines" in g["html"] and not re.search(r"https?://", g["html"])
            nom = re.sub(r"[^a-z0-9-]", "", g["nom"].lower())[:40] or x["nom"]
            mp4 = rendre(g, g.get("parametres"), 3.5, f"/tmp/effet_{nom}.mp4")
            ok, defaut, par = juge2(mp4) if mp4 and vivant(mp4) else (False, "rendu vide ou figé", "")
            if ok:
                g.update({"source": "écrit par Gemini", "ecrit_par": qui, "verifie": par})
                (EFFETS / f"{nom}.json").write_text(json.dumps(g, ensure_ascii=False, indent=1))
                e["gardes"].append(nom); gardes.append(nom); print("  effet de Gemini adopté :", nom, flush=True)
            else: e["rates"]["gemini : " + x["nom"]] = defaut
        except Exception as ex:
            e["rates"]["gemini : " + x["nom"]] = str(ex)[:160]
    _sauver(f, e)
    return gardes


def rejuger(n=3):
    """Les effets gardés sur contrôle mécanique seulement (« verifie »: « mecanique ») repassent devant une IA de vision dès
    qu'il y en a une ; refusés → retirés."""
    out = []
    for f in sorted(EFFETS.glob("*.json")):
        try: g = json.loads(f.read_text())
        except Exception: continue
        if g.get("verifie") != "mecanique": continue
        mp4 = rendre(g, g.get("parametres"), 3.5, f"/tmp/rejuge_{f.stem}.mp4")
        ok, defaut = juge(mp4) if mp4 else (False, "rendu vide")
        if defaut.startswith("juge indisponible"): break
        if ok: g["verifie"] = "ia"; f.write_text(json.dumps(g, ensure_ascii=False, indent=1)); out.append(f.stem)
        else: f.unlink(); out.append("retiré " + f.stem)
        if len(out) >= n: break
    return out


def _sauver(f, e):
    """N'écrit que ce que cette tranche a ajouté (son fichier)."""
    m = e.pop("_mien")
    for k in ("essayes", "gardes", "inventes_essayes", "gemini_vus"):
        m[k] = sorted(set(m.get(k, [])) | (set(e.get(k, [])) - set(e.get("_avant_" + k, []))))
    m["rates"] = {**m.get("rates", {}), **e.get("rates", {})}
    f.write_text(json.dumps(m, ensure_ascii=False, indent=1))
