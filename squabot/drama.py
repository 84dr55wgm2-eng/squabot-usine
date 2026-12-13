"""Frigodrama en pilote automatique (créateur, 04/12 : « on peut le faire »).

Une série par chaîne drama (data/series/<chaîne>.json, la « bible ») : mêmes persos d'un épisode à l'autre (fiches
dessinées une fois, réutilisées), arcs de 3 à 5 épisodes qui se suivent (rappel 2 s au début, suspense à la fin),
puis nouvel arc avec la même bande.

Chaque épisode avance tout seul (python -m squabot drama tour, lancé par le cœur toutes les 2 h) :
    écrit (statut « dessins ») → dessins Cloudflare (fiches copiées) → « a_fabriquer » (voix + montage plans fixes,
    fabriquer.yml) → « prete » → clips H3 (drama-h3.yml, Kaggle puis relais) → video_h3.mp4.
Secours (jamais de jour vide) : si les clips H3 ne sont pas là 3 h avant le créneau, la version plans fixes part
(publier.attend_h3). Leçons appliquées dès l'écriture : le perso qui parle est à l'image (parleur-hors-champ).
"""
import datetime as dt, json, re, shutil, unicodedata
from pathlib import Path
from . import config

PARIS = dt.timezone(dt.timedelta(hours=1))
THEME = "drama-objets"
VOIX_HOMMES = ["Charon", "Puck", "Orus", "Fenrir", "Algenib", "Iapetus", "Umbriel", "Enceladus", "Algieba", "Schedar"]
VOIX_FEMMES = ["Kore", "Aoede", "Leda", "Zephyr", "Despina", "Callirrhoe", "Autonoe", "Erinome", "Laomedeia", "Vindemiatrix"]
EDGE = {"homme": "fr-FR-HenriNeural", "femme": "fr-FR-DeniseNeural"}
MOTS_MIN, MOTS_MAX = 105, 185
# 05/12 : méthode des ateliers chinois de courts dramas (OnlyShot, ai-manju-skills, MIT), adaptée aux Shorts de 45-75 s
CHUTES = ("verite-coupee", "danger-imminent", "nouveau-perso", "replique-coupee", "gros-plan-fige", "revanche", "boucle")
CLICHES = ("amnés", "amnes", "faux mort", "fausse mort", "jumeau", "jumelle", "depuis trente ans", "depuis 30 ans",
           "héritage secret", "c'était un rêve", "tout ça n'était qu'un rêve")           # ≈ 45 à 75 s de dialogue
PLANS_MIN, PLANS_MAX = 14, 30
HORS_CHAMP_MAX = 0.25                   # au plus 1 plan sur 4 où celui qui parle n'est pas dessiné


def _slug(t):
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40] or "episode"


APPARENCE = re.compile(r"\b(glasses|sunglasses|wearing|wears|vest|suit|cardigan|sweater|hair|bun|tie|dress|jacket|shirt|blouse|"
                       r"moustache|mustache|beard|outfit|clothes|trousers|pants|slippers|necklace|chain)\b", re.I)
CADRAGE = {"gros plan": "medium close-up, head and shoulders, of", "plan moyen": "medium shot, waist up, of",
           "plan large": "wide shot, full scene, of"}


def nom_fiche(fiche):
    """« an elderly anthropomorphic potato man: … » → « potato man »."""
    m = re.match(r"an? (?:[a-z]+ )*?anthropomorphic ([a-z ]+?)(?::|,)", fiche or "")
    return m.group(1).strip() if m else ""


def tete(fiche):
    """La phrase de la fiche qui dit la tête (« his whole head is a real brown potato with tiny sprouts… ») : rappelée
    dans chaque gros plan, sinon le modèle redessine une tête humaine (ananas, 02/12)."""
    m = re.search(r"(?:his|her) whole head is [^,]+", fiche or "")
    return m.group(0) if m else ""


def fiche_de(p):
    """Fiche d'un nouveau perso, assemblée par le code au même format que les autres (nom repérable, phrase de la tête
    rappelée dans chaque plan, corps entier de face sur fond gris pour servir de référence)."""
    if p.get("fiche") and nom_fiche(p["fiche"]) and tete(p["fiche"]): return p["fiche"]
    il = "her" if p.get("genre") == "femme" else "his"
    nom = re.sub(r"[^a-z ]", "", str(p.get("nom_anglais") or "food character").lower()).strip()
    age = p.get("age", "middle-aged")
    return (f"{'an' if age[:1] in 'aeiou' else 'a'} {age} anthropomorphic {nom}: {il} whole head is {p.get('tete', 'a real ' + nom.split()[0])}, "
            f"{p.get('visage', 'big expressive Pixar eyes')}, adult {'woman' if p.get('genre') == 'femme' else 'human'} body"
            f"{', ' + il + ' hands and neck are ' + p['peau'] + ', no human skin' if p.get('peau') else ''}, "
            f"{p.get('tenue', 'simple clothes')}, character design reference, single full body standing front view, neutral pose, "
            "plain light grey studio background")


def evoluer(fiche, tenue):
    """Même perso (tête, visage, corps), nouvelle tenue : seule la partie vêtements de la fiche change."""
    m = re.search(r"(adult (?:human|woman|man)(?: body)?, )(.*?)(, character design reference)", fiche or "")
    if not m: return None
    return fiche[:m.start(2)] + tenue.strip().rstrip(".") + fiche[m.end(2):]


# 05/12 (créateur : « les mains sont vraiment déformées », juge Poire) : chaque dessin demande des mains de dessin animé
# simples et nettes ; le contrôle IA les regarde (controle.py).
MAINS = ("clean simple Pixar cartoon hands with exactly four fingers each, well-formed fingers, no extra, missing or "
         "merged fingers, hands relaxed or holding a prop")


# 06/12 (créateur : « M. Ananas… je n'ai pas compris ; le juge Pastèque, je ne comprends pas son visage ») : le modèle
# collait un visage HUMAIN réaliste sur le fruit (masque d'ananas sur une tête barbue, vieil homme incrusté dans la
# pastèque). Le visage est dessiné SUR le fruit, en dessin animé, sans nez ni peau humaine.
# Design A choisi sur image (06/12) : tête-fruit, cou et mains de la même peau que le fruit (plus d'effet « masque »).
VISAGE_FRUIT = ("the face is a simple cartoon face drawn directly on the fruit skin itself: big round glossy Pixar eyes "
                "and an expressive cartoon mouth, no human nose, not a mask, not a realistic human face; the neck and hands "
                "have the same skin texture and color as the fruit, no human skin anywhere, Pixar 3D animated movie style")
VISAGE_COURT = ("cartoon faces drawn directly on the fruit skin, no human nose, necks and hands the same texture as their fruit, "
                "no human skin anywhere")


def avec_visage(fiche):
    return fiche if not fiche or "drawn directly on the fruit skin" in fiche else f"{fiche}, {VISAGE_FRUIT}"


def composer(plan, lieux, persos):
    """Prompt d'image d'un plan, assemblé par le code (pas par l'IA) : cadrage + action + lieu fixe de l'épisode +
    rappel de la tête des persos + « mêmes persos que les références ». Jamais de fond de studio."""
    cad = CADRAGE.get(str(plan.get("cadrage", "")).lower(), CADRAGE["gros plan"])
    noms = [persos[n] for n in plan.get("persos") or [] if n in persos]
    tetes = "; ".join(t for t in (tete(p.get("fiche")) for p in noms) if t)
    # 06/12 (créateur : « la couleur de peau des persos doit correspondre à la couleur du fruit ») : couleur écrite
    # en toutes lettres pour chaque perso, « même couleur que le fruit » ne suffisait pas (mains roses)
    peaux = "; ".join(f"the {nom_fiche(p.get('fiche'))} has {p['peau']} hands and neck" for p in noms if p.get("peau"))
    if peaux: tetes = f"{tetes}; {peaux}" if tetes else peaux
    meme = ("same characters as in the reference images" if len(noms) > 1 else "same character as in the reference image") if noms else ""
    return ", ".join(x for x in (f"{cad} {plan['action'].rstrip('. ')}", f"in {lieux[plan['lieu']].rstrip('. ')}", tetes,
                                 "rich detailed cinematic environment behind them, not a studio backdrop, not a plain background",
                                 VISAGE_COURT if noms else "", meme, MAINS) if x)


