"""12/12 (créateur : « une solution durable, flexible et autonome, pour que toute future mise à jour soit faite en entier,
sans oublier de dépendances ni d'angles morts ») — leçon niche-change-tout.

Quand une chaîne change de niche (son thème), tout ce que le bot a appris sur l'ancienne doit cesser de guider l'écriture :
consigne apprise, directives de l'entraîneur, plume, leçons des chiffres, radar des tendances, bible de montage, veille,
expériences, palmarès. Le 12/12, Frigo Drama est passée de la bouffe aux stars : sa demande de script parlait encore de
« scène de bouffe », de chefs cuisiniers et d'« œufs dans le pain ».

Ce module :
1. suit seul la niche de chaque chaîne (data/analyse/niches.json) : un thème qui change est noté avec son heure (UTC) ;
2. dit pour toute mémoire si elle est de la niche actuelle : son tampon de thème d'abord, sinon sa date ;
3. tient le REGISTRE de toutes les mémoires rangées par chaîne (MEMOIRES) et les audite (audit()) ;
4. un test refuse toute nouvelle mémoire par chaîne qui n'est pas déclarée ici : la prochaine mise à jour ne peut plus en
   oublier une sans que le test casse.
"""
import datetime, json, re
from pathlib import Path

import yaml

from . import config

F = lambda: config.RACINE / "data" / "analyse" / "niches.json"
UTC = datetime.timezone.utc

