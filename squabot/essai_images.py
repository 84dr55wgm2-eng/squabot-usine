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
    for modele, corps in (("flux.1-schnell", {"steps": 4}), ("flux.1-dev", {"mode": "base", "cfg_scale": 3.5, "steps": 30}),
                          ("flux.1-kontext-dev", None)):
        if corps is None: continue
        t0 = time.time()
        try:
            r = _post(f"https://ai.api.nvidia.com/v1/genai/black-forest-labs/{modele}",
                      {"prompt": PROMPT, "width": 768, "height": 1344, "seed": 7, **corps},
                      {"Authorization": f"Bearer {k}", "Accept": "application/json"})
            b = (r.get("artifacts") or [{}])[0].get("base64") or r.get("image")
            (sortie / f"nvidia-{modele}.jpg").write_bytes(base64.b64decode(b))
            print(f"nvidia {modele} : ok en {time.time() - t0:.0f} s", flush=True)
        except urllib.error.HTTPError as e:
            print(f"nvidia {modele} : HTTP {e.code} {e.read()[:300]}", flush=True)
        except Exception as e:
            print(f"nvidia {modele} : {e}", flush=True)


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


if __name__ == "__main__":
    s = Path(sys.argv[1] if len(sys.argv) > 1 else "essai_images"); s.mkdir(parents=True, exist_ok=True)
    nvidia(s); gemini(s); pollinations(s)
