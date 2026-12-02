# Drama en vrais clips : MiniMax H3 (Wan2GP, 20B élagué, 4 étapes) sur la T4 gratuite de Kaggle.
# Chaque plan : image de départ + morceau de NOTRE voix gardé comme bande son (mode AS) → la bouche suit la voix.
# Entrées préparées par squabot/drama_h3.py (preparer), dans un dataset Kaggle privé. Sorties : /kaggle/working/h3_<plan>.mp4 + rapport.json
import os, subprocess, sys, time, json, base64, shutil
import glob
TRAVAUX = json.load(open(sorted(glob.glob("/kaggle/input/**/travaux.json", recursive=True))[0]))   # dataset privé squabot-drama-h3-entrees
def sh(c): print("$", c, flush=True); return subprocess.run(c, shell=True)
sh("nvidia-smi --query-gpu=name,memory.total --format=csv")
ROOT = "/tmp/Wan2GP"
sh(f"git clone -q --depth 1 https://github.com/deepbeepmeep/Wan2GP.git {ROOT} && cd {ROOT} && git log -1 --format=%H")
import torch
open("/tmp/pins.txt", "w").write(f"torch=={torch.__version__.split('+')[0]}\n")
sh(f"cd {ROOT} && pip install -q --no-cache-dir -c /tmp/pins.txt -r requirements.txt 2>&1 | tail -3")
os.environ.update(HF_HOME="/tmp/hf", HF_HUB_CACHE="/tmp/hf/hub")
os.chdir(ROOT); sys.path.insert(0, ROOT)
SORTIE = "/kaggle/working"; TMP = "/tmp/drama"; os.makedirs(TMP, exist_ok=True)
from shared.api import init
s = init(root=ROOT, output_dir=TMP, cli_args=["--attention", "sdpa", "--profile", "4"])
MODELE = "minimax_h3_fl2va_pruned_pi_dwd_4step"
rapport = {}
for t in TRAVAUX:
    k = t["cle"]; t0 = time.time()
    img, son = f"{TMP}/{k}.jpg", f"{TMP}/{k}.ogg"
    open(img, "wb").write(base64.b64decode(t["image"])); open(son, "wb").write(base64.b64decode(t["son"]))
    sh(f"ffmpeg -loglevel error -y -i {son} -ar 44100 -ac 2 {TMP}/{k}.wav")
    reg = {"model_type": MODELE, "prompt": t["prompt"], "image_start": img, "image_prompt_type": "S",
           "audio_prompt_type": "AS", "audio_guide": f"{TMP}/{k}.wav",
           "resolution": "480x832", "video_length": t["images"], "seed": 42}
    try:
        job = s.submit_task(reg)
        for ev in job.events.iter(timeout=1):
            if ev.kind == "stream" and any(w in ev.data.text for w in ("rror", "OOM", "memory")): print("  >", ev.data.text[:300], flush=True)
        r = job.result(); dt = round(time.time() - t0)
        if r.success and r.generated_files:
            shutil.copy(r.generated_files[0], f"{SORTIE}/h3_{k}.mp4")
            rapport[k] = {"ok": True, "s": dt}; print("FAIT", k, dt, "s", flush=True)
        else:
            rapport[k] = {"ok": False, "s": dt, "erreurs": [e.message[:400] for e in (r.errors or [])]}; print("RATE", k, rapport[k], flush=True)
    except Exception as e:
        rapport[k] = {"ok": False, "exception": repr(e)[:600]}; print("RATE", k, repr(e)[:600], flush=True)
    json.dump(rapport, open(f"{SORTIE}/rapport.json", "w"), indent=1)
print("RAPPORT", json.dumps(rapport), flush=True)
