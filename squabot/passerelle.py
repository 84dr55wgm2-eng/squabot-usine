"""Passerelle Gemini (08/12, créateur) : le bot écrit et lit un Google Doc « Passerelle » partagé avec le robot
`pont` (compte de service Google Cloud, clé dans le secret GOOGLE_PONT_JSON). Le robot ne voit QUE ce que le créateur
lui partage (le dossier Passerelle) ; jamais le compte Google du créateur. Gemini (chat du téléphone) lit le Doc,
répond dedans, et le bot relit ses réponses."""
import datetime, json, os
from zoneinfo import ZoneInfo

PORTEES = ["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/documents"]


def _session():
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    info = json.loads(os.environ["GOOGLE_PONT_JSON"])
    return AuthorizedSession(service_account.Credentials.from_service_account_info(info, scopes=PORTEES))


def doc_id(s=None):
    s = s or _session()
    r = s.get("https://www.googleapis.com/drive/v3/files", params={
        "q": "name = 'Passerelle' and mimeType = 'application/vnd.google-apps.document' and trashed = false",
        "fields": "files(id,name)", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})
    r.raise_for_status(); f = r.json().get("files") or []
    if not f: raise SystemExit("Doc « Passerelle » introuvable : le dossier est-il partagé avec le robot pont ?")
    return f[0]["id"]


def lire(s=None):
    s = s or _session(); d = s.get(f"https://docs.googleapis.com/v1/documents/{doc_id(s)}").json()
    return "".join(e["textRun"]["content"] for b in d.get("body", {}).get("content", [])
                   for e in (b.get("paragraph") or {}).get("elements", []) if "textRun" in e)


def ecrire(texte, s=None):
    s = s or _session(); i = doc_id(s)
    fin = s.get(f"https://docs.googleapis.com/v1/documents/{i}").json()["body"]["content"][-1]["endIndex"] - 1
    h = datetime.datetime.now(ZoneInfo("America/Toronto")).strftime("%d/%m %H:%M")
    r = s.post(f"https://docs.googleapis.com/v1/documents/{i}:batchUpdate", json={"requests": [
        {"insertText": {"location": {"index": max(1, fin)}, "text": f"\n[BOT {h}] {texte}\n"}}]})
    r.raise_for_status()


def consignes(s=None):
    """Garde les consignes permanentes (recette privée) tout en haut du Doc ; les remet si elles ont disparu."""
    from . import config
    f = config.RACINE / "recettes" / "passerelle.CONSIGNES.txt"
    if not f.exists(): return
    s = s or _session()
    if "=== CONSIGNES PERMANENTES" in lire(s): return
    r = s.post(f"https://docs.googleapis.com/v1/documents/{doc_id(s)}:batchUpdate", json={"requests": [
        {"insertText": {"location": {"index": 1}, "text": f.read_text()}}]})
    r.raise_for_status(); print("consignes placées en haut du Doc", flush=True)


def recolter():
    """Range les nouvelles lignes [GEMINI…] du Doc dans data/analyse/gemini_passerelle.md (lu par le rédacteur)."""
    from . import config
    f = config.RACINE / "data" / "analyse" / "gemini_passerelle.md"
    deja = f.read_text() if f.exists() else "# Réponses de Gemini (chat du créateur) via le Doc Passerelle\n"
    consignes()
    nouv = [l.strip() for l in lire().splitlines() if l.strip().startswith("[GEMINI") and l.strip() not in deja]
    if nouv:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(deja.rstrip("\n") + "\n" + "\n".join(nouv) + "\n")
    print(f"{len(nouv)} nouvelle(s) réponse(s) de Gemini", flush=True)
    return nouv