def _fbible(cid): return config.RACINE / "data" / "series" / f"{cid}.json"


def bible(cid):
    f = _fbible(cid)
    return json.loads(f.read_text()) if f.exists() else None


def sauver_bible(cid, b):
    f = _fbible(cid); f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(b, ensure_ascii=False, indent=1))


def comptes_drama():
    return {cid: c for cid, c in config.comptes().items() if c.get("theme") == THEME}


def _videos(cid):
    out = []
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json")):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("compte") == cid: v.setdefault("id", f.parent.name); out.append(v)
    return out


# ---------------------------------------------------------------- écriture ---------------------------------------

def _consigne(cid, b, n_ep, creneau):
    from . import lecons
    recette = (config.RACINE / "docs" / "recette-drama-objets.md")
    recette = recette.read_text()[:7000] if recette.exists() else ""
    persos = "\n".join(f"- {k} : {p['qui']} (voix : {p['voix']['jeu']})" for k, p in b["persos"].items())
    eps = b.get("episodes") or []
    arc = b.get("arc") or {}
    passe = "\n".join(f"  Épisode {e['n']} « {e['titre']} » : {e['resume']} FIN : {e['suspense']}"
                      for e in [e for e in eps if not e.get("rejete")][-6:])      # un épisode jeté n'est pas « sorti »
    nouvel_arc = not (arc and arc.get("episode", 0) < arc.get("longueur", 4))
    prevu = next((e for e in arc.get("plan") or [] if int(e.get("n", 0)) == arc.get("episode", 0) + 1), None) if not nouvel_arc else None
    suite = (f"C'est l'épisode {arc.get('episode', 0) + 1} de l'arc « {arc.get('nom', '')} » (arc de {arc.get('longueur', 4)} épisodes). "
             f"Il reprend EXACTEMENT là où le précédent s'arrête."
             + (f" Idée absurde de l'arc : {arc['regle']}." if arc.get("regle") else "")
             + (f" Événement prévu pour cet épisode : {prevu.get('evenement')} — fin prévue : {prevu.get('fin')}." if prevu else "")
             if not nouvel_arc else
             "L'arc précédent est fini : commence un NOUVEL arc (nouvelle situation, même bande de persos, 3 à 5 épisodes). "
             "Écris d'abord son PLAN (« plan_arc ») : pour chaque épisode, un événement NOUVEAU et sa fin, de plus en plus fou "
             "(« regle_du_monde » : facultatif, l'idée absurde de départ).")
    try: regles = lecons.regles("ecriture,montage")            # 12/12 : toutes les leçons, plus seulement les 2 500 premiers caractères
    except Exception: regles = ""
    return f"""Tu écris l'épisode {n_ep} de la série « {b['serie']} » (chaîne YouTube Shorts {cid}), pour le {creneau}.

RECETTE DE LA CHAÎNE (à respecter) :
{recette}

PERSONNAGES RÉCURRENTS (garde-les ; tu peux en ajouter UN nouveau au plus) :
{persos}

ÉPISODES DÉJÀ SORTIS :
{passe or '  (aucun)'}

{suite}

LEÇONS DÉJÀ APPRISES (règles absolues, jamais de régression) :
{regles}

FORMAT DE L'ÉPISODE :
- Dialogue en français oral, 15 à 20 répliques de 6 à 12 mots, {MOTS_MIN} à {MOTS_MAX} mots au total (45 à 75 s) : compte-les.
- Réplique 1 = rappel éclair de l'épisode précédent dit par un perso (une phrase, pas de narrateur), sauf 1er épisode d'arc.
- 05/12 (créateur : « l'épisode 2 c'est la même histoire repostée ») : chaque épisode raconte un NOUVEL événement qui fait
  avancer l'histoire (lieu nouveau, retournement nouveau). Jamais de flashback qui rejoue une scène déjà montrée, jamais la
  même situation redite. Le TITRE annonce ce nouvel événement avec d'autres mots que les titres déjà sortis (pas le même
  sujet répété : « loyer », « loyer », « loyer » = refusé).
- Au moins 2 moments absurdes « WTF » lisibles en une image ; la dernière réplique = suspense qui donne envie de la suite
  (sauf dernier épisode d'arc : chute « QUOI ?! »).
- Tout public : pas de mineurs, pas de gore, pas de marque, pas de célébrité.
- {PLANS_MIN} à {PLANS_MAX} plans. Chaque plan commence au mot « a » (2 à 4 premiers mots EXACTS d'un passage du
  dialogue, dans l'ordre). Dans chaque plan, celui qui PARLE doit être dans « persos » (dessiné à l'image) : on ne voit
  jamais bouger la bouche d'un autre. 60 % de gros plans de visage (« medium close-up, head and shoulders »).
- Lieux : 2 à 4 lieux pour tout l'épisode (« lieux »), décrits EN ANGLAIS avec précision (endroit, époque, lumière,
  météo), réutilisés d'un plan à l'autre pour que le décor reste le même.
- Pour chaque plan : « cadrage » (gros plan / plan moyen / plan large), « lieu » (une clé de « lieux »), « action » EN
  ANGLAIS : ce que font les persos à l'image et leur émotion, en les nommant comme dans leur fiche (« the potato man »,
  « the pineapple man »…). JAMAIS leur apparence (vêtements, lunettes, cheveux, couleurs) : la fiche s'en charge,
  sinon le perso change d'allure. Tout perso nommé dans l'action doit être dans « persos ».
- Un perso peut ÉVOLUER pour de bon (« evolution ») si l'histoire le change (ruiné → haillons, promu → costume) : sa
  nouvelle allure reste ensuite dans tous les épisodes suivants. Un seul changement par épisode, jamais gratuit.
- 1 image impossible (WTF) au moins : décrite clairement dans l'action, lisible en une image.

MÉTHODE COURT-DRAMA (ateliers chinois de 短剧, chiffres de leurs plateformes ; 05/12) :
- 0-3 s : la 1re réplique et le 1er plan sont DÉJÀ un choc : geste extrême (frapper la table, claquer une porte, jeter un
  objet), contraste énorme, ou déclaration de guerre. Jamais un plan calme, jamais une explication.
- Premier coup d'éclat avant 10 s ; ensuite au moins 3 retournements ou coups d'éclat par minute.
- Chaque réplique ≤ 12 mots, avec UN but : faire avancer, montrer un caractère ou créer le conflit. On MONTRE par un geste
  au lieu d'expliquer (« il est furieux » → il renverse la table). Pas de monologue intérieur. Deux persos ne
  s'échangent pas plus de 3 répliques de suite : un 3e entre ou l'action coupe.
- Chaque réplique a un « ton » en français (en hurlant, en sanglotant, en chuchotant, en ricanant, paniqué, solennel…) :
  la voix le joue.
- Chaque « action » de plan contient un MOUVEMENT visible (slams, jumps back, points, throws, falls, runs…) : la vidéo
  doit bouger, jamais deux persos figés qui se regardent.
- BRAINROT (créateur, 05/12) : on ne cherche PAS de logique. L'histoire est volontairement illogique, « ça n'a pas de
  sens » : c'est le but. L'absurde vient de la nature d'aliment des persos, traitée comme une chose normale et cruelle :
  un ananas qui doit manger ses propres pépins pour grandir, quelqu'un qui séquestre une orange pour vendre de la
  limonade pressée avec SON jus, se faire éplucher, mixer, mettre au frigo, pourrir, germer, finir en salade… Plus
  c'est absurde et assumé avec sérieux, mieux c'est. Seule exigence : lisible en une image (qui fait quoi à qui).
- Anti-clichés interdits : amnésie, faux mort, jumeaux, « j'attends ce jour depuis 30 ans », héritage secret, « c'était un rêve ».
- Fin (« chute ») : une des formes qui font rester — verite-coupee (la vérité à moitié dite, coupé), danger-imminent,
  nouveau-perso (quelqu'un entre, on voit son visage), replique-coupee (« En fait, je… »), gros-plan-fige, et en fin
  d'arc : revanche ou boucle vers la 1re réplique.

Réponds en JSON seulement :
{{"titre": "titre YouTube accrocheur (≤ 70 caractères, 1 émoji max)",
 "description": "2 phrases, finit par « Histoire inventée, personnages originaux. »",
 "resume": "l'épisode en 1 phrase", "suspense": "ce qui reste en suspens (1 phrase)",
 "arc": {{"nom": "nom court de l'arc", "longueur": 4}},
 "regle_du_monde": "1 phrase (nouvel arc seulement, sinon null)",
 "plan_arc": null ou [{{"n": 1, "evenement": "ce qui arrive de NOUVEAU", "fin": "comment il finit"}}] (nouvel arc seulement, 3 à 5 épisodes),
 "chute": "verite-coupee|danger-imminent|nouveau-perso|replique-coupee|gros-plan-fige|revanche|boucle",
 "nouveau_perso": null ou {{"NOM": {{"qui": "description française courte", "genre": "homme|femme", "jeu": "comment il parle",
   "nom_anglais": "watermelon judge", "age": "elderly|middle-aged|young", "tete": "a real giant watermelon with dark green striped rind (EN ANGLAIS, la matière de la tête)",
   "visage": "big stern Pixar eyes, bushy eyebrows (EN ANGLAIS)", "peau": "green watermelon-rind coloured (EN ANGLAIS : couleur de la peau des mains et du cou = couleur du fruit)", "tenue": "black judicial robe with a white jabot (EN ANGLAIS, couleurs précises)"}}}},
 "evolution": null ou {{"NOM": {{"tenue": "nouvelle tenue EN ANGLAIS (couleurs précises)", "pourquoi": "ce qui l'a changé dans l'histoire"}}}},
 "dialogue": [{{"qui": "NOM", "dit": "…", "ton": "en hurlant"}}],
 "lieux": {{"cle": "english detailed location, time of day, lighting"}},
 "plans": [{{"a": "premiers mots", "persos": ["NOM"], "cadrage": "gros plan", "lieu": "cle", "action": "english: what they do, emotion"}}]}}"""


