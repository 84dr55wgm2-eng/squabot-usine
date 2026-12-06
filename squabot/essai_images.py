"""05/12 : essai des générateurs d'images gratuits de secours (quota Cloudflare bloqué). Usage : python -m squabot.essai_images SORTIE
NVIDIA build (FLUX, clé NVIDIA_API_KEY déjà là, 40 req/min), Gemini (modèles « image » de la clé GEMINI_API_KEY), Pollinations anonyme."""
import base64, json, os, sys, time, urllib.parse, urllib.request
from pathlib import Path

PROMPT = ("Pixar-style 3D animated film still, a grumpy anthropomorphic watermelon judge with big expressive eyes wearing a "
          "black judge robe, sitting at a wooden courtroom bench, warm cinematic lighting, vertical 9:16 composition")


def _post(url, corps, entetes, t=180):
    req = urllib.request.Request(url, data=json.dumps(corps).encode(), headers={"Content-Type": "application/json", **entetes})
    return json.loads(urllib.request.urlopen(req, timeout=t).read())


def nvidia(sortie):
    k = os.environ.get("NVIDIA_API_KEY")
    if not k: return print("nvidia : pas de clé")
    # 05/12 : l'hébergé refuse « seed » (422) et ne sert que 1024×1024 (doc : « Only width=1024 is supported ») → recadré en 9:16
    # 05/12 : flux.1 schnell/dev → 504 au bout de 300 s (service muet) ; on essaie klein 4B et FLUX.3 klein, délai 150 s
    for modele, corps, taille in (("flux.2-klein-4b", {"steps": 4}, (768, 1344)), ("flux.2-klein-4b", {"steps": 4}, (1024, 1024)),
                                  ("flux.3-image-klein", {"steps": 28, "cfg_scale": 3.5}, (768, 1344)),
                                  ("flux.3-image-klein", {"steps": 28, "cfg_scale": 3.5}, (1024, 1024)),
                                  ("flux.1-schnell", {"steps": 4}, (1024, 1024))):
        t0 = time.time()
        try:
            r = _post(f"https://ai.api.nvidia.com/v1/genai/black-forest-labs/{modele}",
                      {"prompt": PROMPT, "width": taille[0], "height": taille[1], **corps},
                      {"Authorization": f"Bearer {k}", "Accept": "application/json"}, t=150)
            b = (r.get("artifacts") or [{}])[0].get("base64") or r.get("image")
            (sortie / f"nvidia-{modele}-{taille[0]}x{taille[1]}.jpg").write_bytes(base64.b64decode(b))
            print(f"nvidia {modele} {taille} : ok en {time.time() - t0:.0f} s", flush=True)
        except urllib.error.HTTPError as e:
            print(f"nvidia {modele} {taille} : HTTP {e.code} {e.read()[:300]} ({time.time() - t0:.0f} s)", flush=True)
        except Exception as e:
            print(f"nvidia {modele} {taille} : {e} ({time.time() - t0:.0f} s)", flush=True)


