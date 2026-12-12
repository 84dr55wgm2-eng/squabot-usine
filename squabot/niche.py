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
    "data/avatars/<cid>.jpg": ("neutre", "image de la chaîne : décision du créateur", None),
    "data/connexions/etat.json": ("neutre", "jetons et état des comptes", None),
    "data/index.json": ("neutre", "index des vidéos", None),
    "data/series/<cid>.json": ("neutre", "bible des séries drama (chaînes au thème drama seulement)", None),
    "data/series/<cid>/": ("neutre", "fiches des personnages des séries drama (chaînes au thème drama seulement)", None),
    "data/connexions/*-<cid>.chiffre": ("neutre", "jetons chiffrés des réseaux de la chaîne", None),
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


def audit(maintenant=None):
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
        out[cid] = pb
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
