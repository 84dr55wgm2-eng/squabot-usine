# Dessins du drama sur le GPU gratuit de Kaggle (relais quand le quota Cloudflare est épuisé, leçon « service-bloque-relais »).
# Même modèle que Cloudflare : FLUX.2 [klein] 4B (Apache-2.0), mêmes fiches de personnages en références.
# Entrées (dataset privé squabot-dessins-entrees, préparé par squabot/dessin_kaggle.py) : travaux.json.
# Sorties : /kaggle/working/<vidéo>/<clé>.jpg + rapport.json
import base64, glob, io, json, os, subprocess, time
T0 = time.time()
TRAVAUX = json.load(open(sorted(glob.glob("/kaggle/input/**/travaux.json", recursive=True))[0]))
def sh(c): print("$", c, flush=True); return subprocess.run(c, shell=True)
sh("nvidia-smi --query-gpu=name,memory.total --format=csv")
sh('pip install -q --no-cache-dir "diffusers==0.43.0" "transformers>=4.56" accelerate 2>&1 | tail -2')
os.environ.update(HF_HOME="/tmp/hf", HF_HUB_CACHE="/tmp/hf/hub")
import numpy as np, torch
from PIL import Image
from diffusers import Flux2KleinPipeline

SORTIE = "/kaggle/working"
rapport = {"gpu": torch.cuda.get_device_name(0), "images": {}}


def charger(dtype):
    p = Flux2KleinPipeline.from_pretrained("black-forest-labs/FLUX.2-klein-4B", torch_dtype=dtype)
    p.enable_model_cpu_offload()
    return p


def ratee(im):
    """Image noire / uniforme (calcul en fp16 qui déborde) → à refaire autrement."""
    a = np.asarray(im.convert("L"), dtype=np.float32)
    return a.std() < 4 or a.max() < 12


def fond_studio(im):
    """Même mesure que squabot/drama.py : coins unis = fond de fiche recopié au lieu d'un décor."""
    a = np.asarray(im.convert("RGB").resize((96, 168))).astype(float)
    c = np.concatenate([a[:30, :18].reshape(-1, 3), a[:30, -18:].reshape(-1, 3), a[-40:-10, :12].reshape(-1, 3), a[-40:-10, -12:].reshape(-1, 3)])
    return float((c.max(1) - c.min(1)).mean()) < 10


def ref_image(r, vid):
    if r.get("b64"): return Image.open(io.BytesIO(base64.b64decode(r["b64"]))).convert("RGB")
    f = f"{SORTIE}/{vid}/{r['cle']}.jpg"                 # fiche dessinée plus haut dans ce même lot
    if os.path.exists(f):
        im = Image.open(f).convert("RGB"); im.thumbnail((508, 508)); return im
    return None


# fp16 d'abord (T4 et P100 n'ont pas de bf16 natif) ; si l'image sort noire, on recharge en bf16
DTYPE = torch.bfloat16 if torch.cuda.get_device_capability(0)[0] >= 8 else torch.float16
pipe = charger(DTYPE)
rapport["dtype"] = str(DTYPE)
print(f"modèle chargé en {time.time() - T0:.0f} s ({DTYPE})", flush=True)
for t in sorted(TRAVAUX, key=lambda t: (t["vid"], not t["cle"].startswith("fiche_"))):     # fiches d'abord (servent de refs)
    os.makedirs(f"{SORTIE}/{t['vid']}", exist_ok=True)
    refs = [im for im in (ref_image(r, t["vid"]) for r in t.get("refs", [])) if im is not None][:4]
    prompt, graine = t["prompt"], t["graine"]
    t1, essais = time.time(), []
    for essai in range(3):
        kw = dict(prompt=prompt[:2000], height=t["h"], width=t["w"], guidance_scale=1.0, num_inference_steps=4,
                  generator=torch.Generator("cpu").manual_seed(graine))
        if refs: kw["image"] = refs
        try:
            im = pipe(**kw).images[0]
        except Exception as e:
            print(f"{t['cle']} : erreur {e}", flush=True); essais.append(str(e)[:120]); break
        if ratee(im):
            essais.append("noire")
            if DTYPE == torch.float16:                   # fp16 déborde : bascule bf16 pour tout le reste du lot
                del pipe; torch.cuda.empty_cache(); DTYPE = torch.bfloat16; pipe = charger(DTYPE); rapport["dtype"] = "bf16 (fp16 noir)"
            continue
        if not t["cle"].startswith("fiche_") and fond_studio(im):
            essais.append("studio"); graine = 7 + essai * 31 + len(t["cle"])
            if not prompt.startswith("cinematic film scene"): prompt = "cinematic film scene with a fully detailed setting, " + prompt
            continue
        im.save(f"{SORTIE}/{t['vid']}/{t['cle']}.jpg", "JPEG", quality=92)
        essais.append("ok"); break
    rapport["images"][f"{t['vid']}/{t['cle']}"] = {"essais": essais, "s": round(time.time() - t1, 1), "refs": len(refs)}
    print(f"{t['vid']}/{t['cle']} : {essais[-1] if essais else '?'} ({time.time() - t1:.1f} s, {len(refs)} réf.)", flush=True)
rapport["duree_s"] = round(time.time() - T0)
json.dump(rapport, open(f"{SORTIE}/rapport.json", "w"), indent=1)
print("fini en", rapport["duree_s"], "s", flush=True)