def _n(w): return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", w.lower()).encode("ascii", "ignore").decode())


def trouver(mots, a, depuis=0):
    """Indice du mot où commence « a » dans le script, à partir de `depuis` (tolère ponctuation, accents, casse, et
    un 1er mot raté). None si introuvable."""
    cible = [_n(w) for w in a.split() if _n(w)][:4]
    norm = [_n(w) for w in mots]
    if not cible: return None
    def cherche(c, decal=0):
        for k in range(max(depuis, decal), len(norm) - len(c) + 1):
            if norm[k:k + len(c)] == c: return k - decal
    for n in sorted({len(cible), min(2, len(cible))}, reverse=True):
        k = cherche(cible[:n])
        if k is not None: return k
    if len(cible) >= 3:                           # 1er mot raté : on cale sur les 2 suivants
        k = cherche(cible[1:3], 1)
        if k is not None: return k
    return cherche(cible[:1])


def sans_apparence(a):
    """Retire de l'action les bouts qui décrivent l'apparence (la fiche du perso s'en charge)."""
    mot = APPARENCE.pattern[2:].rstrip("\\b").rstrip(")") + ")"
    a = re.sub(r"\b(?:in|with|wearing|in his|in her|with his|with her)\s+(?:his |her |their |a |an |the )?(?:[\w-]+\s){0,2}"
               + mot + r"s?\b", "", a, flags=re.I)
    a = re.sub(r"\s*,\s*(?:,\s*)+", " ", a)
    if not APPARENCE.search(a): return re.sub(r"\s{2,}", " ", a).strip(" ,.")
    morceaux = [m for m in re.split(r",\s*|\s+and\s+|\s+while\s+", a) if m.strip()]
    garde = [m for m in morceaux if not APPARENCE.search(m)]
    if not garde:                                   # « takes off his sunglasses » : on retire juste l'objet
        a = re.sub(r"\b(?:his|her|their|the|a|an)\s+(?:[\w-]+\s){0,2}" + mot + r"s?\b", "", a, flags=re.I)
        a = re.sub(r"\b" + mot + r"s?\b", "", a, flags=re.I)
        return re.sub(r"\s{2,}", " ", a).strip(" ,.")
    return re.sub(r"\s{2,}", " ", (" and ".join(garde) if garde else a)).strip(" ,.")


def reparer(ep, b):
    """05/12 (essais gâchés sur des détails : « ANanas », 31 plans, « suit » dans une action) : ce qui est mécanique est
    corrigé ici, les essais de l'IA servent à l'histoire."""
    persos = list(b["persos"]) + list((ep.get("nouveau_perso") or {}).keys())
    haut = {_n(n): n for n in persos}
    for l in ep.get("dialogue") or []:
        q = str(l.get("qui", ""))
        if q not in persos and _n(q) in haut: l["qui"] = haut[_n(q)]
    for p in ep.get("plans") or []:
        p["persos"] = [haut.get(_n(str(q)), q) for q in p.get("persos") or []]
        if p.get("action") and APPARENCE.search(str(p["action"])): p["action"] = sans_apparence(str(p["action"]))
    # plans remis dans l'ordre du dialogue (essais ratés pour un plan cité trop tôt)
    mots = " ".join(str(l.get("dit", "")) for l in ep.get("dialogue") or []).split()
    pl = ep.get("plans") or []
    pos = [trouver(mots, str(p.get("a", "")), 0) for p in pl]
    if all(k is not None for k in pos) and pos != sorted(pos):
        ep["plans"] = [p for _, _, p in sorted(zip(pos, range(len(pl)), pl), key=lambda t: (t[0], t[1]))]
    if len(ep.get("plans") or []) > PLANS_MAX: ep["plans"] = ep["plans"][:PLANS_MAX]
    return ep


