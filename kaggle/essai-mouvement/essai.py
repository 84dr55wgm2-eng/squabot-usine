# Essai de mouvement Frigo Drama : même image, même voix, 3 moteurs (Wan2GP, carte T4 gratuite de Kaggle).
# H3 (consigne expressive) / Wan2.2 Lightning 4 étapes (sans voix) / InfiniteTalk (lèvres sur la voix).
# Chaque clip est mesuré (mouvement local, seuil 5) ; résultats dans /kaggle/working/sortie.
import os, subprocess, sys, time, json, urllib.request, shutil, glob
def sh(c): print("$", c, flush=True); return subprocess.run(c, shell=True)
sh("nvidia-smi --query-gpu=name,memory.total --format=csv; free -g; df -h /tmp /kaggle/working | tail -2")
ROOT = "/tmp/Wan2GP"
sh(f"git clone -q --depth 1 https://github.com/deepbeepmeep/Wan2GP.git {ROOT} && cd {ROOT} && git log -1 --format=%H")
import torch
open("/tmp/pins.txt", "w").write(f"torch=={torch.__version__.split('+')[0]}\n")
sh(f"cd {ROOT} && pip install -q --no-cache-dir -c /tmp/pins.txt -r requirements.txt 2>&1 | tail -5")
os.environ.update(HF_HOME="/tmp/hf", HF_HUB_CACHE="/tmp/hf/hub")
os.chdir(ROOT); sys.path.insert(0, ROOT)
SORTIE = "/kaggle/working/sortie"; os.makedirs(SORTIE, exist_ok=True)
BASE = "https://raw.githubusercontent.com/84dr55wgm2-eng/squabot-usine/main/kaggle/essai-mouvement/"
urllib.request.urlretrieve(BASE + "plan.jpg", "/tmp/plan.jpg"); urllib.request.urlretrieve(BASE + "voix.wav", "/tmp/voix.wav")

# Copie exacte de squabot.controle.mouvement_local (même mesure que le contrôle).
def mouvement_local(mp4, pas=0.5, dt=0.2):
    """05/12 (créateur, Frigo Drama : « un PowerPoint de merde ») : mouvement PROPRE de ce qu'on filme, zoom et panoramique
    retirés (flux optique moins le mouvement global de caméra), 95e centile par instant. Étalonné le 05/12 : images fixes
    animées 0,4 ; clips H3 quasi immobiles 2,8 ; vrais clips (manège, robot) 9 à 17. Rend la médiane (None si illisible)."""
    try:
        import cv2, numpy as np
    except Exception:
        return None
    c = cv2.VideoCapture(str(mp4)); fps = c.get(5) or 30; n = int(c.get(7)); res, t = [], 0.3
    while (t + dt) * fps < n - 1:
        fr = []
        for u in (t, t + dt):
            c.set(cv2.CAP_PROP_POS_FRAMES, int(u * fps)); ok, f = c.read()
            if not ok: break
            fr.append(cv2.cvtColor(cv2.resize(f, (270, 480)), cv2.COLOR_BGR2GRAY)[40:330])    # sans les sous-titres
        if len(fr) < 2: break
        fl = cv2.calcOpticalFlowFarneback(fr[0], fr[1], None, 0.5, 3, 15, 3, 5, 1.2, 0)
        h, w = fr[0].shape; ys, xs = np.mgrid[0:h:6, 0:w:6]
        p0 = np.stack([xs.ravel(), ys.ravel()], 1).astype(np.float32); d = fl[ys.ravel(), xs.ravel()]
        M, _ = cv2.estimateAffinePartial2D(p0, p0 + d, ransacReprojThreshold=1.0)
        if M is not None:
            r = np.linalg.norm(d - (p0 @ M[:, :2].T + M[:, 2] - p0), axis=1)
            res.append(float(np.percentile(r, 95)))
        t += pas
    c.release()
    return round(float(np.median(res)), 2) if res else None

