"""Motion design 3D vertical (10/12, créateur : « des effets dans l'ère du temps : relief, formes, liquide, verre… pas du
PowerPoint de 2018 »).

Vraies scènes three.js (matières physiques : verre qui réfracte, reflets de studio, profondeur, caméra qui bouge),
rendues image par image par HyperFrames, en 1080×1920, aux couleurs de la chaîne. Tout est local (three, GSAP, police) :
aucune dépendance réseau au rendu.

    {"motion": {"modele": "verre", "texte": "54 BUTS", "fort": "54", "sous_texte": "en une saison"}}
    {"motion": {"modele": "score3d", "gauche": "PSG", "droite": "OM", "score_gauche": 3, "score_droite": 1, "titre": "LIGUE 1"}}
    {"motion": {"modele": "podium3d", "valeurs": [["Mbappé", 44], ["Haaland", 38], ["Kane", 36]], "titre": "BUTS EN 2026"}}
    {"motion": {"modele": "liquide", "valeur": 87, "unite": "%", "texte": "de possession"}}

Inspiré des blocs glass-hero et extruded-logo du catalogue HyperFrames (Apache-2.0), réécrits pour le vertical."""
import re, os, json, shutil, subprocess
from pathlib import Path

MODELES = ("verre", "score3d", "podium3d", "liquide", "texte3d", "anneau", "orbe", "carte3d", "pieces", "globe3d")

SANS_DECOR = ("verre",)                                                       # modèles dont le texte vit sur la toile de fond
LIBS = {"globe3d": ("d3.min.js", "topojson-client.min.js", "atlas.js")}       # bibliothèques en plus du socle, par modèle
GABARITS = Path(__file__).resolve().parent.parent / "habillage" / "motion3d"      # page.html (socle commun) + une scène .js par modèle


def manque(m):
    """Ce qui manque au plan pour être montrable ('' si complet)."""
    m = m or {}; nom = m.get("modele")
    def nombre(x):
        try: float(x); return True
        except (TypeError, ValueError): return False
    if nom == "verre": return "" if str(m.get("texte") or "").strip() else "verre sans « texte »"
    if nom == "score3d":
        ok = str(m.get("gauche") or "").strip() and str(m.get("droite") or "").strip() and nombre(m.get("score_gauche")) and nombre(m.get("score_droite"))
        return "" if ok else "score3d sans « gauche », « droite », « score_gauche », « score_droite »"
    if nom == "podium3d":
        v = m.get("valeurs")
        ok = isinstance(v, list) and len(v) >= 2 and all(isinstance(x, (list, tuple)) and len(x) == 2 and str(x[0]).strip() and nombre(x[1]) for x in v)
        return "" if ok else "podium3d sans « valeurs » [[nom, nombre], …] (2 à 5)"
    if nom in ("texte3d", "orbe", "carte3d"): return "" if str(m.get("texte") or "").strip() else f"{nom} sans « texte »"
    if nom in ("anneau", "pieces"): return "" if nombre(m.get("valeur")) else f"{nom} sans « valeur » chiffrée"
    if nom == "globe3d": return "" if str(m.get("pays") or "").strip() else "globe3d sans « pays »"
    if nom == "liquide": return "" if nombre(m.get("valeur")) else "liquide sans « valeur » chiffrée"
    return ""


STYLES_TITRE = ("verre", "chrome", "gonfle", "irise", "or")       # un « titre » change de matière d'une vidéo à l'autre (jamais deux fois le même habillage)


def vers_3d(m, graine=""):
    """10/12 (créateur : « les tableaux de score, on dirait du PowerPoint… je préfère la 3D ») : tout plan motion à plat
    (titre, versus, barres, compteur, globe) est joué par son équivalent en volume. → plan 3D, ou None si aucun équivalent."""
    m = m or {}; nom = m.get("modele")
    if nom in MODELES: return m
    if nom == "titre":
        import hashlib
        texte = str(m.get("texte") or ""); st = m.get("matiere")
        if st not in STYLES_TITRE: st = STYLES_TITRE[int(hashlib.md5((str(graine) + texte).encode()).hexdigest(), 16) % len(STYLES_TITRE)]
        if st == "verre": return {"modele": "verre", "texte": texte, "sous_texte": m.get("sous") or "", "fort": m.get("fort") or ""}
        return {"modele": "texte3d", "texte": texte, "sous_texte": m.get("sous") or "", "matiere": st, "fort": m.get("fort") or ""}
    if nom == "versus":
        return {"modele": "score3d", "gauche": m.get("gauche"), "droite": m.get("droite"), "score_gauche": m.get("g", 0), "score_droite": m.get("d", 0), "titre": m.get("titre") or ""}
    if nom == "barres":
        v = m.get("valeurs") or []
        return {"modele": "podium3d", "valeurs": v[:5], "titre": m.get("titre") or "", "unite": m.get("unite") or ""} if 2 <= len(v) else None
    if nom == "compteur":
        unite = (str(m.get("avant") or "") + str(m.get("apres") or "")).strip(); val = m.get("valeur")
        if any(x in unite for x in ("€", "$", "£")): return {"modele": "pieces", "valeur": val, "unite": unite, "texte": m.get("titre") or ""}
        if "%" in unite: return {"modele": "liquide", "valeur": val, "unite": "%", "texte": m.get("titre") or ""}
        return {"modele": "anneau", "valeur": val, "max": val or 1, "unite": unite, "texte": m.get("titre") or ""}
    if nom == "globe": return {"modele": "globe3d", "pays": m.get("pays"), "puis": m.get("puis") or "", "titre": m.get("titre") or ""}
    return None


