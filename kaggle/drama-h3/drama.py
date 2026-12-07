# Drama en vrais clips : MiniMax H3 (Wan2GP, 20B élagué, 4 étapes) sur la T4 gratuite de Kaggle.
# Chaque plan : image de départ + morceau de NOTRE voix gardé comme bande son (mode AS) → la bouche suit la voix.
# Entrées préparées par squabot/drama_h3.py (preparer), dans un dataset Kaggle privé. Sorties : /kaggle/working/h3_<plan>.mp4 + rapport.json
import os, subprocess, sys, time, json, base64, shutil
import glob
TRAVAUX = json.load(open(sorted(glob.glob("/kaggle/input/**/travaux.json", recursive=True))[0]))   # dataset privé squabot-drama-h3-entrees
def sh(c): print("$", c, flush=True); return subprocess.run(c, shell=True)
sh("nvidia-smi --query-gpu=name,memory.total --format=csv")
ROOT = "/tmp/Wan2GP"
WAN2GP = "5c3d1d9eff572128397cd26bcc5d6adaca38549a"     # version figée (03/12) : code tiers jamais pris « au dernier commit »
sh(f"git init -q {ROOT} && cd {ROOT} && git fetch -q --depth 1 https://github.com/deepbeepmeep/Wan2GP.git {WAN2GP} && git checkout -q FETCH_HEAD && git log -1 --format=%H")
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
T0 = time.time()


def note(clip):
    """Mesure d'un clip (plus c'est haut, plus il est raté) : dérive de l'image par rapport au départ (le perso se
    déforme, le décor coule) + saccades (un saut brutal entre deux images). Défaut 2 du 1er drama."""
    import cv2, numpy as np
    cap = cv2.VideoCapture(clip); F = []
    while True:
        ok, f = cap.read()
        if not ok: break
        F.append(cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (60, 104), interpolation=cv2.INTER_AREA).astype("float32"))
    if len(F) < 8: return 99.0, {}
    F = np.stack(F); d = np.abs(np.diff(F, axis=0)).mean((1, 2))
    derive = float(np.abs(F[len(F) // 2:] - F[0]).mean() / 255)
    saccade = float(d.max() / (np.median(d) + 0.5))
    return round(derive * 5 + 2 * max(0.0, saccade - 3), 3), {"derive": round(derive, 4), "saccade": round(saccade, 2)}


def faire(t, graine, suffixe=""):
    k = t["cle"]; t0 = time.time()
    img, son = f"{TMP}/{k}.jpg", f"{TMP}/{k}.ogg"
    open(img, "wb").write(base64.b64decode(t["image"])); open(son, "wb").write(base64.b64decode(t["son"]))
    sh(f"ffmpeg -loglevel error -y -i {son} -ar 44100 -ac 2 {TMP}/{k}.wav")
    reg = {"model_type": MODELE, "prompt": t["prompt"], "image_start": img, "image_prompt_type": "S",
           "audio_prompt_type": "AS", "audio_guide": f"{TMP}/{k}.wav",
           "resolution": "480x832", "video_length": t["images"], "seed": graine}
    if t.get("refs"):     # Ref2VA : le plan + les fiches des persos en références (visages stables d'un plan à l'autre)
        refs = [img]
        for i, r in enumerate(t["refs"]):
            f = f"{TMP}/{k}_ref{i}.jpg"; open(f, "wb").write(base64.b64decode(r)); refs.append(f)
        reg = {"model_type": "minimax_h3_ref2va_pruned_pdd", "prompt": t["prompt_ref"], "image_refs": refs,
               "video_prompt_type": "I", "audio_prompt_type": "AS", "audio_guide": f"{TMP}/{k}.wav",
               "guidance_scale": 1, "flow_shift": 12, "resolution": "480x832", "video_length": t["images"], "seed": graine}
    try:
        job = s.submit_task(reg)
        for ev in job.events.iter(timeout=1):
            if ev.kind == "stream" and any(w in ev.data.text for w in ("rror", "OOM", "memory")): print("  >", ev.data.text[:300], flush=True)
        r = job.result(); dt = round(time.time() - t0)
        if r.success and r.generated_files:
            out = f"{SORTIE}/h3_{k}{suffixe}.mp4"; shutil.copy(r.generated_files[0], out)
            n, det = note(out)
            print("FAIT", k, suffixe, dt, "s note", n, det, flush=True)
            return {"ok": True, "s": dt, "graine": graine, "note": n, **det}
        res = {"ok": False, "s": dt, "erreurs": [e.message[:400] for e in (r.errors or [])]}
    except Exception as e:
        res = {"ok": False, "exception": repr(e)[:600]}
    print("RATE", k, suffixe, res, flush=True); return res


for t in TRAVAUX:
    rapport[t["cle"]] = faire(t, (t.get("graines") or [42, 1234])[0])
    json.dump(rapport, open(f"{SORTIE}/rapport.json", "w"), indent=1)

# 2e passe : les pires clips (note nettement au-dessus de la médiane) refaits avec une autre graine ; on garde le meilleur.
import statistics
notes = {k: r["note"] for k, r in rapport.items() if r.get("ok")}
if len(notes) >= 4:
    med = statistics.median(notes.values()) if len(notes) >= 4 else 99
    # 04/12 : note > 3 = saut d'image (saccade : lunettes/visage qui changent d'un coup), refait même si la médiane est haute
    pires = sorted((k for k, n in notes.items() if n > max(1.3 * med, med + 0.3) or n > 3), key=lambda k: -notes[k])[:8]
    pires += [t["cle"] for t in TRAVAUX if not rapport[t["cle"]].get("ok")]
    print("A REFAIRE", pires, "médiane", med, flush=True)
    for t in TRAVAUX:
        k = t["cle"]
        if k not in pires: continue
        if time.time() - T0 > 4.4 * 3600: print("plus le temps pour", k, flush=True); break
        r2 = faire(t, (t.get("graines") or [42, 1234])[1], "_b")
        if r2.get("ok") and (not rapport[k].get("ok") or r2["note"] < rapport[k]["note"]):
            os.replace(f"{SORTIE}/h3_{k}_b.mp4", f"{SORTIE}/h3_{k}.mp4"); r2["refait"] = True; rapport[k] = r2
            print("GARDE 2e", k, flush=True)
        elif os.path.exists(f"{SORTIE}/h3_{k}_b.mp4"):
            os.remove(f"{SORTIE}/h3_{k}_b.mp4"); rapport[k]["essai2"] = r2.get("note")
        json.dump(rapport, open(f"{SORTIE}/rapport.json", "w"), indent=1)
print("RAPPORT", json.dumps(rapport), flush=True)