ANCRE = "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n"
SCENE = ("3D Pixar-style animation in a courtroom. The old potato man with round glasses stands up from his seat, points "
         "an accusing finger at the arrogant pineapple, shakes his fist, leans forward and his whole body trembles with "
         "anger and emotion. Lively, expressive Pixar acting: big hand gestures, head moves, eyebrows and mouth very "
         "animated. Clear visible motion in every second.")
ESSAIS = [
 ("h3", {"model_type": "minimax_h3_fl2va_pruned_pi_dwd_4step", "image_prompt_type": "S", "audio_prompt_type": "AS",
         "audio_guide": "/tmp/voix.wav", "video_length": "5s",
         "prompt": ANCRE + "integrated_multimodal_description: [Shot 1] " + SCENE + " He says (S1) <d>[French] Tu m'as jeté sous la pluie. Aujourd'hui, la roue "
                   "a tourné.</d>\noverall_soundscape: A quiet courtroom murmur.\nnon_diegetic_music: N/A"}),
 ("wan22", {"model_type": "i2v_2_2_Enhanced_Lightning_v2", "image_prompt_type": "S", "video_length": 81, "prompt": SCENE}),
 ("infinitetalk", {"model_type": "infinitetalk", "image_prompt_type": "S", "audio_prompt_type": "A",
                   "audio_guide": "/tmp/voix.wav", "video_length": 81, "num_inference_steps": 20, "prompt": SCENE}),
]
from shared.api import init
t0 = time.time()
s = init(root=ROOT, output_dir=SORTIE, cli_args=["--attention", "sdpa", "--profile", "4"])
print("session prête", round(time.time() - t0), "s", flush=True)
rapport = {}
for nom, reg in ESSAIS:
    try: print("défauts", nom, json.dumps(s.get_default_settings(reg["model_type"]))[:800], flush=True)
    except Exception as e: print("défauts ?", nom, e, flush=True)
    reg = dict(reg, image_start="/tmp/plan.jpg", resolution="480x832", seed=42)
    t0 = time.time()
    try:
        job = s.submit_task(reg)
        for ev in job.events.iter(timeout=1):
            if ev.kind == "progress":
                p = ev.data; print("  ", nom, p.phase, p.current_step, "/", p.total_steps, round(time.time() - t0), "s", flush=True)
            elif ev.kind == "stream" and any(w in ev.data.text for w in ("rror", "OOM", "memory")):
                print("  >", ev.data.text[:300], flush=True)
        r = job.result(); dt = round(time.time() - t0)
        if r.success and r.generated_files:
            dst = f"{SORTIE}/{nom}.mp4"; shutil.copy(r.generated_files[0], dst)
            mv = mouvement_local(dst)
            sh(f"ffmpeg -v error -y -i {dst} -vf fps=2,scale=180:-1,tile=10x1 -frames:v 1 {SORTIE}/{nom}_planche.jpg")
            rapport[nom] = {"ok": True, "s": dt, "mouvement": mv, "passe": mv >= 5.0}
        else:
            rapport[nom] = {"ok": False, "s": dt, "erreurs": [e.message[:500] for e in r.errors]}
    except Exception as e:
        rapport[nom] = {"ok": False, "exception": repr(e)[:800]}
    print("FAIT" if rapport[nom].get("ok") else "RATE", nom, rapport[nom], flush=True)
    json.dump(rapport, open(f"{SORTIE}/rapport.json", "w"), indent=1)
    for f in glob.glob(f"{SORTIE}/*"):  # ne garder que nos fichiers
        if os.path.isfile(f) and not os.path.basename(f).split("_")[0].split(".")[0] in ("h3", "wan22", "infinitetalk", "rapport"): os.remove(f)
    sh(f"rm -rf {ROOT}/ckpts/* /tmp/hf/hub/*; df -h /tmp | tail -1")  # place disque pour le modèle suivant
print("RAPPORT", json.dumps(rapport), flush=True)
