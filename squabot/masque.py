"""Masquage dynamique des journaux publics (créateur, 15/12).

Au démarrage de tout processus Squabot dans un atelier GitHub, on déclare « à masquer » ce qui est privé et EN COURS :
noms des chaînes, titres, identifiants et liens des vidéos pas encore sorties, liste libre `data/analyse/masque.json`.
La liste suit le dépôt privé : une demande ajoutée ou retirée est prise en compte au lancement suivant.
"""
import datetime as dt, json, os, re, sys
from pathlib import Path

EN_COURS = {"a_fabriquer", "prete", "dessins", "essai", "a_dessiner", "programmee"}
MIN = 5  # plus court : risque de masquer des mots courants


def _yaml_nom(f):
    m = re.search(r"^nom:\s*(.+?)\s*(#.*)?$", f.read_text(errors="ignore"), re.M)
    return m.group(1).strip().strip("'\"") if m else None


def elements(racine):
    racine = Path(racine); vus = set()
    def ajoute(v):
        if isinstance(v, str):
            for ligne in v.strip().splitlines():
                ligne = ligne.strip()
                if len(ligne) >= MIN: vus.add(ligne)
    for f in sorted((racine / "comptes").glob("*.yaml")):
        ajoute(_yaml_nom(f))
        # 17/12 : identifiant interne (nom du fichier) et anciens noms cités « … » dans le commentaire de `nom:`
        ajoute(f.stem); ajoute(f.stem.capitalize())
        m = re.search(r"^nom:.*#(.*)$", f.read_text(errors="ignore"), re.M)
        for ancien in re.findall(r"«\s*([^»]+?)\s*»", m.group(1) if m else ""):
            ajoute(ancien)
    auj = dt.date.today().isoformat()
    for f in (racine / "data" / "videos").glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        st = v.get("statut"); prevue = str(v.get("date_prevue") or "")[:10]
        if st in EN_COURS or (st == "envoyee" and prevue >= auj):
            vid = v.get("id") or f.parent.name
            ajoute(vid); ajoute(re.sub(r"^\d{4}-\d{2}-\d{2}-", "", vid))
            for k in ("titre", "youtube_id", "video_url", "epingle"):
                ajoute(v.get(k))
    for f in (racine / "data" / "analyse" / "passerelle_attente").glob("*.json"):
        try: d = json.loads(f.read_text())
        except Exception: continue
        if isinstance(d, dict):
            for k in ("sujet", "titre", "lien", "url"):
                ajoute(d.get(k))
    libre = racine / "data" / "analyse" / "masque.json"
    if libre.exists():
        try:
            for v in json.loads(libre.read_text()): ajoute(v)
        except Exception: pass
    return sorted(vus, key=len, reverse=True)


def emettre(racine=None, sortie=None):
    """Écrit les commandes ::add-mask:: (lignes non affichées par GitHub). Une seule fois par atelier."""
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("SQUABOT_MASQUE_FAIT"):
        return 0
    if racine is None:
        from . import config
        racine = config.RACINE
    if sortie is None:  # sortie d'erreur : lue par GitHub, jamais capturée par un $( ) qui lit la sortie normale
        sortie = lambda l: print(l, file=sys.stderr, flush=True)
    n = 0
    for v in elements(racine):
        sortie(f"::add-mask::{v}"); n += 1
    os.environ["SQUABOT_MASQUE_FAIT"] = "1"
    return n
