"""07/12 (créateur : abonnement ElevenLabs pour des voix « vraiment humaines ») : casting des voix françaises d'homme de la
bibliothèque ElevenLabs. Chaque voix lit le même extrait d'un vrai script de chaque chaîne → sortie/casting/*.mp3 + liste.json
(à écouter par le créateur ; on retient une voix par chaîne dans comptes/<chaîne>.yaml : voix.voix_eleven).
Usage : python outils/casting_eleven.py [nb_voix=12]"""
import json, os, sys, urllib.parse, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from squabot import config

CLE = os.environ["ELEVENLABS_API_KEY"].strip()
H = {"xi-api-key": CLE, "Content-Type": "application/json"}
API = "https://api.elevenlabs.io"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 12
sortie = Path("sortie/casting"); sortie.mkdir(parents=True, exist_ok=True)


def appel(chemin, corps=None, brut=False):
    req = urllib.request.Request(API + chemin, data=json.dumps(corps).encode() if corps is not None else None,
                                 method="POST" if corps is not None else "GET", headers=H)
    with urllib.request.urlopen(req, timeout=300) as r: return r.read() if brut else json.load(r)


abonnement = appel("/v1/user/subscription")
print(f"::notice title=abonnement::{abonnement.get('tier')} — {abonnement.get('character_count')}/{abonnement.get('character_limit')} crédits utilisés")

voix = []
for age in ("young", "middle_aged"):
    q = urllib.parse.urlencode({"page_size": 40, "language": "fr", "gender": "male", "age": age, "sort": "usage_character_count_1y"})
    voix += appel(f"/v1/shared-voices?{q}").get("voices") or []
# accent de France d'abord (créateur, 07/12 : « pas québécois »)
voix.sort(key=lambda v: (0 if str(v.get("accent", "")).lower() in ("parisian", "standard", "french", "") else 1,
                         -(v.get("usage_character_count_1y") or 0)))
voix = [v for v in voix if "canad" not in str(v.get("accent", "")).lower() and "quebec" not in str(v.get("accent", "")).lower()][:N]

extraits = {}
for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json"), reverse=True):
    try: v = json.loads(f.read_text())
    except Exception: continue
    if v.get("compte") and v.get("script") and v.get("statut") in ("envoyee", "prete", "publie") and v["compte"] not in extraits:
        extraits[v["compte"]] = " ".join(v["script"].split())[:420]

# 1) Extraits de démonstration de la bibliothèque : GRATUITS (aucun crédit). 2) Seules les LIRE premières voix lisent un vrai
# extrait de script (≈ 300 crédits chacune) : le casting coûte ~1 % du mois, pas 20 %.
LIRE = int(os.environ.get("LIRE", "4"))
texte = next(iter(extraits.values()), "")[:300]
deja = {x["voice_id"] for x in appel("/v2/voices?page_size=100").get("voices") or []}
liste = []
for i, v in enumerate(voix):
    vid, nom = v["voice_id"], str(v.get("name", v["voice_id"]))[:24].replace(" ", "_").replace("/", "-")
    try:
        if v.get("preview_url"):
            with urllib.request.urlopen(v["preview_url"], timeout=60) as r: (sortie / f"{i:02d}_demo_{nom}.mp3").write_bytes(r.read())
        if i < LIRE and texte:
            if vid not in deja:
                appel(f"/v1/voices/add/{v['public_owner_id']}/{vid}", {"new_name": f"casting {nom}"[:40]})
            mp3 = appel(f"/v1/text-to-speech/{vid}?output_format=mp3_44100_128",
                        {"text": texte, "model_id": "eleven_multilingual_v2", "language_code": "fr"}, brut=True)
            (sortie / f"{i:02d}_script_{nom}.mp3").write_bytes(mp3)
        liste.append({"n": i, **{k: v.get(k) for k in ("voice_id", "name", "accent", "age", "descriptive", "description", "use_case")}})
        print(f"::notice title={i:02d} {v.get('name')}::{v.get('accent')} {v.get('age')} — {str(v.get('description'))[:150]}")
    except Exception as e:
        print(f"::warning title={v.get('name')}::{getattr(e, 'read', lambda: b'')()[:200]!r} {e}")
(sortie / "liste.json").write_text(json.dumps({"extraits": extraits, "voix": liste}, ensure_ascii=False, indent=1))