def valider(ep, b):
    """Liste des problèmes (vide = bon). Mêmes règles que la consigne, vérifiées pour de vrai."""
    pb = []
    reparer(ep, b)
    persos = set(b["persos"]) | set((ep.get("nouveau_perso") or {}).keys())
    noms = {n: nom_fiche(p.get("fiche") or fiche_de(p)) for n, p in {**b["persos"], **(ep.get("nouveau_perso") or {})}.items()}
    if not 2 <= len(ep.get("lieux") or {}) <= 5: pb.append("il faut 2 à 4 lieux")
    if len(ep.get("nouveau_perso") or {}) > 1: pb.append("un seul nouveau perso par épisode")
    dia = ep.get("dialogue") or []
    if not 8 <= len(dia) <= 22: pb.append(f"{len(dia)} répliques (il en faut 15 à 20)")
    inconnus = {l.get("qui") for l in dia} - persos
    if inconnus: pb.append(f"persos inconnus dans le dialogue : {sorted(inconnus)}")
    mots = sum(len(str(l.get("dit", "")).split()) for l in dia)
    if not MOTS_MIN <= mots <= MOTS_MAX: pb.append(f"{mots} mots (il en faut {MOTS_MIN} à {MOTS_MAX})")
    plans = ep.get("plans") or []
    if not PLANS_MIN <= len(plans) <= PLANS_MAX: pb.append(f"{len(plans)} plans (il en faut {PLANS_MIN} à {PLANS_MAX})")
    script = " ".join(str(l.get("dit", "")) for l in dia)
    mots = script.split()
    qui_mot = [l.get("qui") for l in dia for _ in str(l.get("dit", "")).split()]
    # 05/12 (5 essais ratés de suite : « C'est un mensonge » cité mais absent du dialogue) : un plan dont les mots ne sont
    # pas dans le dialogue est retiré (l'image d'avant reste) s'il en reste assez ; sinon l'IA doit corriger.
    perdus = [p for p in plans if trouver(mots, str(p.get("a", "")), 0) is None]
    if perdus and len(perdus) <= 3 and len(plans) - len(perdus) >= PLANS_MIN:
        print(f"  {len(perdus)} plan(s) aux mots absents du dialogue retiré(s) : {[p.get('a') for p in perdus]}", flush=True)
        plans = ep["plans"] = [p for p in plans if p not in perdus]
    pos, hors, debuts = 0, 0, []
    for p in plans:
        k = trouver(mots, str(p.get("a", "")), pos)
        if k is None: pb.append(f"plan « {p.get('a')} » : ces mots ne sont pas dans le dialogue (dans l'ordre)"); continue
        p["a"] = " ".join(mots[k:k + max(2, min(4, len(str(p['a']).split())))])   # les mots EXACTS du script
        debuts.append((k, p)); pos = k + 1
        if set(p.get("persos") or []) - persos: pb.append(f"plan « {p['a']} » : persos inconnus {p.get('persos')}")
        if not p.get("action"): pb.append(f"plan « {p['a']} » : pas d'action")
        if p.get("lieu") not in (ep.get("lieux") or {}): pb.append(f"plan « {p['a']} » : lieu « {p.get('lieu')} » absent de « lieux »")
        if APPARENCE.search(str(p.get("action", ""))):
            pb.append(f"plan « {p['a']} » : l'action décrit l'apparence ({APPARENCE.search(p['action']).group(0)}) — la fiche s'en charge")
        nommes = {n for n, nom in noms.items() if nom and nom in str(p.get("action", "")).lower()}
        if nommes - set(p.get("persos") or []): pb.append(f"plan « {p['a']} » : {sorted(nommes - set(p.get('persos') or []))} à l'image mais pas dans « persos »")
    if debuts and debuts[0][0] != 0: pb.append("le premier plan doit commencer au premier mot")
    for i, (k, p) in enumerate(debuts):
        fin = debuts[i + 1][0] if i + 1 < len(debuts) else len(qui_mot)
        parle = [qui_mot[t] for t in range(k, min(fin, len(qui_mot)))]
        if parle and max(set(parle), key=parle.count) not in (p.get("persos") or []): hors += 1
    if debuts and hors / len(debuts) > HORS_CHAMP_MAX:
        pb.append(f"{hors} plans sur {len(debuts)} montrent un autre perso que celui qui parle (leçon parleur-hors-champ)")
    if re.search(r"\b(enfant|bébé|gamin|écolier|collège|lycée)\b", script, re.I): pb.append("pas de mineurs (règle maison)")
    if not ep.get("titre") or not ep.get("suspense") or not ep.get("resume"): pb.append("titre, résumé ou suspense manquant")
    longues = [l.get("dit") for l in dia if len(str(l.get("dit", "")).split()) > 16]
    if longues: pb.append(f"{len(longues)} réplique(s) de plus de 16 mots (≤ 12 visé) : {str(longues[0])[:60]}…")
    if dia and sum(1 for l in dia if str(l.get("ton") or "").strip()) < 0.8 * len(dia): pb.append("il manque le « ton » de chaque réplique")
    if ep.get("chute") not in CHUTES: pb.append(f"« chute » doit être une de : {', '.join(CHUTES)}")
    arc = b.get("arc") or {}
    if not (arc and arc.get("episode", 0) < arc.get("longueur", 4)):
        pa = ep.get("plan_arc") or []
        if not (isinstance(pa, list) and 3 <= len(pa) <= 5):
            pb.append("nouvel arc : il faut « plan_arc » (3 à 5 épisodes, un événement nouveau chacun)")
    cl = [c for c in CLICHES if c in script.lower()]
    if cl: pb.append(f"cliché interdit : {cl[0]}")
    pb += repete(ep, b)
    pb += scenes_reprises(ep, b)
    return pb


SCENE_VIDES = set("with from into over their them that this then there behind front very slowly while stands looks "
                  "man woman, close medium wide shot full scene head shoulders waist camera".replace(",", "").split())


def _scene(texte):
    return {w for w in (_n(x) for x in re.findall(r"[A-Za-zÀ-ÿ']+", str(texte or ""))) if len(w) > 3 and w not in SCENE_VIDES}


def scenes_de(ep):
    """Résumé de chaque plan (action + lieu) gardé dans la bible, pour comparer les épisodes suivants."""
    lieux = ep.get("lieux") or {}
    return [f"{p.get('action', '')} | {lieux.get(p.get('lieu'), '')}"[:300] for p in ep.get("plans") or []]


def scenes_reprises(ep, b, seuil=0.4, maxi=2):
    """06/12 (créateur : « les séquences viennent de la première vidéo ») : les épisodes 2 et 3 rejouaient les plans de
    l'épisode 1 (ananas à la porte, cadre sur les pavés, parapluie rouge, parchemin). Plus de `maxi` plans dont l'action
    et le lieu reprennent un plan d'un épisode sorti → refusé (leçon scenes-jamais-rejouees)."""
    vus = [(e.get("n"), _scene(t)) for e in b.get("episodes") or [] if not e.get("rejete") for t in e.get("scenes") or []]
    if not vus: return []
    noms = {_n(w) for k, p in (b.get("persos") or {}).items() for w in [k, *str(p.get("qui", "")).split()[:3]]}
    repris = []
    for t in scenes_de(ep):
        m = _scene(t) - noms
        if not m: continue
        n, j = max(((n, len(m & (v - noms)) / len(m | (v - noms))) for n, v in vus), key=lambda x: x[1])
        if j >= seuil: repris.append((t.split(" | ")[0][:50], n))
    if len(repris) <= maxi: return []
    return [f"{len(repris)} plans rejouent des scènes déjà montrées (ex. « {repris[0][0]} » = épisode {repris[0][1]}) : "
            "chaque plan doit montrer une situation NOUVELLE, jamais une scène déjà vue (leçon scenes-jamais-rejouees)"]



def scenes_du_lot(vid):
    """Scènes d'un épisode déjà écrit, relues dans son lot de dessins (pour les épisodes écrits avant le 06/12)."""
    f = config.RACINE / "lots" / f"{vid}.json"
    try: im = json.loads(f.read_text()).get("images") or {}
    except Exception: return []
    out = []
    for k, x in sorted(im.items()):
        if k.startswith("fiche_"): continue
        t = str(x.get("p", "")).split(", rich detailed")[0]
        out.append(re.sub(r"^.*? of ", "", t, count=1)[:300])
    return out


