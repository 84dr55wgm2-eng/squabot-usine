"""12/12 (créateur : « crée un dossier Drive où toutes les vidéos tests finales seront déposées, une par une ; je vois le
nom de l'essai et ce que je dois juger ») — dossier « Essais Squabot » dans le Drive du créateur. Chaque essai y dépose
la vidéo et une fiche à lire (ce qui change, quoi regarder, à quelles secondes, ce qu'il ne faut pas juger), numérotées.
Le créateur est le juge : rien d'un essai ne passe en production sans son accord.
Dépôt public : ne JAMAIS imprimer ici un lien, un nom de fichier ou le texte d'une fiche (journaux publics)."""
import json

from . import config

ETAT = lambda: config.RACINE / "data" / "essais" / "drive.json"
FICHES = lambda: config.RACINE / "data" / "essais" / "fiches"


def _etat():
    try: return json.loads(ETAT().read_text())
    except Exception: return {"essais": []}


def fiche(cle):
    """La fiche d'un essai, écrite à l'avance dans le dépôt privé : {nom, source, style, texte}."""
    import yaml
    return yaml.safe_load((FICHES() / f"{cle}.yaml").read_text())


def _dossier(e, jeton):
    import requests
    if e.get("dossier"): return e["dossier"]
    r = requests.post("https://www.googleapis.com/drive/v3/files", headers={"Authorization": f"Bearer {jeton}"},
                      json={"name": "Essais Squabot", "mimeType": "application/vnd.google-apps.folder"}, timeout=30)
    r.raise_for_status(); e["dossier"] = r.json()["id"]; return e["dossier"]


def _envoyer(chemin, nom, mime, dossier, jeton):
    import requests
    r = requests.post("https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=id,webViewLink",
                      headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json; charset=UTF-8",
                               "X-Upload-Content-Type": mime}, json={"name": nom, "parents": [dossier]}, timeout=30)
    r.raise_for_status()
    with open(chemin, "rb") as f:
        r2 = requests.put(r.headers["Location"], data=f, headers={"Content-Type": mime}, timeout=900)
    r2.raise_for_status(); return r2.json().get("webViewLink") or f"https://drive.google.com/file/d/{r2.json()['id']}/view"


def deposer(mp4, cle, texte_fiche, nom, plus=""):
    """Dépose la vidéo + sa fiche, numérotées (« 01 – … »). Renvoie le numéro ; les liens restent dans le dépôt privé."""
    from . import passerelle
    e = _etat()
    n = len(e["essais"]) + 1
    titre = f"{n:02d} – {nom}"
    jeton = passerelle._jeton_drive(); dossier = _dossier(e, jeton)
    f = ETAT().parent / f"_fiche_{cle}.txt"; f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"{titre}\n\n{texte_fiche.strip()}\n" + (f"\n{plus.strip()}\n" if plus else ""))
    lien_v = _envoyer(mp4, titre + ".mp4", "video/mp4", dossier, jeton)
    lien_f = _envoyer(f, titre + " – À LIRE.txt", "text/plain", dossier, jeton)
    f.unlink()
    e["essais"].append({"n": n, "cle": cle, "nom": nom, "video": lien_v, "fiche": lien_f, "avis": None})
    ETAT().write_text(json.dumps(e, ensure_ascii=False, indent=1))
    return n
