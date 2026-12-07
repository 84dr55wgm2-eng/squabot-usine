"""07/12 (créateur : « tout ce que Google peut nous aider à faire ») : liste ce que chaque clé Gemini ouvre (texte, image,
musique, vidéo, voix). Lecture seule, gratuit : n'appelle que la liste des modèles."""
import json, os, urllib.request

for nom in ("GEMINI_API_KEY", "GEMINI_CLE_PRO"):
    cle = (os.environ.get(nom) or "").strip()
    if not cle: print(f"::warning::{nom} absente"); continue
    modeles, page = [], ""
    while True:
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000&pageToken={page}",
                                     headers={"x-goog-api-key": cle})
        d = json.load(urllib.request.urlopen(req, timeout=60))
        modeles += d.get("models", []); page = d.get("nextPageToken")
        if not page: break
    lignes = sorted(f"{m['name'][7:]} [{','.join(x.replace('generateContent', 'gen').replace('Content', '') for x in m.get('supportedGenerationMethods', []))}]"
                    for m in modeles)
    print(f"::notice title={nom} ({len(lignes)} modèles)::" + " | ".join(lignes))