def redite_video(v):
    """06/12 (créateur : « plus jamais ça », « les correctifs ne corrigent pas ce qui a déjà été fait ») : les règles de
    redite s'appliquent à TOUT épisode pas encore sorti, quel que soit le jour où il a été écrit, en le comparant aux
    épisodes sortis AVANT lui. Appelé par le contrôle (qualite.controler) à la fabrication, avant l'envoi et sur les
    vidéos déjà programmées (leçon correctif-retroactif)."""
    b = bible(v.get("compte"))
    if not b: return []
    eps = b.get("episodes") or []
    moi = next((i for i, e in enumerate(eps) if e.get("id") == v.get("id")), None)
    avant = [dict(e) for e in (eps[:moi] if moi is not None else eps) if not e.get("rejete") and e.get("id") != v.get("id")]
    if not avant: return []
    for e in avant: e.setdefault("scenes", scenes_du_lot(e["id"]) or [])
    mien = next((e for e in eps if e.get("id") == v.get("id")), {})
    ep = {"titre": mien.get("titre") or re.sub(r"\s*\(Partie \d+\)$", "", v.get("titre", "")),
          "resume": mien.get("resume") or v.get("description", "")}
    sc = mien.get("scenes") or scenes_du_lot(v["id"])
    bb = {**b, "episodes": avant}
    pb = repete(ep, bb)
    pb += scenes_reprises({"plans": [{"action": t} for t in sc], "lieux": {}}, bb)
    return pb


def rejeter_episode(v, pourquoi):
    """Épisode jeté : vidéo « rejete » ET retiré de la bible (sinon les suivants s'y raccrochent et la numérotation
    compte un épisode qui n'existe pas)."""
    f = config.RACINE / "data" / "videos" / v["id"] / "video.json"
    from . import verdict                          # 13/12 : le décideur unique jette et note (leçon decideur-unique)
    v = json.loads(f.read_text()); verdict.jeter(v, pourquoi, "drama", script_seul=v.get("statut") == "dessins")
    f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
    if v.get("statut") != "rejete": return False             # défaut non grave : l'épisode est gardé, défaut noté
    b = bible(v["compte"])
    for e in b.get("episodes") or []:
        if e.get("id") == v["id"]: e.update(rejete="True", pourquoi_rejete=pourquoi[:200])
    renumeroter(b); sauver_bible(v["compte"], b)
    print(f"  {v['id']} : jeté ({pourquoi[:160]})", flush=True)
    return True


def renumeroter(b):
    """Les épisodes gardés sont numérotés 1, 2, 3… dans l'ordre (les jetés ne comptent pas) ; video.json suit."""
    n = 0
    for e in b.get("episodes") or []:
        if e.get("rejete"): continue
        n += 1
        if str(e.get("n")) == str(n): continue
        e["n"] = n
        f = config.RACINE / "data" / "videos" / e["id"] / "video.json"
        if f.exists():
            v = json.loads(f.read_text())
            if (v.get("serie") or {}).get("episode") != n and not v.get("youtube_id"):
                v["serie"] = {**(v.get("serie") or {}), "episode": n}; f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")



def ranger_fiche(cid, nom, f):
    dest = config.RACINE / "data" / "series" / cid / f"fiche_{nom.lower()}.jpg"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists(): dest = dest.with_name(f"fiche_{nom.lower()}_{dt.datetime.now(PARIS):%m%d%H%M}.jpg")
    shutil.copy(f, dest)
    return str(dest.relative_to(config.RACINE))


def fiches_perdues(cid, vid):
    """Persos déjà montrés dans un épisode gardé (avant celui-ci) mais sans fiche ni ancienne image : les dessiner
    « de zéro » les change d'allure (06/12, Frigo ép. 2). → liste des noms concernés."""
    b = bible(cid)
    vus = set()
    for e in b.get("episodes") or []:
        if e.get("id") == vid: break
        if e.get("rejete"): continue
        f = config.RACINE / "data" / "videos" / e["id"] / "video.json"
        try: vus |= set(json.loads(f.read_text()).get("voix_persos") or {})
        except Exception: pass
    out = []
    for n, p in (b.get("persos") or {}).items():
        if n not in vus: continue
        img = p.get("image") or next((h.get("image") for h in reversed(p.get("historique") or [])
                                      if h.get("image") and not h.get("retiree")), None)   # fiche retirée exprès : redessin voulu
        if not img and any(h.get("retiree") for h in p.get("historique") or []): continue
        if not img or not (config.RACINE / img).exists(): out.append(n)
    return out



MEME_VISAGE = "exact same face, head shape and proportions as in the reference image, only the skin colour of the hands and neck may change"


def fiches_a_jour(cid, vid, lot):
    """06/12 (créateur : « faudrait pas que les persos changent à chaque vidéo ») : au moment de dessiner, chaque fiche
    vient de la bible de la série (la plus récente), jamais d'une copie figée dans le lot. Un perso déjà dessiné dont la
    fiche doit être refaite (peau, tenue) est redessiné EN PARTANT de son ancienne image (même visage), et un seul
    épisode le redessine : les suivants attendent sa nouvelle fiche (leçon persos-figes). → True si le lot a changé."""
    b = bible(cid)
    fd, im, avant = lot.setdefault("fiches_de", {}), lot.setdefault("images", {}), json.dumps(lot, sort_keys=True)
    eps = [e for e in b.get("episodes") or [] if not e.get("rejete")]
    rang = next((i for i, e in enumerate(eps) if e.get("id") == vid), len(eps))
    plus_tot = []
    for e in eps[:rang]:
        f = config.RACINE / "data" / "videos" / e["id"] / "video.json"
        try:
            if json.loads(f.read_text()).get("statut") == "dessins": plus_tot.append(e["id"])
        except Exception: pass
    attend = []
    for n, p in (b.get("persos") or {}).items():
        k = f"fiche_{n.lower()}"
        if k not in im and k not in fd: continue
        if p.get("image") and (config.RACINE / p["image"]).exists():
            fd[k] = p["image"]; continue
        vieille = next((h.get("image") for h in reversed(p.get("historique") or []) if h.get("image")
                        and (config.RACINE / h["image"]).exists()), None)
        if plus_tot and vieille:
            attend.append(n); continue
        fd.pop(k, None)
        im[k] = {"p": avec_visage(p.get("fiche") or ""), **({} if not vieille else {"refs": [f"{k}_avant"]})}
        if vieille:
            fd[f"{k}_avant"] = vieille
            im[k]["p"] += ", " + MEME_VISAGE
    if attend: lot["_attend"] = attend
    return json.dumps(lot, sort_keys=True) != avant



def fiches_changees(v):
    """Une fiche de la série diffère de celle avec laquelle l'épisode a été dessiné (ou doit être refaite)."""
    b = bible(v.get("compte")) or {}
    d = config.RACINE / "data" / "dessins" / v["id"]
    for n, p in (b.get("persos") or {}).items():
        copie = d / f"fiche_{n.lower()}.jpg"
        if not copie.exists(): continue
        img = config.RACINE / p["image"] if p.get("image") else None
        if img is None or not img.exists() or img.read_bytes() != copie.read_bytes(): return True
    return False


VIDES = set("avec dans pour plus mais elle elles leur leurs tout tous toute cette celui quand alors comme sans sous chez "
            "devient fait faire veut être avoir encore très".split())


def _cles(t):
    return {w for w in (_n(x) for x in re.findall(r"[\wÀ-ÿ']+", str(t or ""))) if len(w) > 3 and w not in VIDES}