# signature sonore de chaque scène : (instant dans le plan en s, son du kit, niveau). Une animation muette paraît plaquée.
SONS = {"verre": ((0.0, "whoosh-slow-soft", 0.4), (0.25, "foley-glass-slide", 0.45)),
        "texte3d": ((0.0, "whoosh-fast-medium", 0.4), (0.55, "impact-deep-firm", 0.5)),
        "score3d": ((0.0, "whoosh-medium-hard", 0.4), (0.75, "data-countup-short", 0.4), (1.65, "boom-hit-medium", 0.45)),
        "podium3d": ((0.1, "data-chart-reveal", 0.45), (1.6, "impact-light-firm", 0.4)),
        "liquide": ((0.1, "riser-1s-soft", 0.35), (1.3, "pop-large-bubble", 0.45)),
        "anneau": ((0.1, "data-countup-medium", 0.4), (1.9, "tone-ding-high", 0.4)),
        "orbe": ((0.0, "bass-sub-drop-short", 0.5), (0.45, "shimmer-short-bright", 0.35)),
        "carte3d": ((0.0, "foley-card-slide", 0.5), (0.5, "data-tick", 0.3)),
        "pieces": ((0.15, "money-coins-pour", 0.5), (2.0, "money-coin-stack", 0.45)),
        "globe3d": ((0.0, "whoosh-slow-medium", 0.4), (1.2, "tone-ding-mid", 0.35))}


# 10/12 (essai Yamal : sous-titres posés sur le texte du plan 3D) : hauteur libre de chaque modèle, mesurée sur ses images
Y_SOUS = {"verre": 1640, "score3d": 1500, "podium3d": 1560, "liquide": 260, "texte3d": 1500, "anneau": 360,
          "orbe": 1540, "carte3d": 1540, "pieces": 660, "globe3d": 370}


def y_sous(m):
    """Hauteur (px, sur 1920) où un sous-titre ne touche ni le texte ni l'objet du plan 3D ; None si ce n'est pas un plan 3D."""
    return Y_SOUS.get((m or {}).get("modele"))


def sons(m, debut, duree):
    """Bruitages d'un plan 3D, calés sur la vidéo : [(instant, son, niveau)] (ceux qui tomberaient après la fin sont omis)."""
    return [(round(debut + t, 2), n, g) for t, n, g in SONS.get((m or {}).get("modele"), ()) if t < duree - 0.25]


