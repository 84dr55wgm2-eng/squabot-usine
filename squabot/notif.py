"""Notifications sur le téléphone et la tablette du créateur, gratuites et sans compte (ntfy.sh, binwiederhier/ntfy).
Le sujet (nom secret du canal) est dans cerveau.yaml → notifications.ntfy ; il suffit de s'y abonner dans l'appli ntfy."""
import urllib.request
import yaml
from . import config


def sujet():
    try:
        c = yaml.safe_load((config.RACINE / "cerveau.yaml").read_text()) or {}
        return ((c.get("notifications") or {}).get("ntfy") or "").strip()
    except Exception:
        return ""


def envoyer(titre, message, priorite=3, tags="", lien=None):
    """priorite : 1 (discret) à 5 (urgent). Ne lève jamais d'erreur : une notification ratée ne bloque rien."""
    s = sujet()
    if not s: return False
    import urllib.parse
    q = {"title": titre, "priority": str(priorite)}          # paramètres d'URL : accents gardés (les en-têtes HTTP les cassent)
    if tags: q["tags"] = tags
    if lien: q["click"] = lien
    try:
        req = urllib.request.Request(f"https://ntfy.sh/{s}?" + urllib.parse.urlencode(q), data=message.encode("utf-8"), method="POST")
        urllib.request.urlopen(req, timeout=15).read()
        return True
    except Exception as e:
        print("  notification non envoyée :", e, flush=True); return False