def repete(ep, b):
    """05/12 (créateur : Frigo ép. 2 = « la même histoire repostée ») : un épisode qui redit un épisode déjà sorti
    (titre sur le même sujet, résumé presque identique) est refusé."""
    noms = {_n(w) for k, p in (b.get("persos") or {}).items() for w in [k, *str(p.get("qui", "")).split()[:3]]}
    pb, t, r = [], _cles(ep.get("titre")) - noms, _cles(ep.get("resume")) - noms
    for e in [e for e in b.get("episodes") or [] if not e.get("rejete")][-8:]:
        communs = t & (_cles(e.get("titre")) - noms)
        if communs:
            pb.append(f"titre trop proche de l'épisode {e.get('n')} « {e.get('titre')} » (mots repris : {', '.join(sorted(communs))}) : "
                      "annonce un NOUVEL événement (leçon serie-sans-repetition)")
        er = _cles(e.get("resume")) - noms
        if r and er and len(r & er) / len(r | er) >= 0.2:
            pb.append(f"résumé presque identique à l'épisode {e.get('n')} : l'histoire doit avancer, pas se répéter")
    return pb


def _voix_libre(b, genre):
    prises = {p["voix"]["gemini"] for p in b["persos"].values()}
    return next((v for v in (VOIX_FEMMES if genre == "femme" else VOIX_HOMMES) if v not in prises), "Puck")


def ecrire(cid, creneau, essais=8):
    """Écrit l'épisode suivant de la série → data/videos/<id>/video.json (statut « dessins ») + lots/<id>.json."""
    from . import llm
    b = bible(cid)
    if not b: raise SystemExit(f"pas de bible de série pour {cid} (data/series/{cid}.json)")
    n_ep = len([e for e in b.get("episodes") or [] if not e.get("rejete")]) + 1
    messages = [{"role": "user", "content": _consigne(cid, b, n_ep, creneau)}]
    ep, pb = None, ["pas encore écrit"]
    for k in range(essais):
        try:
            texte, qui = llm.demander(messages, json_attendu=True, temperature=0.9, max_tokens=6000, gros=True)
            ep = llm.extraire_json(texte)
            if isinstance(ep, dict) and "dialogue" not in ep:          # {"episode": {...}} (gemini-3.8, 05/12)
                ep = next((x for x in ep.values() if isinstance(x, dict) and "dialogue" in x), ep)
        except Exception as e:
            print("  écriture impossible :", str(e)[:300], flush=True); continue
        pb = valider(ep, b)
        if not pb: pb = relire_redite(ep, b)
        print(f"  essai {k + 1} ({qui}) : {'bon' if not pb else ' ; '.join(pb)[:400]}", flush=True)
        if not pb: break
        messages += [{"role": "assistant", "content": texte},
                     {"role": "user", "content": "Corrige ces problèmes et renvoie tout le JSON : " + " ; ".join(pb)}]
    if pb: return None
    return _ranger(cid, b, ep, n_ep, creneau)


def consigne_claude(cid, maintenant=None):
    """05/12 (8 essais refusés par la critique, les IA gratuites fortes saturées) : la tournée de Claude (cerveau.yml)
    écrit l'épisode elle-même. Renvoie la consigne complète, ou « rien à écrire »."""
    b, c = bible(cid), comptes_drama().get(cid)
    if not b or not c: return f"{cid} : pas de série drama"
    vids = _videos(cid)
    if len(en_route(vids)) >= 2: return f"{cid} : rien à écrire (2 épisodes en route)"
    n_ep = len([e for e in b.get("episodes") or [] if not e.get("rejete")]) + 1
    return (_consigne(cid, b, n_ep, prochain_creneau(cid, c, vids, maintenant))
            + f"\n\nÉcris ce JSON dans un fichier puis lance : python -m squabot drama deposer {cid} <fichier>")


def deposer(cid, fichier, maintenant=None):
    """Valide un épisode écrit par Claude (mêmes règles et même critique que le rédacteur gratuit) puis le range."""
    from . import llm
    b, c = bible(cid), comptes_drama().get(cid)
    ep = llm.extraire_json(Path(fichier).read_text())
    if isinstance(ep, dict) and "dialogue" not in ep:
        ep = next((x for x in ep.values() if isinstance(x, dict) and "dialogue" in x), ep)
    pb = valider(ep, b) or relire_redite(ep, b)
    if pb: return "À CORRIGER puis redéposer : " + " ; ".join(pb)
    vids = _videos(cid)
    n_ep = len([e for e in b.get("episodes") or [] if not e.get("rejete")]) + 1
    return "RANGÉ : " + str(_ranger(cid, b, ep, n_ep, prochain_creneau(cid, c, vids, maintenant)))


def relire_redite(ep, b):
    """05/12 (créateur : Frigo ép. 2 = « la même histoire repostée ») : relecture par l'IA, comme un spectateur qui a vu
    les épisodes précédents. Une redite (même situation, scène déjà vue rejouée, aucun fait nouveau) est refusée."""
    from . import llm
    eps = [e for e in b.get("episodes") or [] if not e.get("rejete")]   # 05/12 : la critique lisait les épisodes jetés
    passe = "\n".join(f"- Épisode {e['n']} « {e['titre']} » : {e['resume']}" for e in eps[-6:]) or "(aucun)"
    dia = "\n".join(f"{l.get('qui')} : {l.get('dit')}" for l in ep.get("dialogue") or [])
    q = (f"Épisodes déjà sortis d'une série de Shorts :\n{passe}\n\nNouvel épisode proposé, titre « {ep.get('titre')} » :\n{dia}\n\n"
         "1) Un spectateur qui a vu les épisodes précédents aurait-il l'impression de revoir la même histoire (même situation "
         "redite, scène déjà montrée rejouée, aucun fait vraiment nouveau, titre qui annonce le même sujet) ?\n"
         "2) Note sévèrement, comme un critique de courts dramas : « accroche » (les 3 premières secondes donnent-elles envie "
         "de rester ? choc, geste, conflit = haut ; présentation calme = bas), « brainrot » (c'est une série BRAINROT voulue "
         "illogique : l'absurde de cuisine fait-il dire « QUOI ?! » — aliments pressés, épluchés, mixés, pépins, jus, frigo — "
         "et se lit-il en une image ? Histoire sage ou raisonnable = bas ; NE PÉNALISE JAMAIS le manque de logique), "
         "« surprise » (devine-t-on la fin dès le début ?).\n"
         'Réponds en JSON seulement : {"redite": true|false, "pourquoi": "1 phrase", "accroche": 0-10, "brainrot": 0-10, '
         '"surprise": 0-10, "a_corriger": "1 phrase"}')
    try:
        texte, _ = llm.demander([{"role": "user", "content": q}], json_attendu=True, temperature=0, max_tokens=300)
        r = llm.extraire_json(texte)
    except Exception as e:
        print("  relecture « redite » impossible :", str(e)[:200], flush=True); return []
    pb = [f"redite d'un épisode déjà sorti : {r.get('pourquoi', '')} — raconte un NOUVEL événement (leçon serie-sans-repetition)"] \
        if r.get("redite") and eps else []
    # 05/12 (méthode courts dramas, ép. 5 « immeuble dans l'espace » = idées empilées) : note critique minimale
    # 05/12 (créateur : « on ne cherche vraiment pas de logique ») : « logique » remplacé par « brainrot »
    for k, mini in (("accroche", 7), ("brainrot", 6), ("surprise", 6)):
        try: n = float(r.get(k))
        except (TypeError, ValueError): continue
        if n < mini: pb.append(f"critique : {k} {n:g}/10 (minimum {mini}) — {r.get('a_corriger', '')}")
    return pb