# Toutes les mémoires rangées par chaîne : chemin → (sorte, comment elle suit la niche, motif qui trouve ses lecteurs dans
# le code). "niche" : elle suit la niche (son lecteur ne garde que ce qui est de la niche actuelle, son atelier la refait) ;
# "neutre" : elle ne dépend pas du sujet de la chaîne (la raison est écrite). <cid> = identifiant de la chaîne ; <date> =
# jour. Le test casse si le code range par chaîne un fichier absent d'ici, ou si un module lit une mémoire « niche » sans
# passer par ce module (ou sans être déclaré dans LECTEURS_NEUTRES avec sa raison) : une mise à jour ne peut plus en oublier.
MEMOIRES = {
    "data/analyse/consignes/<cid>.json": ("niche", "affinage.courante / affiner : versions tamponnées du thème", r'/\s*"consignes"\s*/'),
    "data/analyse/directives/<cid>.json": ("niche", "entraineur.pour / tourner : refaites dès que la niche change", r'/\s*"directives"\b'),
    "data/analyse/lecons/<cid>.md": ("niche", "palmares.lecons : en-tête avec le thème, refaites sur les vidéos de la niche", r'/\s*"lecons"\s*/'),
    "data/analyse/plume/<cid>/": ("niche", "plume.fiche / pour : relevés des plumes actuelles du compte seulement", r'/\s*"plume"\s*[/)]'),
    "data/analyse/viraux.json": ("niche", "decortiquer (requêtes du thème) / palmares.pour_redacteur : éléments tamponnés", r'[/"]viraux\.json"'),
    "data/analyse/montage_viral.yaml": ("niche", "montage_viral.bible (requêtes du thème) / pour : bible tamponnée", r'[/"]montage_viral\.yaml"'),
    "data/analyse/montage_viral/<id>.json": ("niche", "relevés tamponnés (thème, heure) ; anciens / rythme_viral les filtrent", r'/\s*"montage_viral"\s*[/)]'),
    "data/analyse/recettes.md": ("niche", "decortiquer.viraux : sections tamponnées du thème, refaites dès qu'une niche change", r'[/"]recettes\.md"'),
    "data/veille/<date>/<cid>.json": ("niche", "redacteur.veille_de_la_niche : veille tamponnée du thème", r'/\s*"veille"\s*[/)]'),
    "data/analyse/palmares.json": ("niche", "mesures brutes ; chaque lecteur ne garde que les vidéos de la niche (garder)", r'[/"]palmares\.json"'),
    "data/analyse/experiences.json": ("niche", "experiences : vidéos et règles d'avant la niche ne comptent plus (re-test)", r'[/"]experiences\.json"'),
    "data/analyse/apprentissages.md": ("niche", "notes datées : celles d'avant la niche sur cette chaîne sont ignorées", r'[/"]apprentissages\.md"'),
    "data/analyse/gemini_idees.jsonl": ("niche", "passerelle.idees : idées de moins de 2 h et de la niche actuelle", r'[/"]gemini_idees\.jsonl"'),
    "data/analyse/monteur.jsonl": ("niche", "entraineur : retouches de la niche seulement", r'[/"]monteur\.jsonl"'),
    "data/analyse/commentaires.json": ("niche", "entraineur : commentaires des vidéos de la niche seulement", r'[/"]commentaires\.json"'),
    "musiques/lyria/<cid>/": ("niche", "lyria.du_style : morceaux du thème actuel (tampon, prompt du thème ou date)", r'/\s*"lyria"\s*[/)]'),
    "<dossier du clip>/univers_<cid>.json": ("niche", "redacteur._univers_connu : verdict tamponné du thème, rejugé sinon", r"univers_\{"),
    "data/analyse/diagnostic.json": ("neutre", "public réel et sources de trafic de la chaîne, remesurés toutes les 6 h", None),
    "data/analyse/creneaux.json": ("neutre", "heures de sortie mesurées sur le public de la chaîne, recalculées chaque jour", None),
    "data/stats/<cid>.json": ("neutre", "statistiques YouTube de la chaîne", None),
    "data/analyse/capsules/<cid>-*.json": ("neutre", "capsules de rédaction du banc GEPA (M1-26) : chacune porte son thème, retirées après 21 jours, jamais relues par le rédacteur", None),
    "data/avatars/<cid>.jpg": ("neutre", "image de la chaîne : décision du créateur", None),
    "data/connexions/etat.json": ("neutre", "jetons et état des comptes", None),
    "data/index.json": ("neutre", "index des vidéos", None),
    "data/series/<cid>.json": ("neutre", "bible des séries drama (chaînes au thème drama seulement)", None),
    "data/series/<cid>/": ("neutre", "fiches des personnages des séries drama (chaînes au thème drama seulement)", None),
    "data/connexions/*-<cid>.chiffre": ("neutre", "jetons chiffrés des réseaux de la chaîne", None),
    "data/analyse/sujets_rates/<cid>.json": ("neutre", "sujets sans articles ou sans clip il y a moins de 24 h : un constat sur la source, pas sur la niche (purgé après 24 h)", None),
}
# Modules qui lisent une mémoire « niche » sans filtre, et pourquoi c'est juste.
LECTEURS_NEUTRES = {
    ("calendrier.py", "data/analyse/palmares.json"): "poids des équipes de foot lus dans les titres de TOUTES nos vidéos",
    ("creneaux.py", "data/analyse/palmares.json"): "heures de sortie : on mesure quand le public de la chaîne regarde",
    ("passerelle.py", "data/analyse/palmares.json"): "rapport à Gemini : nos vidéos des dernières 36 h, telles qu'elles sont",
    ("monteur.py", "data/analyse/monteur.jsonl"): "écrit les retouches ; retouches_frequentes = technique de montage, sans sujet",
    ("analyste.py", "data/analyse/commentaires.json"): "récolte des commentaires (écrivain)",
    ("reactions.py", "data/analyse/commentaires.json"): "réponses aux commentaires : chaque vidéo garde sa conversation",
    ("repondre.py", "data/analyse/commentaires.json"): "réponses aux commentaires : chaque vidéo garde sa conversation",
    ("decision.py", "data/analyse/apprentissages.md"): "écrit l'avis du créateur, daté (écrivain)",
    ("fabrique.py", "data/analyse/apprentissages.md"): "écrit les refus du contrôle, datés (écrivain)",
    ("lecons.py", "data/analyse/commentaires.json"): "une critique du public devient une leçon pour TOUTES les chaînes (règle 9)",
    ("plume.py", "data/analyse/plume/<cid>/"): "module de la plume : ne garde que les relevés des plumes que la chaîne nomme aujourd'hui",
    ("veille.py", "data/veille/<date>/<cid>.json"): "écrit la veille de la chaîne, tamponnée de son thème (écrivain)",
}
# Chemins rangés par chaîne écrits dans le code sans dossier en clair : (module, signature) → mémoire déclarée.
SANS_DOSSIER = {
    ("entraineur.py", "<cid>.json"): "data/analyse/directives/<cid>.json",
    ("capsules.py", "<cid>-*.json"): "data/analyse/capsules/<cid>-*.json",
    ("veille.py", "<cid>.json"): "data/veille/<date>/<cid>.json",
    ("redacteur.py", "*/<cid>.json"): "data/veille/<date>/<cid>.json",
    ("redacteur.py", "univers_<cid>.json"): "<dossier du clip>/univers_<cid>.json",
    ("coffre.py", "*-<cid>.chiffre"): "data/connexions/*-<cid>.chiffre",
}
# Fichiers par chaîne qui ne sont pas une mémoire.
HORS_MEMOIRE = {"comptes/<cid>.yaml": "fiche de la chaîne : c'est elle qui porte le thème"}
# Ce qui, dans le code, servait de niche figée : interdit (les requêtes viennent du thème, champ radar ou mots_cles).
FIGES_INTERDITS = (r"^NICHES(_EN_PLUS)?\s*=",)


def _maintenant():
    return datetime.datetime.now(UTC).strftime("%Y-%m-%d %H:%M")


_cache = {}


def theme(cid):
    """Thème actuel de la chaîne, lu dans sa fiche (relu dès que la fiche change)."""
    f = config.RACINE / "comptes" / f"{cid}.yaml"
    try: cle = (str(f), f.stat().st_mtime_ns)
    except OSError: return None
    if cle not in _cache:
        try: _cache[cle] = (yaml.safe_load(f.read_text()) or {}).get("theme")
        except Exception: _cache[cle] = None
    return _cache[cle]


def lire():
    try: return json.loads(F().read_text())
    except Exception: return {}


