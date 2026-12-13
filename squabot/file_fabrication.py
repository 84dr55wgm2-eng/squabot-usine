"""Ordre de fabrication et dates de reprise TTS (données privées)."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

PACIFIQUE = ZoneInfo("America/Los_Angeles")
PARIS = ZoneInfo("Europe/Paris")


def prochaine_voix(quotidienne, maintenant=None):
    maintenant = maintenant or datetime.now(timezone.utc)
    if quotidienne:
        local = maintenant.astimezone(PACIFIQUE)
        lendemain = local.date() + timedelta(days=1)
        return datetime.combine(lendemain, time(0, 5), PACIFIQUE).astimezone(timezone.utc)
    return maintenant.astimezone(timezone.utc) + timedelta(minutes=10)


def voix_differee(video, maintenant=None):
    maintenant = maintenant or datetime.now(timezone.utc)
    try:
        retour = datetime.fromisoformat(video.get("voix_reessayer_apres") or "")
        return retour.tzinfo is not None and retour > maintenant
    except (ValueError, TypeError):
        return False


def priorite(video):
    try:
        d = datetime.strptime(video.get("date_prevue") or "", "%Y-%m-%d %H:%M").replace(tzinfo=PARIS)
    except (ValueError, TypeError):
        d = datetime.max.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc), video["id"]


def selection(videos, eligible, seul="", maintenant=None, limite=10):
    return [v["id"] for v in sorted(videos, key=priorite)
            if v.get("statut") == "a_fabriquer" and (not seul or seul == v["id"])
            and not voix_differee(v, maintenant) and eligible(v)][:limite]
