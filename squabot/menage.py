"""Ménage des données (05/12, créateur : « optimiser au maximum, on va rajouter des chaînes »).

Les données privées sont retéléchargées par CHAQUE atelier (≈ 600 lancements par jour). Ce qui grossit tous les jours
et ne sert plus est retiré (l'historique git le garde, les vidéos restent dans les releases) :
  - planches des posts 𝕏 regardés (data/x/vus/<id>/planche_*.jpg, photo_*.jpg) quand le post a plus de 7 jours :
    elles servent seulement à écrire le script. On garde vu.json (déjà vu, textes à l'écran) et vignette.jpg (appli).
  - planche.jpg des vidéos parties depuis plus de 14 jours (contrôle fait, la vidéo est en ligne).

    python -m squabot.menage
"""
import datetime
import json

from . import config

EPOQUE_X = 1288834974657            # les identifiants de posts 𝕏 contiennent leur date (millisecondes depuis cette époque)
JOURS_VUS, JOURS_PLANCHES = 7, 14


def date_post(tid):
    try: return datetime.datetime.fromtimestamp(((int(tid) >> 22) + EPOQUE_X) / 1000, datetime.timezone.utc)
    except (ValueError, OverflowError, OSError): return None


def menage(maintenant=None, racine=None):
    maintenant = maintenant or datetime.datetime.now(datetime.timezone.utc)
    racine = racine or config.RACINE
    retire, octets = 0, 0
    for d in (racine / "data" / "x" / "vus").glob("*"):
        quand = date_post(d.name)
        if not quand or maintenant - quand < datetime.timedelta(days=JOURS_VUS): continue
        for f in list(d.glob("planche_*.jpg")) + list(d.glob("photo_*.jpg")):
            octets += f.stat().st_size; f.unlink(); retire += 1
    for f in (racine / "data" / "videos").glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        le = v.get("envoyee_le")
        if v.get("statut") not in ("envoyee", "publiee") or not le: continue
        quand = datetime.datetime.fromisoformat(le).replace(tzinfo=datetime.timezone.utc)
        p = f.parent / "planche.jpg"
        if p.exists() and maintenant - quand > datetime.timedelta(days=JOURS_PLANCHES):
            octets += p.stat().st_size; p.unlink(); retire += 1
    import shutil
    for d in (racine / "data" / "analyse" / "conso").glob("*"):      # compteurs de services : 14 jours suffisent
        try: vieux = maintenant.date() - datetime.date.fromisoformat(d.name) > datetime.timedelta(days=14)
        except ValueError: continue
        if vieux: shutil.rmtree(d, ignore_errors=True); retire += 1
    print(f"ménage : {retire} fichier(s) retiré(s), {octets / 1e6:.0f} Mo de moins à télécharger par atelier")
    return retire, octets


if __name__ == "__main__":
    menage()
