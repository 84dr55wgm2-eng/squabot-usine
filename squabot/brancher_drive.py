"""Brancher le Drive du créateur (09/12, créateur : « Vas-y ») par code, comme YouTube, avec la SEULE permission
drive.file : le bot ne voit et ne gère QUE les fichiers qu'il a créés lui-même (dossier « Passerelle vidéos »), jamais
le reste du Drive. Sert à montrer au conseiller Gemini (chat du créateur) des vidéos pas encore publiques."""
import os, sys, time
from . import coffre
from .brancher_youtube import _client, _post, _resume

PORTEE = "https://www.googleapis.com/auth/drive.file"


def debut():
    cid, _ = _client()
    r = _post("https://oauth2.googleapis.com/device/code", {"client_id": cid, "scope": PORTEE})
    if "user_code" not in r: raise SystemExit(f"Google refuse la demande : {r}")
    _resume(f"## Brancher ton Drive (fichiers du bot seulement)\n\n1. Ouvre **{r['verification_url']}**\n"
            f"2. Entre le code **`{r['user_code']}`**\n3. Accepte « fichiers créés par cette application »\n\n"
            f"Le code expire dans {r['expires_in'] // 60} minutes.")
    with open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a") as o:
        o.write(f"device_code={r['device_code']}\nintervalle={r.get('interval', 5)}\nexpire={r['expires_in']}\n")


def attendre(device_code, intervalle=5, expire=1800):
    cid, sec = _client(); fin = time.time() + int(expire); intervalle = int(intervalle)
    while time.time() < fin:
        time.sleep(intervalle)
        r = _post("https://oauth2.googleapis.com/token", {"client_id": cid, "client_secret": sec, "device_code": device_code,
                                                         "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
        if r.get("error") == "authorization_pending": continue
        if r.get("error") == "slow_down": intervalle += 5; continue
        if r.get("error"): raise SystemExit(f"Branchement annulé : {r.get('error')} {r.get('error_description', '')}")
        if "refresh_token" not in r: raise SystemExit("Pas d'autorisation durable : relance.")
        coffre.ranger("drive", "createur", {"refresh_token": r["refresh_token"], "portees": r.get("scope", "")})
        _resume("### Drive branché ✅ (fichiers du bot seulement)"); return
    raise SystemExit("Le code a expiré : relance.")


if __name__ == "__main__":
    {"debut": debut, "attendre": attendre}[sys.argv[1]](*sys.argv[2:])