def suivre(maintenant=None):
    """Note tout changement de thème d'une chaîne (heure UTC) dans niches.json. → chaînes qui viennent de changer.
    Appelé par le rédacteur et la passerelle, qui enregistrent niches.json."""
    etat, change = lire(), []
    for f in sorted((config.RACINE / "comptes").glob("*.yaml")):
        cid, th = f.stem, theme(f.stem)
        if not th: continue
        e = etat.get(cid)
        if e is None:
            etat[cid] = {"theme": th, "depuis": None}         # première fois : aucun changement connu, tout compte
        elif e.get("theme") != th:
            hist = (e.get("historique") or []) + [{"theme": e.get("theme"), "depuis": e.get("depuis"),
                                                   "jusqua": maintenant or _maintenant()}]
            etat[cid] = {"theme": th, "depuis": maintenant or _maintenant(), "avant": e.get("theme"), "historique": hist[-10:]}
            change.append(cid)
    if etat != lire():
        F().parent.mkdir(parents=True, exist_ok=True)
        F().write_text(json.dumps(etat, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    for cid in change: print(f"  niche : {cid} passe à « {etat[cid]['theme']} » (avant : {etat[cid]['avant']})", flush=True)
    return change


def depuis(cid):
    """Début de la niche actuelle (UTC « AAAA-MM-JJ HH:MM »), "" si aucun changement connu. Un changement pas encore noté
    vaut « maintenant » : tout ce qui n'est pas tamponné du thème actuel est alors périmé (prudent)."""
    th, e = theme(cid), lire().get(cid) or {}
    if not th: return ""
    if e.get("theme") == th: return e.get("depuis") or ""
    return _maintenant()


def a_change(cid):
    return bool(depuis(cid))


def valide(cid, quand=None, tampon=None):
    """Une mémoire de la chaîne est-elle de la niche actuelle ? Son tampon de thème d'abord ; sinon sa date (heure UTC
    « AAAA-MM-JJ HH:MM » ou ISO, ou jour seul : le jour même du changement est douteux, donc périmé)."""
    if tampon: return tampon == theme(cid)
    d = depuis(cid)
    if not d: return True
    q = str(quand or "").replace("T", " ")
    if not q: return False
    if len(q) <= 10: return q[:10] > d[:10]
    return q[:16] >= d


def _theme_video(vid):
    f = config.RACINE / "data" / "videos" / str(vid) / "video.json"
    try: cle = (str(f), f.stat().st_mtime_ns)
    except OSError: return None
    if cle not in _cache:
        try: _cache[cle] = json.loads(f.read_text()).get("theme")
        except Exception: _cache[cle] = None
    return _cache[cle]


def video(cid, x):
    """Une vidéo (id, élément du palmarès ou video.json) est-elle de la niche actuelle de la chaîne `cid` ?
    Le thème écrit dans la vidéo décide ; une vieille vidéo sans thème est jugée sur sa date."""
    vid = x if isinstance(x, str) else (x.get("id") or "")
    th = None if isinstance(x, str) else x.get("theme")
    th = th or _theme_video(vid)
    if th: return th == theme(cid)
    m = re.match(r"\d{4}-\d{2}-\d{2}", str(vid))
    return valide(cid, m.group(0) if m else "")


def garder(cid, elements):
    """Les éléments (vidéos du palmarès, etc.) de la niche actuelle, chacun jugé sur SA chaîne (clé « compte »)."""
    return [x for x in elements if video(x.get("compte") or cid, x)]


def apprentissages(cid, n=15, texte=None):
    """Lignes d'apprentissages.md qui parlent de la chaîne (identifiant ou nom affiché) ou du créateur, sans celles
    d'avant la niche actuelle qui parlent de CETTE chaîne (une vieille décision sur l'ancienne niche ne guide plus)."""
    if texte is None:
        try: texte = (config.RACINE / "data" / "analyse" / "apprentissages.md").read_text()
        except Exception: return []
    try: nom = (yaml.safe_load((config.RACINE / "comptes" / f"{cid}.yaml").read_text()) or {}).get("nom") or cid
    except Exception: nom = cid
    cles = {re.sub(r"[^a-z0-9]", "", x.lower()) for x in (cid, nom) if x}
    jour, out = "", []
    for ligne in texte.splitlines():
        m = re.match(r"#+\s*(\d{2})/(\d{2})/(\d{4})", ligne)
        if m: jour = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"; continue
        m = re.match(r"\s*[-*]\s*(\d{2})/(\d{2})/(\d{4})", ligne)        # note datée sur sa ligne (avis, refus du contrôle)
        quand = f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else jour
        plat = re.sub(r"[^a-z0-9]", "", ligne.lower())
        parle = any(k and k in plat for k in cles)
        if not (parle or "créateur" in ligne.lower()): continue
        if parle and not valide(cid, quand): continue
        out.append(ligne.strip())
    return [l for l in out if l][-n:]


def requetes(cid, n=5):
    """Requêtes de recherche de la niche actuelle : champ `radar` du thème, sinon ses `mots_cles`."""
    th = config.themes().get(theme(cid)) or {}
    q = th.get("radar") or th.get("mots_cles") or []
    return [str(x) for x in q if str(x).strip()][:n]


# ── 2e couche (12/12, même demande) : réglages faits main, règles de niche, consignes privées ──────────────────────────
# L'audit du 12/12 a trouvé ce que la 1re couche ne voyait pas, faute d'être une mémoire : « Léo Marchand » (natation)
# cherché par la veille de la chaîne foot ; des consignes privées qui décrivaient encore « WTF Club insolite, Frigo Drama
# bouffe » à Gemini et aux réponses aux commentaires ; les miniatures de deux chaînes tombées sur le style violet d'une
# troisième (table par thème sans les nouveaux thèmes) ; la règle « jeu vidéo = 2 clips » et la catégorie YouTube
# « Jeux vidéo » attachées à un ancien nom de thème (mortes depuis le 04/12). Désormais :
# 1. chaque clé d'une fiche de chaîne est classée (FICHE) ; une clé nouvelle non classée fait casser le test ;
# 2. ce qui se revoit à la main quand la niche change porte un tampon (data/analyse/niche_revues.json) ; tant qu'il
#    manque, l'audit le dit et une demande part seule chez Chat (vers_chat) ;
# 3. une règle de niche vit dans le fichier du thème, jamais dans le code : un nom de thème ou de chaîne écrit en dur doit
#    être déclaré dans EN_DUR (nombre d'occurrences + raison), sinon le test casse ;
# 4. chaque clé de thème est classée (CLES_THEME) : obligatoire pour un thème en service, ou facultative avec son défaut ;
#    les fonctions de l'ancien thème que le nouveau n'a plus (pertes) doivent être revues une à une ;
# 5. une consigne privée (recettes/) ne décrit jamais une chaîne en clair : ⟦chaines⟧, ⟦chaines_court⟧, ⟦persona⟧ et
#    ⟦nom⟧ sont remplis ici depuis les fiches et les thèmes (remplir) ; une ligne qui nomme une chaîne sans date fait
#    casser le test.
FICHE = {   # clé d'une fiche comptes/<cid>.yaml → (« neutre » ou « revoir » quand la niche change, raison)
    "nom": ("neutre", "nom affiché ; un changement de nom garde l'ancien dans anciens_noms"),
    "agrandissement_natif": ("neutre", "passages étirés > ×2 agrandis sur carte (14/12, essai Khazri vérifié à l'image)"),
    "anciens_noms": ("neutre", "noms d'avant, pour reconnaître la chaîne dans les vieux textes"),
    "renomme_le": ("neutre", "date UTC du dernier changement de nom : une vidéo fabriquée avant est refaite (leçon niche-et-nom-a-jour)"),
    "theme": ("neutre", "la niche elle-même"),
    "langue": ("neutre", "langue de la chaîne"), "registre": ("neutre", "registre de langue"),
    "accent": ("neutre", "accent de la voix"), "actif": ("neutre", "chaîne en service"),
    "nsfw": ("neutre", "contenu adulte refusé"), "rythme": ("neutre", "cadence et créneaux (règle 1)"),
    "validation": ("neutre", "publication automatique (règle 4)"), "appel_action": ("neutre", "appel à s'abonner"),
    "publier_sur": ("neutre", "comptes de publication"), "express": ("neutre", "voie rapide du rédacteur"),
    "clone_graine": ("neutre", "graine de la voix maison : la voix reste celle de la chaîne"),
    "api_google": ("neutre", "priorité sur l'API Google payante (décision du créateur)"),
    "marque": ("revoir", "identité visuelle : titres 3D, miniatures, habillage"),
    "charte": ("revoir", "charte de la chaîne (couleurs, polices, contours des titres et sous-titres), tirée des logos et de la bible Gemini (15/12)"),
    "voix": ("revoir", "voix.consigne décrit ce que la chaîne raconte"),
    "mots": ("revoir", "longueur des scripts"),
    "mots_cles": ("revoir", "recherches de la veille en plus du thème (filtrées par ses règles)"),
    "sources": ("revoir", "sources de la veille en plus du thème"),
    "plumes": ("revoir", "créateurs dont l'écriture est étudiée"),
    "formats": ("revoir", "formats (short, compilation) selon la matière de la niche"),
    "sport_seul": ("revoir", "partage des sports entre chaînes"),
    "calendrier": ("revoir", "calendrier des matchs suivis"),
}
TOUJOURS = ("marque", "voix", "mots_cles", "sources", "plumes", "formats")    # revus même absents de la fiche
AILLEURS = {"sources_x": "sources/x.yaml : comptes 𝕏 suivis pour la chaîne",
            "sources_reseaux": "sources/reseaux.yaml : comptes TikTok et Instagram suivis pour la chaîne"}
MARQUES = ("ballon", "glitch", "wtf", "frigo")      # identités visuelles fabriquées (titres 3D, miniatures, habillage)
CLES_THEME = {   # clé d'un thème → (obligatoire pour un thème en service ?, rôle ou défaut si absente)
    "nom": (True, "nom de la niche"), "description": (True, "la niche en clair"),
    "formats": (False, "rendez-vous réguliers de la chaîne (formats_rdv) ; absent = aucun badge"),
    "resume": (True, "une ligne : ce que la chaîne raconte (consignes privées ⟦chaines⟧)"),
    "groupe": (True, "rangement"), "icone": (True, "icône"), "couleur": (True, "couleur de la niche"),
    "niveau": (True, "tout-public, mature ou adulte"), "verite": (True, "vérifiée ou virale"),
    "actualite": (False, "actualité : une source datée de moins de 48 h confirme le fait (absent = pas d'actualité)"),
    "ton": (True, "ton d'écriture"), "densite": (True, "densité de plans"), "mots_cles": (True, "veille"),
    "radar": (True, "requêtes du radar des tendances et de la bible de montage"),
    "sources": (True, "sources de la veille"), "categories_x": (True, "catégories de veille 𝕏 acceptées"),
    "mots_x": (True, "mots typiques de la niche sur 𝕏 (classement des posts)"),
    "sujet_interdit": (True, "sujets refusés"), "mots_requis": (True, "un script sans ces mots est hors sujet"),
    "exclure": (True, "mots qui écartent un post (politique…)"), "regles": (True, "règles d'écriture"),
    "redaction": (True, "mode du rédacteur : actu, clip ou compil"), "plans_types": (True, "plans possibles"),
    "transitions": (True, "transitions de la niche"), "style_visuel": (True, "couleurs, carte, habillage"),
    "images_ia": (True, "images générées permises ? (vrai exige style_visuel.prompt)"),
    "musique": (True, "musique d'ambiance"), "lyria": (True, "invites de musique originale"),
    "persona_reponses": (True, "caractère des réponses aux commentaires"),
    "categorie_youtube": (True, "catégorie YouTube des vidéos (17 sport, 20 jeux, 24 divertissement)"),
    "mots": (False, "longueur par défaut du format"), "titre_interdit": (False, "aucun titre refusé en plus"),
    "musique_gain": (False, "volume de musique 1,0"), "relecture_obligatoire": (False, "pas de relecture imposée"),
    "recherches_x": (False, "pas de recherche 𝕏 propre (la recherche par compte est arrêtée : règle sans compte)"),
    "peu_prioritaire": (False, "aucun sujet relégué"), "limites": (False, "aucune limite de sujet répété"),
    "repli_clip": (False, "sans actu illustrée, pas de repli sur le clip viral de la veille"),
    "decor_sport": (False, "le décor « stade » suit le sport du sujet, sinon une arène neutre (jamais la pelouse de foot par défaut)"),
    "mots_requis_x": (False, "les posts 𝕏 ne sont triés que par catégories, sujet_interdit et exclure"),
    "clips_mini": (False, "un seul clip suffit"), "faits_match": (False, "pas de données de match"),
    "recette": (False, "pas de fiche de série à lire"), "familles": (False, "pas de familles de clips"),
    "famille_gagnante": (False, "pas de famille favorite"),
}
# Noms de thème ou de chaîne écrits en dur dans le code (squabot/*.py) : (module, nom) → (occurrences, raison).
EN_DUR = {
    ("drama.py", "drama-objets"): (1, "module du format série drama : son propre thème"),
    ("controle.py", "drama-objets"): (3, "contrôles propres au format série drama (vidéo H3), pas à une niche"),
    ("qualite.py", "drama-objets"): (1, "format série drama : jugé à part"),
    ("entraineur.py", "drama-objets"): (1, "format série drama : pas d'entraîneur"),
    ("redacteur.py", "drama-objets"): (1, "format série drama : écrit par drama.py, pas par le rédacteur"),
    ("anime.py", "anime"): (1, "dossier du format visuel « anime » (dessin animé), pas le thème du même nom"),
    ("controle.py", "anime"): (1, "format visuel « anime », pas le thème du même nom"),
    ("fabrique.py", "anime"): (1, "format visuel « anime », pas le thème du même nom"),
    ("drama.py", "anime"): (1, "format visuel « anime » des séries drama, pas le thème du même nom"),
}
REVUES = "data/analyse/niche_revues.json"


def _premiere_phrase(t):
    t = re.sub(r"\s*\((?:créateur|\d{2}/\d{2})[^)]*\)", "", str(t or "")).strip()
    return re.split(r"(?<=[.!?])\s", t, maxsplit=1)[0][:220]


def marque(cid):
    """Identité visuelle de la chaîne (fiche, clé `marque`) : ballon, glitch, wtf, frigo ; None si absente."""
    m = (config.comptes().get(cid) or {}).get("marque")
    return m if m in MARQUES else None


def mots_coherents(th, mots):
    """Mots-clés en plus (fiche de la chaîne) qui respectent les règles du thème : ni sujet interdit, ni mot exclu, et
    les mots requis s'il y en a. (« Léo Marchand », natation, n'est pas cherché pour la chaîne foot.)"""
    th, out = th or {}, []
    ex = [str(x).lower() for x in th.get("exclure") or []]
    for m in mots or []:
        m = str(m)
        if th.get("sujet_interdit") and re.search(th["sujet_interdit"], m, re.I): continue
        if ex and re.search(r"\b(?:" + "|".join(map(re.escape, ex)) + r")\b", m.lower()): continue
        if th.get("mots_requis") and not re.search(th["mots_requis"], m, re.I): continue
        out.append(m)
    return out


def blocs(cid):
    """Réglages de la chaîne qui se revoient quand sa niche change : clés « revoir » de sa fiche (certaines toujours) +
    sources suivies ailleurs + fonctions de l'ancien thème que le nouveau n'a plus (« perte:<clé> »)."""
    c = config.comptes().get(cid) or {}
    out = [k for k, (s, _) in FICHE.items() if s == "revoir" and (k in c or k in TOUJOURS)]
    return out + list(AILLEURS) + [f"perte:{k}" for k in pertes(cid)]


def pertes(cid):
    """Clés de l'ancien thème (niches.json) absentes du nouveau : une fonction que la chaîne avait et n'a plus."""
    e = lire().get(cid) or {}
    if not e.get("avant") or e.get("theme") != theme(cid): return []
    a, b = config.themes().get(e["avant"]) or {}, config.themes().get(theme(cid)) or {}
    return sorted(set(a) - set(b))


def revues():
    return _json(REVUES)


def a_revoir(cid):
    """Réglages pas encore revus pour la niche actuelle (tampon de revue d'un autre thème ou absent). Une chaîne qui
    n'a jamais changé de niche a été réglée avec elle : rien à revoir."""
    if not a_change(cid): return []
    r, th = revues().get(cid) or {}, theme(cid)
    return [b for b in blocs(cid) if (r.get(b) or {}).get("theme") != th]


def marquer(cid, quels, par="claude", note="", maintenant=None):
    """Tamponne des réglages comme revus pour la niche actuelle (qui, quand, pourquoi). → blocs tamponnés."""
    inconnus = [b for b in quels if b not in blocs(cid)]
    if inconnus: raise ValueError(f"réglages inconnus pour {cid} : {', '.join(inconnus)} (connus : {', '.join(blocs(cid))})")
    r = revues(); r.setdefault(cid, {})
    for b in quels: r[cid][b] = {"theme": theme(cid), "le": maintenant or _maintenant(), "par": par, **({"note": note} if note else {})}
    (config.RACINE / REVUES).parent.mkdir(parents=True, exist_ok=True)
    (config.RACINE / REVUES).write_text(json.dumps(r, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    return list(quels)


def chaines_texte(court=False):
    """Les chaînes actives décrites depuis leurs fiches et leurs thèmes (jamais à la main dans une consigne)."""
    lignes = []
    for cid, c in sorted(config.comptes().items()):
        if c.get("actif") is False: continue
        th = config.themes().get(c.get("theme")) or {}
        nom = c.get("nom") or cid
        if court: lignes.append(f"{nom} {th.get('nom') or c.get('theme')}"); continue
        ex = f" (ex-{c['anciens_noms'][0]})" if c.get("anciens_noms") else ""
        lignes.append(f"- {nom}{ex} : {str(th.get('resume') or _premiere_phrase(th.get('description'))).strip()}")
    return ", ".join(lignes) if court else "\n".join(lignes)


def remplir(texte, compte=None, theme_id=None):
    """Remplit les repères d'une consigne privée : ⟦chaines⟧, ⟦chaines_court⟧, ⟦nom⟧ (la chaîne), ⟦persona⟧ (caractère
    des réponses du thème de la vidéo, sinon de la chaîne)."""
    if "⟦" not in str(texte): return texte
    c = (config.comptes().get(compte) or {}) if compte else {}
    th = config.themes().get(theme_id or c.get("theme")) or {}
    for k, v in (("⟦chaines⟧", chaines_texte), ("⟦chaines_court⟧", lambda: chaines_texte(True)),
                 ("⟦nom⟧", lambda: c.get("nom") or compte or ""), ("⟦persona⟧", lambda: str(th.get("persona_reponses") or "").strip())):
        if k in texte: texte = texte.replace(k, v())
    return texte


def noms_de_chaines():
    """Tous les noms qu'une chaîne a portés (fiche : nom + anciens_noms), pour les garde-fous qui les reconnaissent."""
    return sorted({str(n) for c in config.comptes().values() for n in [c.get("nom")] + list(c.get("anciens_noms") or []) if n},
                  key=len, reverse=True)


def recettes_en_clair(dossier=None):
    """Lignes des consignes privées qui décrivent une chaîne en clair (son nom, sans date d'exemple « jj/mm ») : elles
    vieillissent au premier changement de niche. → [(fichier, n° de ligne, ligne)]."""
    dossier = Path(dossier or config.RACINE / "recettes")
    noms = [n for n in noms_de_chaines() if len(n) > 3]
    if not dossier.exists() or not noms: return []
    motif = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, noms)) + r")(?!\w)")
    return [(f.name, i, l.strip()[:160]) for f in sorted(dossier.iterdir()) if f.suffix in (".txt", ".yaml", ".md")
            for i, l in enumerate(f.read_text().splitlines(), 1) if motif.search(l) and not re.search(r"\b\d{2}/\d{2}\b", l)]


def en_dur(dossier=None):
    """Noms de thème ou de chaîne écrits en dur dans le code (chaînes de caractères exactes) → {(module, nom): nombre}."""
    import io, tokenize
    dossier = Path(dossier or Path(__file__).parent)
    ids = {f.stem for d in ("themes", "comptes") for f in (config.RACINE / d).glob("*.yaml")}
    out = {}
    for f in sorted(dossier.glob("*.py")):
        if f.name == "niche.py": continue
        try: jetons = list(tokenize.generate_tokens(io.StringIO(f.read_text()).readline))
        except (tokenize.TokenError, SyntaxError): continue
        for j in jetons:
            if j.type == tokenize.STRING and re.fullmatch(r"[rRbBuU]?(['\"])([\w-]+)\1", j.string):
                v = j.string.strip("rRbBuU")[1:-1]
                if v in ids: out[(f.name, v)] = out.get((f.name, v), 0) + 1
    return out


def vers_chat(base=None, maintenant=None):
    """Ouvre UNE demande à Chat par chaîne et par niche quand des réglages restent à revoir après un changement de niche
    (passerelle-chat/NN-niche-<cid>/question.md, gabarit privé passerelle-chat/NICHE.md). Registre : .niches.json.
    → dossiers créés."""
    from zoneinfo import ZoneInfo
    from . import route
    base = Path(base or config.RACINE / "passerelle-chat")
    if not base.exists(): return []
    fr = base / ".niches.json"
    try: registre = json.loads(fr.read_text())
    except (OSError, ValueError): registre = {}
    modele = base / "NICHE.md"
    gabarit = modele.read_text() if modele.exists() else NICHE_COURTE
    crees = []
    for cid, c in sorted(config.comptes().items()):
        manque = [] if c.get("actif") is False else a_revoir(cid)
        cle = f"{cid}:{theme(cid)}"
        if not manque or cle in registre: continue
        e, ths = lire().get(cid) or {}, config.themes()
        num = max((int(route.numero(d.name)) for d in route.demandes(base)), default=0) + 1
        nom = f"{num:02d}-niche-{cid}"
        valeurs = "\n".join(f"- {b} : {_valeur(cid, b)}" for b in manque)
        champs = {"date": datetime.datetime.now(ZoneInfo("America/Toronto")).strftime("%d/%m %H:%M"), "num": f"{num:02d}",
                  "cid": cid, "chaine": c.get("nom") or cid, "avant": (ths.get(e.get("avant")) or {}).get("nom") or e.get("avant") or "?",
                  "apres": (ths.get(theme(cid)) or {}).get("nom") or theme(cid), "theme": theme(cid),
                  "resume": str((ths.get(theme(cid)) or {}).get("resume") or "").strip(), "blocs": valeurs}
        try: texte = gabarit.format(**champs)
        except (KeyError, IndexError, ValueError): texte = NICHE_COURTE.format(**champs)
        (base / nom).mkdir(parents=True, exist_ok=True)
        (base / nom / "question.md").write_text(texte)
        registre[cle] = {"dossier": nom, "date": maintenant or _maintenant(), "blocs": manque}
        crees.append(nom)
    if crees: fr.write_text(json.dumps(registre, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    return crees


NICHE_COURTE = ("_Demande automatique, {date} (Ottawa)_\n\n# {num} — {chaine} change de niche : réglages à revoir\n\n"
                "{chaine} passe de « {avant} » à « {apres} » ({resume}). Pour chaque réglage ci-dessous, donne la valeur "
                "exacte à mettre pour la nouvelle niche (comptes, créateurs, mots, avec liens vérifiés) ou dis pourquoi "
                "garder l'actuelle :\n\n{blocs}\n")


def _valeur(cid, b):
    """Valeur actuelle d'un réglage, en une ligne (pour la demande à Chat)."""
    c = config.comptes().get(cid) or {}
    if b.startswith("perte:"):
        e = lire().get(cid) or {}
        return f"l'ancien thème avait « {b[6:]} » = {str((config.themes().get(e.get('avant')) or {}).get(b[6:]))[:200]}"
    if b == "sources_x": v = _yaml("sources/x.yaml").get(cid)
    elif b == "sources_reseaux": v = _yaml("sources/reseaux.yaml").get(cid)
    elif b == "voix": v = (c.get("voix") or {}).get("consigne")
    elif b == "plumes": v = [p.get("nom") for p in c.get("plumes") or [] if isinstance(p, dict)]
    else: v = c.get(b)
    return str(v if v not in (None, "", [], {}) else "(vide)")[:260]


def audit(maintenant=None, ecrire=True):
    """Pour chaque chaîne active : ce qui n'est pas encore refait pour sa niche actuelle, nommé (les lecteurs l'ignorent
    déjà ; c'est la liste de ce que les ateliers doivent refaire). Écrit data/analyse/niche_audit.json seulement quand la
    liste change. → {cid: [problèmes]} (vide = tout suit la niche)."""
    out, notes = {}, lire()
    for f in sorted((config.RACINE / "comptes").glob("*.yaml")):
        cid = f.stem
        try: c = yaml.safe_load(f.read_text()) or {}
        except Exception: continue
        if c.get("actif") is False or not theme(cid): continue
        pb = []
        th = config.themes().get(theme(cid))
        if not th: pb.append(f"thème « {theme(cid)} » introuvable dans themes/")
        elif not (th.get("radar") or th.get("mots_cles")): pb.append("thème sans radar ni mots_cles : le radar n'a rien à chercher")
        if (notes.get(cid) or {}).get("theme") != theme(cid): pb.append("changement de niche pas encore noté (niches.json)")
        if a_change(cid):
            from . import affinage, entraineur, lyria, plume
            if affinage.perimee(cid): pb.append("consigne apprise de l'ancienne niche (ignorée, à refaire)")
            ld = entraineur.lire(cid).get("le")
            if ld and not valide(cid, ld): pb.append("directives de l'entraîneur de l'ancienne niche (ignorées, à refaire)")
            hors = plume.hors_plumes(cid)
            if hors: pb.append(f"relevés de plume hors des plumes actuelles : {', '.join(sorted(hors))[:120]} (ignorés)")
            lf = config.RACINE / "data" / "analyse" / "lecons" / f"{cid}.md"
            if lf.exists() and not lf.read_text().split("\n", 1)[0].endswith(f"thème {theme(cid)}_"):
                pb.append("leçons des chiffres pas encore refaites pour la niche (refaites au prochain passage)")
            vir = (_json("data/analyse/viraux.json").get(cid)) or []
            if not any(isinstance(x, dict) and x.get("theme") == theme(cid) for x in vir):
                pb.append("radar des tendances pas encore refait pour la niche (l'ancien est ignoré)")
            bib = _yaml("data/analyse/montage_viral.yaml").get(cid) or {}
            if bib.get("theme") != theme(cid): pb.append("bible de montage pas encore refaite pour la niche (l'ancienne est ignorée)")
            idx = lyria.index(cid)
            if idx and not any(lyria.du_style(cid, x) for x in idx):
                pb.append("aucune musique originale du style de la niche (repli sur la banque commune)")
            ex = (_json("data/analyse/experiences.json").get(cid) or {}).get("regles") or {}
            vieilles = [k for k, r in ex.items() if not valide(cid, r.get("le"))]
            if vieilles: pb.append(f"règles d'expérience de l'ancienne niche ignorées, à re-tester : {', '.join(vieilles)}")
            manque = a_revoir(cid)
            if manque: pb.append("réglages pas encore revus pour la niche (demande à Chat ouverte seule) : " + ", ".join(manque))
        if th:
            oblig = [k for k, (ob, _) in CLES_THEME.items() if ob and k not in th]
            if oblig: pb.append(f"thème « {theme(cid)} » sans : {', '.join(oblig)} (défauts silencieux)")
            if th.get("images_ia") is not False and not (th.get("style_visuel") or {}).get("prompt"):
                pb.append("images générées permises sans style_visuel.prompt")
            hors = [m for m in c.get("mots_cles") or [] if m not in mots_coherents(th, [m])]
            if hors: pb.append(f"mots-clés de la fiche hors de la niche (ignorés par la veille) : {', '.join(map(str, hors))}")
        if not c.get("plumes"): pb.append("aucune plume : l'écriture n'a pas de créateur de référence")
        if not marque(cid): pb.append("pas d'identité visuelle (clé marque de la fiche) : titres et miniatures par défaut")
        out[cid] = pb
    inconnues = sorted({k for c in config.comptes().values() for k in c if k not in FICHE} - {"_creneaux_mesures"})
    if inconnues: out["_toutes"] = [f"clés de fiche non classées (FICHE) : {', '.join(inconnues)}"]
    clair = recettes_en_clair()
    if clair: out.setdefault("_toutes", []).append(
        "consignes privées qui décrivent une chaîne en clair : " + ", ".join(sorted({f"{f}:{i}" for f, i, _ in clair}))[:300])
    if not ecrire: return out                                        # tests : jamais le vrai rapport
    try:
        g = config.RACINE / "data" / "analyse" / "niche_audit.json"
        if _json("data/analyse/niche_audit.json").get("chaines") != out:
            g.write_text(json.dumps({"le": maintenant or _maintenant(), "chaines": out}, ensure_ascii=False, indent=1) + "\n")
    except Exception: pass
    return out


def _signatures(ligne):
    """Chemins rangés par chaîne écrits sur cette ligne de code → signatures (« data/analyse/consignes/<cid>.json »)."""
    out = []
    for m in re.finditer(r'f"([^"\n]*\{(?:cid|compte)\}[^"\n]*)"|"([\w.-]+)"\s*/\s*(?:cid|compte)\b(?!\s*[(\w.=\[])', ligne):
        avant = ligne[:m.start()]
        if m.group(1) is not None:
            fs = m.group(1)
            if not (re.search(r"\.\w{2,5}$", fs) or re.search(r"(/|glob\()\s*$", avant)): continue   # un message, pas un chemin
            fin = re.sub(r"\{[^}]*\}", "*", re.sub(r"\{(?:cid|compte)\}", "<cid>", fs))
        else:
            avant, fin = ligne[:m.start()] + f'"{m.group(2)}" / ', "<cid>/"
        chaine = re.search(r'((?:"[\w.-]+"\s*/\s*)+)$', avant)
        pieces = re.findall(r'"([\w.-]+)"', chaine.group(1)) if chaine else []
        out.append("/".join(pieces + [fin]))
    return out


def inventaire(dossier=None):
    """Tous les chemins rangés par chaîne du code → [(module, signature, mémoire déclarée ou None)]."""
    dossier = Path(dossier or Path(__file__).parent)
    cles = {k.replace("<date>", "*"): k for k in list(MEMOIRES) + list(HORS_MEMOIRE)}
    out = []
    for f in sorted(dossier.glob("*.py")):
        if f.name == "niche.py": continue
        for ligne in f.read_text().splitlines():
            for sig in _signatures(ligne):
                if "/" in sig.rstrip("/").replace("*/", ""):
                    m = next((v for k, v in cles.items() if k == sig or k.endswith("/" + sig)), None)
                else: m = SANS_DOSSIER.get((f.name, sig))
                out.append((f.name, sig, m))
    return out


def lecteurs_sans_niche(dossier=None):
    """Modules qui lisent une mémoire « niche » sans passer par ce module ni être déclarés neutres → [(module, mémoire)]."""
    dossier = Path(dossier or Path(__file__).parent)
    out = []
    for f in sorted(dossier.glob("*.py")):
        if f.name == "niche.py": continue
        t = f.read_text()
        if re.search(r"\bniche\.\w+\(|from \.niche import", t): continue
        for cle, (sorte, _, motif) in MEMOIRES.items():
            if sorte == "niche" and motif and re.search(motif, t) and (f.name, cle) not in LECTEURS_NEUTRES:
                out.append((f.name, cle))
    return out


def figes(dossier=None):
    """Niches figées dans le code (interdites) → [(module, ligne)]."""
    dossier = Path(dossier or Path(__file__).parent)
    return [(f.name, l) for f in sorted(dossier.glob("*.py")) if f.name != "niche.py"
            for l in f.read_text().splitlines() if any(re.match(m, l) for m in FIGES_INTERDITS)]


def _json(rel):
    try: return json.loads((config.RACINE / rel).read_text())
    except Exception: return {}


def _yaml(rel):
    try: return yaml.safe_load((config.RACINE / rel).read_text()) or {}
    except Exception: return {}