def gemini(sortie):
    k = os.environ.get("GEMINI_API_KEY")
    if not k: return print("gemini : pas de clé")
    base = "https://generativelanguage.googleapis.com/v1beta"
    mods = json.loads(urllib.request.urlopen(f"{base}/models?key={k}&pageSize=200", timeout=60).read()).get("models", [])
    images = [m["name"] for m in mods if "image" in m["name"] and "generateContent" in m.get("supportedGenerationMethods", [])]
    print("gemini modèles image :", images, flush=True)
    for m in images[:4]:
        t0 = time.time()
        try:
            r = _post(f"{base}/{m}:generateContent?key={k}", {"contents": [{"parts": [{"text": PROMPT}]}],
                      "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]}}, {})
            parts = r["candidates"][0]["content"]["parts"]
            b = next(p["inlineData"]["data"] for p in parts if "inlineData" in p)
            (sortie / f"gemini-{m.split('/')[-1]}.png").write_bytes(base64.b64decode(b))
            print(f"gemini {m} : ok en {time.time() - t0:.0f} s", flush=True)
        except urllib.error.HTTPError as e:
            print(f"gemini {m} : HTTP {e.code} {e.read()[:300]}", flush=True)
        except Exception as e:
            print(f"gemini {m} : {e}", flush=True)


def pollinations(sortie):
    t0 = time.time()
    try:
        u = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(PROMPT) + "?width=768&height=1344&seed=7&nologo=true"
        (sortie / "pollinations.jpg").write_bytes(urllib.request.urlopen(u, timeout=180).read())
        print(f"pollinations : ok en {time.time() - t0:.0f} s", flush=True)
    except Exception as e:
        print(f"pollinations : {e}", flush=True)


def horde(sortie):
    """AI Horde avec la clé du compte (AI_HORDE_KEY) : mesure l'attente réelle et les kudos."""
    k = os.environ.get("AI_HORDE_KEY")
    if not k: return print("horde : pas de clé")
    H = {"apikey": k, "Content-Type": "application/json", "Client-Agent": "squabot:1:squabot", "User-Agent": "squabot/1.0"}
    def req(m, u, d=None):
        r = urllib.request.Request("https://aihorde.net/api/v2" + u, data=json.dumps(d).encode() if d else None, headers=H, method=m)
        return json.loads(urllib.request.urlopen(r, timeout=60).read())
    try:
        moi = req("GET", "/find_user"); print("horde compte :", moi.get("username"), "kudos", moi.get("kudos"), flush=True)
        t0 = time.time()
        j = req("POST", "/generate/async", {"prompt": PROMPT, "models": ["Flux.1-Schnell fp8 (Compact)"], "r2": True, "nsfw": False,
                 "censor_nsfw": True, "params": {"width": 576, "height": 1024, "steps": 6, "cfg_scale": 1, "sampler_name": "k_euler", "n": 1}})
        while time.time() - t0 < 1500:
            s = req("GET", f"/generate/check/{j['id']}")
            if s.get("done") or s.get("faulted"): break
            print(f"horde {time.time() - t0:.0f} s : file {s.get('queue_position')}, attente {s.get('wait_time')} s", flush=True); time.sleep(30)
        for g in req("GET", f"/generate/status/{j['id']}").get("generations", []):
            rq = urllib.request.Request(g["img"], headers={"User-Agent": "squabot/1.0"})
            (sortie / "horde.webp").write_bytes(urllib.request.urlopen(rq, timeout=60).read())
        print(f"horde : fini en {time.time() - t0:.0f} s", flush=True)
    except urllib.error.HTTPError as e:
        print(f"horde : HTTP {e.code} {e.read()[:300]}", flush=True)
    except Exception as e:
        print(f"horde : {e}", flush=True)


def cloudflare(sortie):
    """Un seul appel FLUX.1-schnell : le compte dessine-t-il de nouveau ? (affiche le code d'erreur exact sinon)."""
    from . import dessin
    t0 = time.time()
    r = dessin.dessiner(PROMPT, sortie / "cloudflare.jpg", etapes=4)
    print(f"cloudflare : {'ok' if r else 'refusé'} en {time.time() - t0:.0f} s", flush=True)


def fiches(sortie):
    """06/12 : fiches Frigo, 2 designs comparés avec le style de la série (comme en production) :
    A = tête-fruit sur corps humain, peau du fruit partout (cou, mains) ; B = le fruit entier est le corps (bras et jambes)."""
    from . import dessin
    from .drama import avec_visage, MAINS
    style = ("3D Pixar animation movie still, cinematic lighting, shallow depth of field, highly detailed textures, vibrant colors, "
             "vertical composition, no text, no letters, no watermark")
    fond = "character design reference, single full body standing front view, neutral pose, plain light grey studio background"
    A = {"juge": "an elderly anthropomorphic watermelon judge: his whole head is a real round watermelon with dark green striped rind, "
                 "stern frowning cartoon eyes, bushy grey cartoon eyebrows, his neck and hands have the same green watermelon rind texture, "
                 "no human skin anywhere, strict black judicial robe with a white jabot",
         "ananas": "a smug anthropomorphic pineapple man: his whole head is a real golden pineapple with spiky green leaves on top, "
                   "a cartoon black moustache drawn on the pineapple, his neck and hands have the same golden pineapple skin texture, "
                   "no human skin anywhere, tattered grey janitor jumpsuit stained with dirt"}
    B = {"juge": "a cute Pixar cartoon character that is an entire whole watermelon with a face, small cartoon arms and legs, "
                 "stern frowning eyes and bushy grey eyebrows on the rind, wearing a tiny black judge robe with a white jabot",
         "ananas": "a cute Pixar cartoon character that is an entire whole pineapple with a face, small cartoon arms and legs, "
                   "smug eyes and a black cartoon moustache on the pineapple skin, spiky green leaves on top, wearing a tiny tattered grey janitor jumpsuit"}
    for lettre, d in (("A", A), ("B", B)):
        for nom, f in d.items():
            p = ", ".join((avec_visage(f) if lettre == "A" else f + ", " + "the face is drawn directly on the fruit skin, no human nose, no human skin",
                           fond, MAINS, style))
            r = dessin.dessiner_ref(p, sortie / f"{lettre}_{nom}.jpg")
            print(lettre, nom, "ok" if r else "refusé", flush=True)


if __name__ == "__main__":
    if "fiches" in sys.argv: fiches(Path(sys.argv[1])); raise SystemExit
    s = Path(sys.argv[1] if len(sys.argv) > 1 else "essai_images"); s.mkdir(parents=True, exist_ok=True)
    import sys as _s
    if "cloudflare" in _s.argv: cloudflare(s); raise SystemExit
    if "nvidia" in _s.argv: nvidia(s); raise SystemExit
    nvidia(s); horde(s); gemini(s); pollinations(s)
