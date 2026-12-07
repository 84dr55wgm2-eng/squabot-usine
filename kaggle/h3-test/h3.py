# Essai MiniMax H3 (vidéo + voix en un passage) via Wan2GP, sur la carte gratuite de Kaggle (T4 16 Go).
# Variante « Pruned 20B pi-DWD 4 étapes ». Images du drama → clips de 5 s, 480p. Résultats dans /kaggle/working/sortie.
import os, subprocess, sys, time, json, urllib.request, shutil, glob
def sh(c): print("$", c, flush=True); return subprocess.run(c, shell=True)
sh("nvidia-smi --query-gpu=name,memory.total --format=csv; free -g; df -h /tmp /kaggle/working | tail -2")
ROOT = "/tmp/Wan2GP"
sh(f"git clone -q --depth 1 https://github.com/deepbeepmeep/Wan2GP.git {ROOT} && cd {ROOT} && git log -1 --format=%H")
import torch
pins = f"torch=={torch.__version__.split('+')[0]}\n"
open("/tmp/pins.txt", "w").write(pins)
sh(f"cd {ROOT} && pip install -q --no-cache-dir -c /tmp/pins.txt -r requirements.txt 2>&1 | tail -5")
os.environ.update(HF_HOME="/tmp/hf", HF_HUB_CACHE="/tmp/hf/hub")
os.chdir(ROOT); sys.path.insert(0, ROOT)
SORTIE = "/kaggle/working/sortie"; os.makedirs(SORTIE, exist_ok=True)
BASE = "https://raw.githubusercontent.com/84dr55wgm2-eng/squabot-usine/main/kaggle/h3-test/"
for k in ("p01", "p10"): urllib.request.urlretrieve(BASE + k + ".jpg", f"/tmp/{k}.jpg")
ANCRE = "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n"
CLIPS = {
 "p01": ANCRE + "integrated_multimodal_description: [Shot 1] 3D Pixar-style animation. At night in heavy rain, the elderly potato man "
        "with round glasses stands on old stone steps, his shoulders shaking as he cries. He slowly lifts his head toward camera "
        "and says in a trembling voice (S1) <d>[French] Trente ans... et elle me jette comme un vieux sac.</d> The camera slowly "
        "pushes in on his wet face, raindrops splash on his cardigan.\n"
        "overall_soundscape: Heavy rain on stone, distant thunder, a shaky breath.\nnon_diegetic_music: A soft sad piano note.",
 "p10": ANCRE + "integrated_multimodal_description: [Shot 1] 3D Pixar-style animation. In the rain under a glowing streetlight, the "
        "avocado woman holds a red umbrella over the old potato man sitting on a bench. She leans toward him, smiles kindly and "
        "says softly (S1) <d>[French] Venez, vous allez attraper froid.</d> He looks up at her, surprised and grateful.\n"
        "overall_soundscape: Rain on the umbrella, a quiet street.\nnon_diegetic_music: N/A",
}
from shared.api import init
t0 = time.time()
s = init(root=ROOT, output_dir=SORTIE, cli_args=["--attention", "sdpa", "--profile", "4"])
print("session prête", round(time.time() - t0), "s", flush=True)
MODELE = "minimax_h3_fl2va_pruned_pi_dwd_4step"
try: print("défauts", json.dumps(s.get_default_settings(MODELE))[:1500], flush=True)
except Exception as e: print("défauts ?", e, flush=True)
rapport = {}
for k, prompt in CLIPS.items():
    t0 = time.time()
    reg = {"model_type": MODELE, "prompt": prompt, "image_start": f"/tmp/{k}.jpg", "image_prompt_type": "S",
           "resolution": "480x832", "video_length": "5s", "seed": 42}
    try:
        job = s.submit_task(reg)
        for ev in job.events.iter(timeout=1):
            if ev.kind == "progress":
                p = ev.data; print("  ", k, p.phase, p.current_step, "/", p.total_steps, round(time.time() - t0), "s", flush=True)
            elif ev.kind == "stream" and any(w in ev.data.text for w in ("rror", "Download", "OOM", "memory")):
                print("  >", ev.data.text[:300], flush=True)
        r = job.result()
        dt = round(time.time() - t0)
        if r.success:
            for i, f in enumerate(r.generated_files):
                shutil.copy(f, f"{SORTIE}/h3_{k}{'' if i == 0 else '_' + str(i)}{os.path.splitext(f)[1]}")
            rapport[k] = {"ok": True, "s": dt, "fichiers": [os.path.basename(f) for f in r.generated_files]}
            print("FAIT", k, dt, "s", r.generated_files, flush=True)
        else:
            rapport[k] = {"ok": False, "s": dt, "erreurs": [e.message[:500] for e in r.errors]}
            print("RATE", k, rapport[k], flush=True)
    except Exception as e:
        rapport[k] = {"ok": False, "exception": repr(e)[:800]}; print("RATE", k, repr(e)[:800], flush=True)
    json.dump(rapport, open(f"{SORTIE}/rapport.json", "w"), indent=1)
print("RAPPORT", json.dumps(rapport), flush=True)
sh(f"ls -la {SORTIE}; du -sh /tmp/hf {ROOT}/ckpts 2>/dev/null; nvidia-smi --query-gpu=memory.used --format=csv")