def deborde(mp4, seuil=0.05):
    """Contrôle mesurable d'un plan rendu, sans IA : quelque chose de net (texte, carte) est-il coupé par le bord gauche ou
    droit ? Un fond en dégradé ne déclenche rien ; une lettre ou un panneau tranché par le bord, si. → part de bord touchée (0 = propre)."""
    import numpy as np
    l, h = 270, 480
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(mp4), "-vf", f"fps=2,scale={l}:{h},format=gray", "-f", "rawvideo", "-"], capture_output=True)
    n = len(r.stdout) // (l * h)
    if not n: return 1.0
    im = np.frombuffer(r.stdout[:n * l * h], np.uint8).reshape(n, h, l).astype(np.int16)[n // 2:]      # une fois les entrées terminées
    pire = 0.0
    for bande in (im[:, :, :3], im[:, :, -3:]):                       # 3 colonnes de chaque côté
        v = bande.mean(axis=2)                                        # (images, hauteur)
        noyau = np.ones(81) / 81
        fondu = np.stack([np.convolve(np.pad(x, 40, mode="edge"), noyau, mode="valid") for x in v])
        tache = np.abs(v - fondu) > 38                                # ce qui tranche sur le dégradé du fond, collé au bord
        for ligne in tache:                                           # on ne compte que les suites d'au moins 8 lignes (une particule ne compte pas)
            suite = best = 0
            for x in ligne:
                suite = suite + 1 if x else 0; best = max(best, suite)
            if best >= 8: pire = max(pire, float(ligne.mean()))
    return round(pire, 4) if pire >= seuil else 0.0


def _lignes(texte, maxi=11):
    """Coupe un titre en lignes courtes (le vertical veut des mots énormes empilés, pas une ligne minuscule)."""
    if "\n" in texte: return texte
    lignes, cur = [], ""
    # 10/12 (essai Yamal) : « SANS LUI ? » sortait avec le « ? » seul sur sa ligne : la ponctuation reste collée à son mot
    mots = re.sub(r"\s+([?!:;»]+)", "\u00a0\\1", str(texte)).split(" ")
    for mot in (x for x in mots if x):
        if cur and len(cur) + 1 + len(mot) > maxi: lignes.append(cur); cur = mot
        else: cur = (cur + " " + mot).strip()
    if cur: lignes.append(cur)
    return "\n".join(lignes[:4]).replace("\u00a0", " ")

# un vrai lieu en 3D derrière chaque plan, celui de la CHAÎNE (son identité), sinon celui du sujet
DECORS = ("stade", "cuisine", "arcade", "enquete", "studio")
MOTS_DECORS = ((r"sport|foot|match|ligue|but\b|stade|basket|tennis|rugby|olympi", "stade"), (r"bouffe|cuisine|burger|pizza|recette|manger|restaurant|food", "cuisine"),
               (r"jeu|gaming|tech|glitch|console|robot|\bia\b|appli|stream", "arcade"), (r"insolite|wtf|mystère|bizarre|étrange|enquête|incroyable", "enquete"))


# 12/12 (leçon decor-selon-le-sport) : le décor « stade » prend le sol, l'équipement et la balle du sport DU SUJET (F1 → piste,
# boxe → ring, basket → parquet…), sinon le sport par défaut du thème (`decor_sport`, ex. foot pour la chaîne foot), sinon une
# arène neutre. Les sports d'abord, le foot en dernier : « football américain » ou « gardien de but » au hockey ne sont pas du foot.
SPORTS = (("basket", r"basket|\bnba\b|wnba|dunk|wemby|wembanyama|lakers|celtics|euroleague"),
          ("tennis", r"tennis|roland[- ]garros|wimbledon|us open|open d.australie|\batp\b|\bwta\b|djokovic|alcaraz|sinner|nadal|federer"),
          ("boxe", r"boxe|boxeur|\bufc\b|\bmma\b|\bring\b|\bko\b|k\.-?o\b|knock-?out|ceinture (mondiale|wbc|wba|ibf|wbo)|poids lourds?|"
                   r"usyk|canelo|deontay wilder|tyson fury"),
          ("course", r"\bf1\b|formule ?1|grand prix|\bgp\b|moto ?gp|rallye|nascar|indycar|pole position|paddock|écurie|pilote de (f1|course|moto)"),
          ("ovale", r"rugby|\bxv\b|top 14|six nations|\bnfl\b|super bowl|football am[ée]ricain|quarterback"),
          ("neutre", r"hockey|\bnhl\b|patin|\bski\b|biathlon|snowboard|natation|nageu|piscine|athl[ée]tisme|golf|cyclis|tour de france|v[ée]lo|"
                     r"handball|volley|judo|escrime|surf|skate|jeux olympiques|\bjo\b|fl[ée]chettes|p[ée]tanque"),
          ("foot", r"football|\bfoot\b|ligue 1|ligue des champions|champions league|premier league|\bliga\b|serie a|bundesliga|mercato|"
                   r"penalt|coup franc|ballon d.or|coupe du monde|\bmondial\b|\bpsg\b|real madrid|barça|\bbarcelone\b|\bbuteur\b|gardien de but"))


VRAIS_SPORTS = tuple(n for n, _ in SPORTS if n != "neutre")


def sport_video(titre="", script="", decor_sport=""):
    """12/12 : le sport du décor se décide une fois pour toute la vidéo : celui imposé par le thème (chaîne foot = foot),
    sinon celui que nomment le titre et le script, sinon « neutre ». Une phrase isolée (« comme au foot ») ne le change pas."""
    if decor_sport in VRAIS_SPORTS: return decor_sport
    return sport(f"{titre or ''} {script or ''}", decor_sport)


def sport(sujet="", defaut=""):
    """Le sport à montrer dans le décor « stade » : celui que nomme le sujet, sinon celui du thème, sinon « neutre »."""
    t = str(sujet or "").lower()
    for nom, motif in SPORTS:
        if re.search(motif, t): return nom
    return defaut if defaut in {n for n, _ in SPORTS} else "neutre"


def decor(theme="", sujet="", m=None):
    """Le décor du plan : celui demandé (« decor »), sinon celui du thème de la chaîne, sinon celui du sujet, sinon le plateau."""
    voulu = str((m or {}).get("decor") or "")
    if voulu in DECORS: return voulu
    for texte in (str(theme).lower(), str(sujet).lower()):
        for motif, nom in MOTS_DECORS:
            if texte and re.search(motif, texte): return nom
    return "studio"


OBJETS = Path(__file__).resolve().parent.parent / "habillage" / "objets"
SOURCE_OBJETS = "https://raw.githubusercontent.com/microsoft/fluentui-emoji/main/assets/"      # émojis 3D Fluent, licence MIT
# mots du plan → objets en volume du même univers (le décor a l'identité du sujet, pas des cônes et des anneaux)
MOTS_OBJETS = (
    (r"but|match|ligue|foot|penalty|coup franc|gardien|stade|mercato|ballon d", "⚽🏆🥇🔥"), (r"basket|nba|dunk|panier", "🏀🏆🔥⭐"),
    (r"tennis|roland|wimbledon", "🎾🏆⭐🔥"), (r"rugby|essai|xv de", "🏉🏆💪🔥"), (r"boxe|ufc|combat|ko\b|mma", "🥊💥🏆🔥"),
    (r"course|sprint|record|chrono|marathon|f1|formule", "⏱🏁🥇⚡"), (r"médaille|olympi|podium|champion", "🥇🏆👑⭐"),
    (r"euro|dollar|million|milliard|salaire|prix|argent|payé|coût|fortune", "💰💸🪙💎"), (r"jeu|gaming|console|manette|gta|fortnite|minecraft|stream", "🎮🕹👾⚡"),
    (r"robot|\bia\b|intelligence artificielle|bug|glitch|code|hack|tech|appli|iphone", "🤖💻📱⚡"), (r"film|série|cinéma|netflix|acteur|trailer", "🎬🍿🎥⭐"),
    (r"burger|pizza|frite|poulet|fromage|sauce|recette|manger|bouffe|restaurant|fast.?food|cuisine", "🍔🍟🍕🧀"), (r"sucre|gâteau|chocolat|dessert|glace|donut", "🍩🍫🍰🍦"),
    (r"animal|chien|chat|lion|requin|serpent|éléphant|crocodile", "🦁🦈🐘🐍"), (r"police|voleur|braquage|prison|arrêté|enquête", "🚨🚓🔍🔒"),
    (r"avion|vol\b|aéroport|pilote", "✈🌎☀⏰"), (r"voiture|accident|route|permis", "🚗🏁🚨⚡"), (r"espace|fusée|nasa|lune|planète", "🚀🌙⭐🌎"),
    (r"peur|choc|fou|dingue|incroyable|personne ne|jamais vu|bizarre|étrange|mystère", "😱🤯👀❗"), (r"pourquoi|comment|question|vrai ou faux|secret", "❓🤔💡🔍"),
)
PAR_DEFAUT = "✨⭐🔥💥"


def objets(m, sujet=""):
    """Jusqu'à 4 fichiers d'objets en volume liés au plan : ceux du rédacteur (« objets »), sinon devinés par les mots, sinon rien de triste.
    Téléchargés une fois (banque libre sur GitHub), gardés en cache ; sans réseau, le plan sort simplement sans objets."""
    try: index = json.loads((OBJETS / "index.json").read_text())
    except Exception: return []
    choix = [c for c in str((m or {}).get("objets") or "") if c in index]
    if not choix:
        texte = " ".join(str(v) for k, v in (m or {}).items() if k != "modele" and isinstance(v, (str, int, float))).lower() + " " + str(sujet).lower()
        for motif, em in MOTS_OBJETS:
            if re.search(motif, texte): choix += [c for c in em if c in index and c not in choix]
            if len(choix) >= 4: break
    choix = (choix or [c for c in PAR_DEFAUT if c in index])[:4]
    cache = Path(os.environ.get("SQUABOT_CACHE_OBJETS") or Path.home() / ".cache" / "squabot-objets"); cache.mkdir(parents=True, exist_ok=True)
    out = []
    for c in choix:
        f = cache / (index[c].rsplit("/", 1)[-1])
        if not f.exists() or f.stat().st_size < 2000:
            from urllib.parse import quote
            subprocess.run(["curl", "-s", "-L", "--max-time", "25", "-o", str(f), SOURCE_OBJETS + quote(index[c])], capture_output=True)
        if f.exists() and f.stat().st_size >= 2000 and f.read_bytes()[:4] == b"\x89PNG": out.append(f)
        else: f.unlink(missing_ok=True)
    return out



def page(m, duree, couleur="#ff375f", fond="#0b0b10", image=False, nobjets=0, lieu="", sport_decor="", *, charte=None, volume_cff=False):
    p = {k: v for k, v in m.items() if k not in ("modele", "objets", "decor")}
    p.pop("__charte", None)
    p.pop("volumeCff", None)
    palette = None
    if charte:
        couleur, fond = charte["accent"], charte["encre"]
        roles = ("clair", "accent", "encre", "bandeau", "police_titre", "police_texte")
        palette = {cle: charte[cle] for cle in roles}
        if volume_cff: p["volumeCff"] = 1
    if image: p["__fond"] = 1
    if nobjets: p["__objets"] = nobjets
    if lieu in DECORS: p["__decor"] = lieu
    if lieu == "stade": p["__sport"] = sport_decor or "neutre"
    if m["modele"] in ("verre", "texte3d"): p["texte"] = _lignes(str(p.get("texte") or ""), 8 if m["modele"] == "verre" else 7)
    libs = "".join(f'<script src="{l}"></script>' for l in LIBS.get(m["modele"], ()))
    return ((GABARITS / "page.html").read_text().replace("__LIBS__", libs).replace("__DECOR_JS__", (GABARITS / "decors.js").read_text()).replace("__SCENE__", (GABARITS / f"{m['modele']}.js").read_text()).replace("__PARAMS__", json.dumps(p, ensure_ascii=False).replace("</", "<\\/"))
            .replace("__PALETTE__", json.dumps(palette, ensure_ascii=False).replace("</", "<\\/")).replace("__ACCENT__", couleur).replace("__FOND__", fond).replace("__DUREE__", f"{float(duree):.2f}"))


def rendre(m, duree, sortie, couleur="#ff375f", fond="#0b0b10", image=None, controle=True, sujet="", theme="", sport_defaut="", *, charte=None):
    """Rend le plan 3D en mp4 vertical. → chemin, ou None (le plan retombe alors sur son clip)."""
    from .habillage_html import outil, ICI
    outils = outil()
    if outils is None or (m or {}).get("modele") not in MODELES: return None
    if manque(m):
        print("  plan 3D incomplet, non rendu :", manque(m), flush=True); return None
    nm = outils / "node_modules"
    if not (nm / "three/build/three.module.js").exists():
        print("  plan 3D : three.js absent de l'habillage", flush=True); return None
    projet = Path(sortie).resolve().parent / f"motion3d_{Path(sortie).stem}"; shutil.rmtree(projet, ignore_errors=True); projet.mkdir(parents=True)
    shutil.copy(nm / "gsap/dist/gsap.min.js", projet / "gsap.min.js")
    for f in ("three.module.js", "three.core.js"): shutil.copy(nm / "three/build" / f, projet / f)
    jsm = nm / "three/examples/jsm"                                    # modules d'exemple : texte 3D dans notre police, géométries
    for f in ("loaders/TTFLoader.js", "loaders/FontLoader.js", "libs/opentype.module.js", "geometries/TextGeometry.js", "geometries/RoundedBoxGeometry.js"):
        (projet / "jsm" / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy(jsm / f, projet / "jsm" / f)
    if m["modele"] in LIBS:
        shutil.copy(nm / "d3/dist/d3.min.js", projet / "d3.min.js"); shutil.copy(nm / "topojson-client/dist/topojson-client.min.js", projet / "topojson-client.min.js")
        (projet / "atlas.js").write_text("var ATLAS=" + (nm / "world-atlas/countries-110m.json").read_text() + ";")
    police = next(iter(sorted((ICI / "polices").glob("InterDisplay-Black.otf"))), None) or next(iter(sorted((ICI / "polices").glob("*.ttf"))))
    volume_cff = False
    if charte:
        f_volume = _police_titre(None, projet / "police-volume.ttf", (charte["police_titre"], 900, True))
        with f_volume.open("rb") as f:
            volume_cff = f.read(4) == b"OTTO"
        shutil.copy(ICI / "polices" / charte["police_titre"], projet / "police.otf")
        shutil.copy(ICI / "polices" / charte["police_texte"], projet / "police-texte.otf")
    else:
        shutil.copy(police, projet / "police.otf")
    avec = bool(image) and Path(str(image)).exists()                   # image du clip voisin : fond flouté, le plan 3D reste dans le décor de la vidéo
    if avec: subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(image), "-vf", "scale=540:-2", "-frames:v", "1", str(projet / "fond.jpg")]); avec = (projet / "fond.jpg").exists()
    # 10/12 (essai Yamal, image regardée) : le verre écrit son titre sur la toile de fond ; derrière un décor 3D (tribunes)
    # le titre disparaissait. Ce modèle se rend sans décor : le texte reste lisible à travers la lentille.
    lieu = "" if m["modele"] in SANS_DECOR else decor(theme, sujet, m)
    objs = objets(m, sujet)                                            # ballon, trophée, burger, manette… : le décor parle du sujet
    for i, f in enumerate(objs): shutil.copy(f, projet / f"obj{i}.png")
    (projet / "index.html").write_text(page(m, duree, couleur, fond, avec, len(objs), lieu,
                (sport_defaut if sport_defaut in {n for n, _ in SPORTS} else sport(sujet, sport_defaut)) if lieu == "stade" else "", charte=charte, volume_cff=volume_cff))
    try:
        r = subprocess.run([str(nm / ".bin/hyperframes"), "render", str(projet), "-o", str(Path(sortie).resolve()), "-f", "30", "--quiet"],
                           capture_output=True, text=True, cwd=outils, timeout=900)
    except subprocess.TimeoutExpired:
        print("  plan 3D trop long à rendre : abandonné, le plan garde son clip", flush=True); return None
    if r.returncode != 0 or not Path(sortie).exists():
        print("  plan 3D non rendu :", ((r.stdout or "") + (r.stderr or ""))[-300:], flush=True); return None
    d = deborde(sortie) if controle and not lieu else 0               # avec un décor, le cadrage est mesuré dans la page (sujet seul, sans décor)
    if d:                                                              # le bot juge lui-même son rendu : coupé par le bord = refusé
        print(f"  plan 3D {m['modele']} refusé : un élément est coupé par le bord de l'écran ({d:.0%} du bord)", flush=True)
        Path(sortie).unlink(missing_ok=True); return None
    return Path(sortie)