def _ranger(cid, b, ep, n_ep, creneau):
    for nom, p in (ep.get("nouveau_perso") or {}).items():
        genre = p.get("genre", "homme")
        b["persos"][nom] = {"qui": p["qui"], "fiche": fiche_de(p), "image": None, "peau": p.get("peau") or "",
                            "voix": {"gemini": _voix_libre(b, genre), "edge": EDGE.get(genre, EDGE["homme"]), "jeu": p.get("jeu", "")}}
    vid = f"{creneau[:10]}-drama-{_slug(ep['titre'])}"
    avant = {}                                    # 04/12 (créateur) : une évolution n'est pas éphémère, elle reste
    for nom, e in list((ep.get("evolution") or {}).items())[:1]:
        p = b["persos"].get(nom); nf = evoluer(p.get("fiche"), e.get("tenue", "")) if p else None
        if not nf: continue
        p.setdefault("historique", []).append({"episode": n_ep - 1, "fiche": p["fiche"], "image": p.get("image")})
        if p.get("image"): avant[f"fiche_{nom.lower()}_avant"] = p["image"]
        p.update(fiche=nf, image=None, evolue_a=n_ep, evolution=e.get("pourquoi", ""))
    dossier = f"data/dessins/{vid}"
    # 06/12 (créateur : « pourquoi on a encore des anciennes versions ») : l'ép. 2 réécrit le 05/12 sous le même nom a
    # été refabriqué avec les dessins, la voix et les clips de sa 1re version. Réécrire = repartir de zéro (leçon
    # dessin-lie-a-son-texte) ; seules les fiches héritées des épisodes précédents restent.
    for vieux in (config.RACINE / dossier, config.RACINE / "data" / "videos" / vid):
        if vieux.exists():
            for x in vieux.iterdir():
                if x.name != "video.json": shutil.rmtree(x) if x.is_dir() else x.unlink()
            print(f"  {vid} : ancienne version effacée ({vieux.relative_to(config.RACINE)})", flush=True)
    images = {f"fiche_{n.lower()}": {"p": avec_visage(p["fiche"]) + (", exact same face and head as in the reference image" if f"fiche_{n.lower()}_avant" in avant else ""),
                                     **({"refs": [f"fiche_{n.lower()}_avant"]} if f"fiche_{n.lower()}_avant" in avant else {})}
              for n, p in b["persos"].items()}
    decors, plans = {}, []
    for i, p in enumerate(ep["plans"], 1):
        cle = f"p{i:02d}"
        refs = [f"fiche_{n.lower()}" for n in (p.get("persos") or [])][:3]
        images[cle] = {"p": composer(p, ep["lieux"], b["persos"]), **({"refs": refs} if refs else {})}
        decors[cle] = {"fichier": f"{dossier}/{cle}.jpg"}
        z = [1.0, 1.1] if i % 2 else [1.1, 1.0]
        plans.append({"a": p["a"], "type": "illustration", "scene": {"decor": cle, "camera": {"zoom": z, "centre": [0.5, 0.4]}}})
    lot = {"modele": "klein", "taille": [768, 1344], "style": ", ".join(x for x in (b.get("style_images", ""), MAINS) if x), "images": images,
           "fiches_de": {**{f"fiche_{n.lower()}": p["image"] for n, p in b["persos"].items() if p.get("image")}, **avant}}
    (config.RACINE / "lots").mkdir(exist_ok=True)
    (config.RACINE / "lots" / f"{vid}.json").write_text(json.dumps(lot, ensure_ascii=False, indent=1))
    arc = ep.get("arc") or {}
    ancien = b.get("arc") or {}
    if ancien and ancien.get("nom") == arc.get("nom") and ancien.get("episode", 0) < ancien.get("longueur", 4):
        b["arc"] = {**ancien, "episode": ancien.get("episode", 0) + 1}
    else:
        pa = ep.get("plan_arc") or []
        b["arc"] = {"nom": arc.get("nom") or ep["titre"], "longueur": max(3, min(5, len(pa) or int(arc.get("longueur") or 4))), "episode": 1,
                    "plan": pa, "regle": ep.get("regle_du_monde") or ""}
    v = {"id": vid, "compte": cid, "theme": THEME, "statut": "dessins", "format": "short", "format_visuel": "anime",
         "verite": "fiction", "titre": ep["titre"], "description": ep["description"],
         "dialogue": ep["dialogue"], "script": " ".join(l["dit"] for l in ep["dialogue"]),
         "voix_persos": {n: p["voix"] for n, p in b["persos"].items() if n in {l["qui"] for l in ep["dialogue"]}},
         "decors": decors, "plans": plans, "sources": [], "hashtags": ["#histoire", "#animation", "#drama", "#serie"],
         "niveau": "tout-public", "date_prevue": creneau, "h3_attendu": True,
         "serie": {"nom": b["serie"], "episode": n_ep, "arc": b["arc"]["nom"], "partie": b["arc"]["episode"]},
         "ecrite_le": dt.datetime.now(PARIS).strftime("%Y-%m-%d %H:%M")}
    v["titre"] = f"{v['titre']} (Partie {b['arc']['episode']})"[:95]          # série : on suit la chaîne pour la suite
    d = config.RACINE / "data" / "videos" / vid; d.mkdir(parents=True, exist_ok=True)
    (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))
    b.setdefault("episodes", []).append({"n": n_ep, "id": vid, "titre": ep["titre"], "resume": ep["resume"],
                                         "suspense": ep["suspense"], "arc": b["arc"]["nom"], "scenes": scenes_de(ep)})
    sauver_bible(cid, b)
    print(f"  écrit : {vid} ({len(plans)} plans, {len(ep['dialogue'])} répliques) pour {creneau}", flush=True)
    return vid


# ---------------------------------------------------------------- étapes -----------------------------------------

def prochain_creneau(cid, c, vids, maintenant=None):
    """Prochain créneau libre au rythme de la chaîne (tous_les_n_jours), au moins 20 h devant (dessins + clips)."""
    maintenant = maintenant or dt.datetime.now(PARIS)
    r = c.get("rythme") or {}
    n = int(r.get("tous_les_n_jours") or 1)
    h = (r.get("creneaux") or ["19:00"])[0]
    pris = {str(v.get("date_prevue", ""))[:10] for v in vids if v.get("statut") not in ("rejete", "perimee")}
    jour = (maintenant + dt.timedelta(hours=20)).date()
    while jour.isoformat() in pris or jour.toordinal() % n: jour += dt.timedelta(days=1)   # même règle que publier
    return f"{jour} {h}"


def en_route(vids):
    """Épisodes pas encore publiés (dessins, à fabriquer, prêts sans envoi)."""
    return [v for v in vids if v.get("statut") in ("dessins", "a_fabriquer", "prete", "a_valider") and not v.get("youtube_id")]


def fond_studio(f):
    """Plan qui recopie la fiche (fond gris uni ou vide noir, sans décor) : coins de l'image presque sans couleur.
    Mesuré le 04/12 : épisode 2 raté 11 plans sur 17 sous 10, épisode 1 (bon) 1 plan sur 23."""
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(f).convert("RGB").resize((96, 168))).astype(float)
    c = np.concatenate([a[:30, :18].reshape(-1, 3), a[:30, -18:].reshape(-1, 3), a[-40:-10, :12].reshape(-1, 3), a[-40:-10, -12:].reshape(-1, 3)])
    return float((c.max(1) - c.min(1)).mean()) < 10


