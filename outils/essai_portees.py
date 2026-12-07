"""07/12 : quelles permissions YouTube Google accepte-t-il dans le branchement par code (appareil) ? Lecture seule :
les codes demandés ne sont jamais montrés à personne et expirent seuls."""
import json, os, urllib.parse, urllib.request
cid = os.environ["GOOGLE_CLIENT_ID"]
for nom, p in (("youtube", "https://www.googleapis.com/auth/youtube"),
               ("force-ssl", "https://www.googleapis.com/auth/youtube.force-ssl"),
               ("analytics", "https://www.googleapis.com/auth/yt-analytics.readonly")):
    req = urllib.request.Request("https://oauth2.googleapis.com/device/code", urllib.parse.urlencode({"client_id": cid, "scope": p}).encode())
    try: r = json.load(urllib.request.urlopen(req, timeout=20)); ok = "user_code" in r
    except urllib.error.HTTPError as e: r = json.loads(e.read() or b"{}"); ok = False
    print(f"::notice title=portée {nom}::{'acceptée' if ok else 'refusée : ' + str(r.get('error'))}")