# 10/12 (première vidéo sortie avec des plans motion : « Étapes clés : lait 30 min, mixer 5 min, cuisson 15 min » — des
# durées que ni la voix ni la source ne donnent ; contrôle : graphique sans rapport, vidéo jetée). Un chiffre montré est un
# chiffre dit ou sourcé : sinon c'est un fait inventé (défaut GRAVE de la règle 2).
CHIFFRES = ("barres", "podium3d", "compteur", "anneau", "liquide", "pieces", "jauge", "versus", "score3d")
_U = "zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize".split()
_AVEC_E = {"quatre", "onze", "douze", "treize", "quatorze", "quinze", "seize", "trente", "quarante", "cinquante", "soixante", "mille"}
_D = {20: "vingt", 30: "trente", 40: "quarante", 50: "cinquante", 60: "soixante", 80: "quatre-vingt"}


def en_lettres(n):
    """Entier 0…999 999 en lettres, comme la voix le dit (« quatre-vingt-quinze »). '' au-delà."""
    n = int(n)
    if n < 0 or n > 999999: return ""
    if n < 17: return _U[n]
    if n < 20: return "dix-" + _U[n - 10]
    if n < 100:
        d, u = (n // 10) * 10, n % 10
        if d in (70, 90): d, u = d - 10, u + 10
        if u == 0: return _D[d] + ("s" if d == 80 else "")
        if u in (1, 11) and d < 80: return f"{_D[d]} et {en_lettres(u)}"
        return f"{_D[d]}-{en_lettres(u)}"
    if n < 1000:
        c, r = divmod(n, 100)
        return ((_U[c] + " ") if c > 1 else "") + "cent" + ("s" if c > 1 and not r else "") + ((" " + en_lettres(r)) if r else "")
    m, r = divmod(n, 1000)
    return ((en_lettres(m) + " ") if m > 1 else "") + "mille" + ((" " + en_lettres(r)) if r else "")


def _nombres(m):
    out = []
    for k in ("valeur", "score_gauche", "score_droite", "g", "d"):
        if m.get(k) is not None: out.append(m[k])
    out += [x[1] for x in (m.get("valeurs") or []) if isinstance(x, (list, tuple)) and len(x) == 2]
    return out


def chiffre_source(x, texte):
    """Ce nombre est-il dit (en lettres) ou écrit (en chiffres) dans le texte ?"""
    try: f = float(str(x).replace(",", ".").replace(" ", ""))
    except ValueError: return True                       # pas un nombre : rien à vérifier
    t = " " + re.sub(r"[\u00a0\u202f]", " ", str(texte).lower()).replace("-", " ") + " "
    t = t.replace("neuvième", "neuf").replace("cinquième", "cinq")                        # ordinaux : « huitième » compte pour huit
    t = re.sub(r"([a-zà-ÿ]+?)i[èe]me", lambda g: g.group(1) + ("e" if g.group(1) + "e" in _AVEC_E else ""), t)
    formes = {(f"{f:g}").replace(".", ","), f"{f:g}"}
    if f == int(f):
        n = int(f); formes |= {str(n), f"{n:,}".replace(",", " "), f"{n:,}".replace(",", ".")}
        mots = en_lettres(n).replace("-", " ")
        if mots and re.search(r"(?<![a-zà-ÿ])" + re.escape(mots).replace("cents", "cents?").replace("vingts", "vingts?") + r"(?![a-zà-ÿ])", t): return True
    return any(re.search(r"(?<![\d,.])" + re.escape(z) + r"(?![\d])", t) for z in formes)


def chiffres_inventes(v, source=""):
    """Retire d'une vidéo les plans motion à chiffres dont un nombre n'est ni dit par la voix ni écrit dans la source.
    → liste des plans retirés (texte court). Un plan déjà vérifié à l'écriture (« verifie ») n'est pas rejoué."""
    dit = " ".join(str(v.get(k) or "") for k in ("script", "titre", "description")) + " " + str(source or "")
    retires, plans = [], []
    def faux(m):
        if not isinstance(m, dict) or m.get("modele") not in CHIFFRES or m.get("verifie"): return False
        ko = [x for x in _nombres(m) if not chiffre_source(x, dit)]
        if ko: retires.append(f"{m.get('modele')} {ko}")
        elif source: m["verifie"] = True
        return bool(ko)
    for p in v.get("plans") or []:
        if not isinstance(p, dict): plans.append(p); continue
        if p.get("visuels"):
            p["visuels"] = [w for w in p["visuels"] if not (isinstance(w, dict) and faux(w.get("motion")))] or p["visuels"][:0]
        if faux(p.get("motion")): p.pop("motion")
        if p.get("visuels") or p.get("motion") or p.get("scene") or p.get("type") in ("titre", "fiche", "compteur", "score") \
                or p.get("fichier") or p.get("recherche") or p.get("prompt") or not retires:
            plans.append(p)
        elif not plans: p["_vide"] = True; plans.append(p)          # premier plan : gardé pour porter le début, repris par le suivant
    if plans and plans[0].get("_vide"):
        vide = plans.pop(0)
        if plans: plans[0]["a"] = vide.get("a", plans[0].get("a"))
    if retires: v["plans"] = plans
    return retires


# 12/12 (créateur : « tes polices, je suis toujours pas satisfait… lettrage maison, 3D, matières, niveau MrBeast ») : le titre
# n'est plus une étiquette plate posée sur l'image mais un objet en volume, éclairé, avec la police et la matière de la chaîne,
# rendu sur fond transparent puis incrusté sur le clip. Essai seulement tant que le créateur n'a pas validé.
TITRES = {"ballon": ("BigShouldersDisplay.ttf", 900, True), "glitch": ("Oxanium.ttf", 800, True),
          "wtf": ("Caprasimo.ttf", None, False), "frigo": ("AlfaSlabOne.ttf", None, True)}     # police, graisse figée, capitales

def _police_titre(style, cible, police=None):
    """Copie la police (celle du style, ou `police` = (fichier, graisse, capitales)) en .ttf lisible par le moteur 3D :
    une police variable est figée à sa graisse forte, un .woff2 est décompressé."""
    from .habillage_html import ICI
    nom, graisse, _ = police or TITRES[style]; src = ICI / "polices" / nom
    try:
        from fontTools.ttLib import TTFont
        f = TTFont(str(src))
        if graisse and "fvar" in f:
            from fontTools.varLib import instancer
            axes = {a.axisTag: a.defaultValue for a in f["fvar"].axes}; axes["wght"] = min(graisse, max(a.maxValue for a in f["fvar"].axes if a.axisTag == "wght"))
            instancer.instantiateVariableFont(f, axes, inplace=True)
        elif "fvar" in f:
            from fontTools.varLib import instancer
            instancer.instantiateVariableFont(f, {a.axisTag: a.defaultValue for a in f["fvar"].axes}, inplace=True)
        try:                                                         # contours superposés (polices variables) : sinon lettres trouées en 3D
            from fontTools.ttLib.removeOverlaps import removeOverlaps
            removeOverlaps(f, ignoreErrors=True)
        except Exception as e:
            print("  titre 3D : contours non fusionnés,", str(e)[:60], flush=True)
        f.flavor = None; f.save(str(cible)); return cible
    except Exception as e:
        print("  titre 3D : police non préparée,", str(e)[:80], flush=True)
    shutil.copy(src, cible); return cible

LIAISON = {"à", "a", "au", "aux", "la", "le", "les", "l'", "de", "du", "des", "d'", "un", "une", "et", "en", "sur", "dans", "pour",
           "par", "avec", "ce", "cet", "cette", "il", "elle", "on", "qui", "que", "ne", "pas", "se", "sa", "son", "ses", "the", "of", "a", "to"}

# 12/12 (Chat, demande 10, vérifié en image) : part de largeur et hauteur d'encre maxi (px sur 1920) selon le nombre de
# lignes ; « o » = titre d'ouverture (il porte la promesse), « m » = titre au milieu (il ne doit pas cacher l'action).
TAILLES = {"ballon": {"o": (0.86, (188, 344, 496)), "m": (0.76, (128, 240, 336))},
           "wtf":    {"o": (0.84, (172, 312, 440)), "m": (0.74, (124, 232, 320))},
           "glitch": {"o": (0.82, (168, 304, 424)), "m": (0.70, (120, 224, 304))},
           "frigo":  {"o": (0.84, (176, 320, 448)), "m": (0.74, (128, 232, 320))}}

def taille_titre(style, n_lignes, ouverture):
    """{"lmax", "hmax"} du titre 3D, ou {} pour un style sans réglage."""
    t = TAILLES.get(style)
    if not t: return {}
    l, h = t["o" if ouverture else "m"]
    return {"lmax": l, "hmax": h[max(1, min(3, n_lignes)) - 1]}

def lignes_titre(texte, fort="", capitales=True):
    """2 ou 3 lignes courtes, le mot fort seul sur la dernière quand c'est possible."""
    mots = str(texte or "").replace("\n", " ").split()
    if capitales: mots = [w.upper() for w in mots]; fort = str(fort or "").upper()
    cle = next((w for w in mots if fort and w.strip(".,!?…:;«»\"'").endswith(fort.strip(".,!?"))), None)
    def vide(ws): return all(w.lower().strip(".,!?…:;«»\"'") in LIAISON for w in ws)
    def deux(ws):                                                  # une ligne si c'est court, sinon la coupe la plus équilibrée
        t = " ".join(ws)
        if len(t) <= 11 or len(ws) < 2: return [t]
        # 12/12 (Chat, demande 10) : jamais une ligne faite seulement de mots de liaison (« À LA » seul mange un tiers du titre)
        k = min(range(1, len(ws)), key=lambda i: (vide(ws[:i]) or vide(ws[i:]), max(len(" ".join(ws[:i])), len(" ".join(ws[i:])))))
        return [" ".join(ws[:k]), " ".join(ws[k:])]
    if len(" ".join(mots)) <= 11: lignes = [" ".join(mots)]            # titre court (« 29 JANVIER ») : une seule ligne, le mot fort en couleur dedans
    elif cle and len(mots) > 1 and mots[-1] is cle:                 # les mots de liaison qui précèdent le mot fort restent avec lui
        k = len(mots) - 1
        while k > 1 and vide(mots[k - 1:k]): k -= 1
        lignes = deux(mots[:k]) + [" ".join(mots[k:])]
        if len(lignes) > 2 and any(len(l) < 5 for l in lignes[:-1]): lignes = deux(mots)   # pas de mot court isolé (« font »)
    else: lignes = deux(mots); cle = cle if cle in lignes else (cle or "")
    return [l for l in lignes if l.strip()], (cle or "")

def projet_titre(style, texte, duree, projet, fort="", haut=None, deja=False, variante=None, police=None, ouverture=True):
    """Écrit le dossier du titre en volume (page, moteur 3D, police). → dossier, ou None si l'outil manque."""
    from .habillage_html import outil
    outils = outil()
    if outils is None or style not in TITRES or not str(texte or "").strip(): return None
    nm = outils / "node_modules"
    if not (nm / "three/build/three.module.js").exists(): return None
    projet = Path(projet); shutil.rmtree(projet, ignore_errors=True); projet.mkdir(parents=True)
    shutil.copy(nm / "gsap/dist/gsap.min.js", projet / "gsap.min.js")
    for f in ("three.module.js", "three.core.js"): shutil.copy(nm / "three/build" / f, projet / f)
    jsm = nm / "three/examples/jsm"
    for f in ("loaders/TTFLoader.js", "loaders/FontLoader.js", "libs/opentype.module.js", "geometries/TextGeometry.js", "geometries/RoundedBoxGeometry.js", "environments/RoomEnvironment.js"):
        (projet / "jsm" / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy(jsm / f, projet / "jsm" / f)
    shutil.copy(GABARITS / "modules" / "plaque.js", projet / "plaque.js")
    _police_titre(style, projet / "police_titre.ttf", police)
    lignes, cle = lignes_titre(texte, fort, (police or TITRES[style])[2])
    p = {"style": style, "lignes": lignes, "fort": cle}
    if haut is not None: p["haut"] = float(haut)
    v = dict(taille_titre(style, len(lignes), ouverture)); v.update(variante or {})   # une variante peut imposer sa taille
    if v: p["v"] = v                                                 # matière (couleurs, métal, lueur) et taille
    if deja: p["deja"] = 1                                           # première image du Short : le titre y est déjà, entier
    (projet / "index.html").write_text((GABARITS / "titre.html").read_text().replace("__PARAMS__", json.dumps(p, ensure_ascii=False).replace("</", "<\\/"))
                                       .replace("__DUREE__", f"{float(duree):.2f}"))
    return projet

def titre(style, texte, duree, sortie, fort="", haut=None, deja=False, variante=None, police=None, ouverture=True):
    """Rend le titre en volume sur fond transparent (.mov). → chemin, ou None (le plan garde alors son titre plat)."""
    from .habillage_html import outil
    sortie = Path(sortie).resolve().with_suffix(".mov")
    if shutil.disk_usage(sortie.parent).free < 1.5e9:               # le rendu transparent écrit de gros fichiers temporaires
        print("  titre 3D sauté : moins de 1,5 Go libres sur le disque", flush=True); return None
    projet = projet_titre(style, texte, duree, sortie.parent / f"titre3d_{sortie.stem}", fort, haut, deja, variante, police, ouverture)
    if projet is None: return None
    outils = outil()
    try:
        r = subprocess.run([str(outils / "node_modules/.bin/hyperframes"), "render", str(projet), "-o", str(sortie), "-f", "30", "--format", "mov", "--quiet"],
                           capture_output=True, text=True, cwd=outils, timeout=900)
    except subprocess.TimeoutExpired:
        print("  titre 3D trop long à rendre : le plan garde son titre plat", flush=True); return None
    if r.returncode != 0 or not sortie.exists():
        print("  titre 3D non rendu :", ((r.stdout or "") + (r.stderr or ""))[-300:], flush=True); return None
    shutil.rmtree(projet, ignore_errors=True)
    return sortie

def incruster(clip, titres, sortie):
    """Pose les titres transparents [(mov, début en s)] sur la vidéo, en une seule passe (son gardé). → chemin ou None."""
    titres = [(m, d) for m, d in titres if m and Path(m).exists()]
    if not titres: return None
    cmd, fl, av = ["ffmpeg", "-loglevel", "error", "-y", "-i", str(clip)], [], "0:v"
    for k, (m, d) in enumerate(titres, 1):
        cmd += ["-itsoffset", f"{float(d):.2f}", "-i", str(m)]
        fl.append(f"[{k}:v]scale=1080:1920,format=yuva444p[t{k}];[{av}][t{k}]overlay=0:0:eof_action=pass:format=auto[v{k}]"); av = f"v{k}"
    r = subprocess.run(cmd + ["-filter_complex", ";".join(fl), "-map", f"[{av}]", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                              "-pix_fmt", "yuv420p", "-c:a", "copy", str(sortie)], capture_output=True, text=True)
    if r.returncode != 0 or not Path(sortie).exists():
        print("  titre 3D non incrusté :", (r.stderr or "")[-200:], flush=True); return None
    for m, _ in titres: Path(m).unlink(missing_ok=True)              # fichier transparent très lourd : inutile une fois collé
    return Path(sortie)

def hauteur_libre(fond, debut, duree, bloc=0.26):
    """Carte de l'image : où poser le titre (fraction `haut`, 0.3 = tiers haut) pour ne couvrir ni visage ni action.
    Trois images du plan sont regardées ; la bande la moins occupée gagne, le haut à égalité. None si rien n'est mesurable."""
    try:
        import cv2
        from . import placement
        cap = cv2.VideoCapture(str(fond)); fps = cap.get(cv2.CAP_PROP_FPS) or 30; boites, tetes, ecrits = [], [], []
        for t in (debut + 0.1, debut + duree / 2, debut + duree - 0.2):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(max(0, t) * fps)); ok, fr = cap.read()
            if not ok: continue
            b = placement.sujets(fr); boites += b; tetes += [(x1, y1, x2, y1 + (y2 - y1) * 0.35) for (x1, y1, x2, y2) in b]
            H_, W_ = fr.shape[:2]
            frac = lambda r: [(x / W_, y / H_, (x + w) / W_, (y + h) / H_) for (x, y, w, h) in r]
            tetes += frac(placement.visages(fr))                           # vrais visages
            ecrits += [q for q in frac(placement.textes(fr)) if (q[2] - q[0]) > 0.25]     # gros textes déjà dans le clip (pas les filigranes)
        cap.release()
        if not boites and not ecrits: return None
        choix = []
        for haut in (0.3, -0.2):                                       # tiers haut, ou tiers bas (au-dessus des boutons de YouTube, hors des sous-titres du milieu)
            c = 0.5 - haut; a, b = c - bloc / 2, c + bloc / 2
            choix.append((placement.couverture(boites, a, b) + 1.5 * placement.couverture(tetes, a, b) + 1.5 * placement.couverture(ecrits, a, b), haut))
        mini = min(c for c, _ in choix)
        return next(h for c, h in choix if c <= mini + 0.04)
    except Exception:
        return None

# Matières validées par le créateur (12/12) : la 1re (None) est celle du gabarit ; le bot choisit selon la couleur du clip.
VARIANTES = {
    "glitch": [None, {"deg": [["#ff8ae6", "#39f5ff"], ["#fff36b", "#ff7a00"]], "cote": [0x5a2ad8, 0xb83a00], "r0": [.9, .1],
                      "trait": "#12052e", "lueur": 1}],
    "wtf": [None, {"deg": [["#ff9fd6", "#ff3d9a"], ["#d9ff4a", "#7bd600"]], "cote": [0xc21870, 0x4f9900], "trait": "#4a0630"},
            {"deg": [["#b6ff3a", "#2fb800"], ["#d39bff", "#7a22e0"]], "cote": [0x1f7a00, 0x4a12a0], "trait": "#0d2e00"}],
    "ballon": [None, {"deg": [["#fff3b0", "#e09a00"], ["#ffffff", "#c9d6ee"]], "cote": [0x8a5200, 0x33405e], "r0": [.85, .2],
                      "trait": "#1a0f00"}],
    "frigo": [None, {"deg": [["#ff5a3a", "#c21400"], ["#ffe04a", "#ffae00"]], "cote": [0x8a0c00, 0xc27a00], "r0": [0, .14],
                     "trait": "#3a0500"}],
}
TEINTES = {"glitch": ["#dfe6f5", "#39f5ff"], "wtf": ["#b48cff", "#ffb23a"], "ballon": ["#dfe6f5", "#ffb40d"],
           "frigo": ["#f8e4c6", "#f07a17"]}   # couleurs des faces du gabarit (variante None)

def _rvb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def couleur_zone(fond, debut, haut):
    """Couleur moyenne (r, v, b) de la bande où ira le titre, ou None."""
    y = max(0.0, min(0.64, 0.5 - (0.3 if haut is None else haut) - 0.18))
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{float(debut) + 0.4:.2f}", "-i", str(fond), "-frames:v", "1",
                        "-vf", f"crop=iw:ih*0.36:0:ih*{y:.3f},scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    return tuple(r.stdout[:3]) if r.returncode == 0 and len(r.stdout) >= 3 else None

def choisir_variante(style, zone=None, rang=0):
    """Matière la plus lisible sur ce clip : celle dont les faces sont les plus loin de la couleur du fond ; à écart
    proche (ou sans mesure), on alterne d'un titre à l'autre pour ne pas se répéter."""
    choix = VARIANTES.get(style)
    if not choix: return None
    if zone is None: return choix[rang % len(choix)]
    def ecart(v):
        faces = [c for paire in v["deg"] for c in paire] if v else TEINTES.get(style, ["#ffffff"])
        return min(sum((a - b) ** 2 for a, b in zip(_rvb(c), zone)) ** 0.5 for c in faces)
    notes = [ecart(v) for v in choix]; mieux = max(notes)
    bons = [k for k, n in enumerate(notes) if n >= mieux - 25]
    return choix[bons[rang % len(bons)]]

# 12/12 : le style de titre est l'identité de la chaîne, lue dans sa fiche (clé marque, niche.marque).
MAX_TITRES = 3                                                         # ~50 s de calcul par titre

def variante_charte(c):
    """Matière du titre transparent : aucune palette d'essai étrangère à la charte."""
    return {"acc":c["accent"], "trait":c["encre"], "cote":[c["encre"], c["bandeau"]],
            "deg":[[c["clair"], c["clair"]], [c["accent"], c["bandeau"]]],
            "emis":[c["encre"], c["accent"]], "face":.13, "ei":.19}


def preparer_titres(v, plans, dossier, fond=None):
    """Essai (SQUABOT_ESSAI_STYLE) : rend en volume l'accroche et jusqu'à 2 autres titres ; le plan reçoit `_titre3d` et
    l'habillage ne pose plus son titre plat. Sans effet hors essai ou si le rendu échoue."""
    import os
    from . import niche
    style = niche.marque(v.get("compte"))
    if not os.environ.get("SQUABOT_ESSAI_STYLE") or not style: return []
    from .habillage_html import charte_motion
    charte = charte_motion(v.get("compte")) if v.get("compte") else None
    faits = []
    for i, p in enumerate(plans):
        if len(faits) >= MAX_TITRES: break
        if p.get("_doublon"): continue
        txt = p.get("texte") or (p.get("grand") if p.get("type") == "titre" else "")
        if not txt or p.get("type") in ("fiche", "compteur", "score", "numero") or p.get("_y3d"): continue
        debut = float(p.get("_debut") or 0); duree = max(1.2, min(2.8, float(p.get("_fin") or debut + 2.6) - debut))
        cles = [str(c) for c in (v.get("mots_cles") or [])]
        fort = next((w.strip(".,!?…:;«»") for w in str(txt).split() if any(c.lower() == w.strip(".,!?…:;«»").lower().split("'")[-1] for c in cles)), "") or next((w.strip(".,!?…:;«»") for w in str(txt).split() if any(ch.isdigit() for ch in w)), "") or max(str(txt).split(), key=len).strip(".,!?…:;«»")     # à défaut de mot-clé : le chiffre, sinon le mot le plus long
        yt = p.get("_y_titre"); haut = (960 - (float(yt) + 260)) / 1920 if yt else None
        if haut is None and fond: haut = hauteur_libre(fond, debut, duree)
        zone = couleur_zone(fond, debut, haut) if fond else None
        mov = titre(style, txt, duree, Path(dossier) / f"titre3d_{i}", fort=fort, haut=haut, deja=debut < 0.1,
                    variante=variante_charte(charte) if charte else choisir_variante(style, zone, len(faits)),
                    police=(charte["police_titre"], 900, TITRES[style][2]) if charte else None,
                    ouverture=not faits and debut < 1.0)
        if mov:
            from .qualite import rectangle_calque
            x, y, r, b = rectangle_calque(mov, 1080, 1920)
            # En cas de collision, laisser le titre HTML déplaçable prendre le relais.
            if any(x < droite and r > gauche and y < bas + 20 and b > haut_visage - 20
                   for q in plans if q.get("_debut", 0) < debut + duree and q.get("_fin", 0) > debut
                   for gauche, haut_visage, droite, bas in q.get("_visages", [])):
                continue
            p["_titre3d"] = str(mov)
            p["_titre3d_bande"] = (debut, debut + duree, y, b)
            p["_titre3d_x"] = (x, r)
            faits.append((mov, debut))
    if faits: print(f"  titres en volume : {len(faits)} rendu(s)", flush=True)
    return faits