def dessiner(vid):
    """Fiches reprises de la bible (mêmes persos), puis les plans. Tout dessiné → « a_fabriquer »."""
    from . import dessin
    d = config.RACINE / "data" / "videos" / vid
    v = json.loads((d / "video.json").read_text())
    lotf = config.RACINE / "lots" / f"{vid}.json"
    lot = json.loads(lotf.read_text())
    sortie = config.RACINE / "data" / "dessins" / vid; sortie.mkdir(parents=True, exist_ok=True)
    # 06/12 : une fiche héritée d'un épisode pas encore dessiné → on attend (sinon le perso est redessiné autrement)
    perdus = fiches_perdues(v["compte"], vid)
    if perdus:                                    # leçon perso-jamais-redessine : on ne réinvente pas un perso déjà vu
        v["alerte_dessins"] = f"fiche perdue pour {', '.join(perdus)} (perso déjà vu à l'écran) : à reprendre d'une image sortie"
        (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1)); print(f"  {vid} : {v['alerte_dessins']}", flush=True)
        return v["statut"]
    change = fiches_a_jour(v["compte"], vid, lot)
    attend = lot.pop("_attend", None)
    if change: lotf.write_text(json.dumps(lot, ensure_ascii=False, indent=1))
    if attend:
        print(f"  {vid} : attend la nouvelle fiche de {', '.join(attend)} (dessinée par l'épisode d'avant)", flush=True)
        return v["statut"]
    attente = [src for cle, src in (lot.get("fiches_de") or {}).items()
               if not (config.RACINE / src).exists() and not (sortie / f"{cle}.jpg").exists()]
    if attente:
        print(f"  {vid} : attend les fiches de l'épisode précédent ({', '.join(attente[:3])})", flush=True)
        return v["statut"]
    for cle, src in (lot.get("fiches_de") or {}).items():
        s = config.RACINE / src
        # 06/12 : la fiche de la série remplace toujours une ancienne copie restée dans le dossier de l'épisode
        dessin.remplacer_fiche(s, sortie, cle, lot)
    for essai in range(3):
        dessin.lot(str(lotf), str(sortie))
        manque = [k for k in lot["images"] if not (sortie / f"{k}.jpg").exists()]
        studio = [k for k in lot["images"] if not k.startswith("fiche_") and k not in manque and fond_studio(sortie / f"{k}.jpg")]
        if studio: print(f"  fond de fiche (sans décor) redessiné : {', '.join(studio)}", flush=True)
        if dessin.PLEIN or dessin.RELAIS:         # quota épuisé : le relais Kaggle dessine le reste (leçon service-bloque-relais)
            for k in studio: (sortie / f"{k}.jpg").unlink()
            if manque or studio:
                print(f"  {vid} : {len(manque) + len(studio)} plan(s) pour le relais Kaggle", flush=True)
                return v["statut"]
            break
        if not manque and not studio or essai == 2: break
        for k in manque + studio:                 # refus « flagged », panne ou fiche recopiée : autre graine
            lot["images"][k]["graine"] = 7 + essai * 31 + len(k)
            if k in studio:
                (sortie / f"{k}.jpg").unlink()
                if not lot["images"][k]["p"].startswith("cinematic film scene"):
                    lot["images"][k]["p"] = "cinematic film scene with a fully detailed setting, " + lot["images"][k]["p"]
        lotf.write_text(json.dumps(lot, ensure_ascii=False, indent=1))
    # nouvelles fiches dessinées → gardées dans la bible pour les épisodes suivants
    # 06/12 (Frigo ép. 2 : patate, ananas et avocate redessinés en mascottes) : la fiche d'un perso est rangée dans le
    # dossier fixe de la série (data/series/<chaîne>/), jamais dans le dossier d'un épisode qui peut être effacé.
    b = bible(v["compte"])
    for n, p in b["persos"].items():
        f = sortie / f"fiche_{n.lower()}.jpg"
        if not p.get("image") and f.exists(): p["image"] = ranger_fiche(v["compte"], n, f)
    sauver_bible(v["compte"], b)
    manque = [k for k in lot["images"] if not k.startswith("fiche_") and not (sortie / f"{k}.jpg").exists()]
    if len(manque) > 2:
        v["alerte_dessins"] = f"plans non dessinés : {', '.join(manque)}"; print(f"  {vid} : {v['alerte_dessins']}", flush=True)
    else:
        if manque:                                # 1 ou 2 plans ratés : le plan d'avant reste à l'image plus longtemps
            premier = v["plans"][0]
            v["plans"] = [p for p in v["plans"] if p["scene"]["decor"] not in manque]
            if premier["scene"]["decor"] in manque: v["plans"][0]["a"] = premier["a"]     # le 1er plan démarre au 1er mot
            for k in manque: v["decors"].pop(k, None)
        v["statut"] = "a_fabriquer"; v.pop("alerte_dessins", None)
        print(f"  {vid} : dessiné ({len(v['decors'])} plans) → à fabriquer", flush=True)
    (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))
    return v["statut"]


def tour(maintenant=None):
    """Une passe du pilote : écrit ce qui manque, dessine, et dit quels épisodes envoyer aux clips H3.
    Affiche « H3 <id> » (le workflow lance drama-h3.yml) ; renvoie la liste des actions faites."""
    fait = []
    en_cours_h3 = (config.RACINE / "data" / "drama_h3" / "en_cours.json").exists()
    for cid, c in comptes_drama().items():
        if not bible(cid): print(f"{cid} : pas de bible de série", flush=True); continue
        vids = _videos(cid)
        route = en_route(vids)
        print(f"{cid} : {len(route)} épisode(s) en route : " + ", ".join(f"{v['id']} [{v['statut']}]" for v in route), flush=True)
        if len(route) < 2:                        # un d'avance + celui en cours : le créneau n'est jamais vide
            cr = prochain_creneau(cid, c, vids, maintenant)
            vid = ecrire(cid, cr)
            if vid: fait.append(f"écrit {vid}"); vids = _videos(cid)
        for v in en_route(vids):
            if v["statut"] in ("a_fabriquer", "prete", "a_valider") and not v.get("youtube_id") and fiches_changees(v):
                # 06/12 (leçon persos-figes) : un perso a changé de fiche (peau, tenue) → l'épisode pas encore sorti
                # repart au dessin, sinon il sortirait avec l'ancienne allure
                f = config.RACINE / "data" / "videos" / v["id"] / "video.json"
                for k in ("video_url", "controle", "minutage", "duree", "fabriquee_le", "video_h3_url", "h3_lance", "controle_h3"): v.pop(k, None)
                v["statut"] = "dessins"; f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
                print(f"  {v['id']} : fiche d'un perso changée → redessiné", flush=True); fait.append(f"redessin {v['id']}")
            # 06/12 (leçon correctif-retroactif) : un épisode écrit avant une règle repasse les règles avant d'être dessiné
            redit = redite_video(v) if v["statut"] == "dessins" else []
            if redit:
                if rejeter_episode(v, "règles d'aujourd'hui : " + " ; ".join(redit)): fait.append(f"jeté {v['id']}")
                continue
            if v["statut"] == "dessins":
                fait.append(f"dessins {v['id']} → {dessiner(v['id'])}")
                from . import dessin
                if (dessin.PLEIN or dessin.RELAIS) and json.loads((config.RACINE / "data" / "videos" / v["id"] / "video.json").read_text())["statut"] == "dessins":
                    print(f"KAGGLE-DESSINS {v['id']}", flush=True); fait.append(f"relais Kaggle {v['id']}")
        # 05/12 : « à vérifier » compris (un épisode refusé pour « diaporama » attendait des clips jamais lancés)
        for v in sorted((x for x in _videos(cid) if not x.get("youtube_id")), key=lambda v: v.get("date_prevue", "")):
            if (v["statut"] in ("prete", "a_valider", "a_verifier") and v.get("h3_attendu") and v.get("video_url") and not v.get("video_h3_url")
                    and not v.get("h3_lance") and not en_cours_h3):
                print(f"H3 {v['id']}", flush=True); fait.append(f"H3 {v['id']}"); en_cours_h3 = True
    return fait
