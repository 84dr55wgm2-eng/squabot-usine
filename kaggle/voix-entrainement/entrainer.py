# 07/12 (créateur : « on doit entraîner nos voix », « je veux juste qu'il parle comme un humain ») : entraînement LoRA de
# VoxCPM2 sur une voix française d'homme de livres audio LIBRES (Multilingual LibriSpeech, CC-BY 4.0), sur la carte
# graphique gratuite de Kaggle. Sortie : poids LoRA + essais lus sur de vrais scripts, avant/après, à écouter.
# Lancé par .github/workflows/voix-entrainement.yml
import json, os, subprocess, sys, time
from pathlib import Path
T0 = time.time(); W = Path("/kaggle/working"); OUT = W / "sortie"; OUT.mkdir(exist_ok=True)
def log(*a): print(f"[{round(time.time() - T0)} s]", *a, flush=True)
subprocess.run("pip install -q 'voxcpm @ git+https://github.com/OpenBMB/VoxCPM' datasets==3.6.0 librosa soundfile faster-whisper==1.2.1", shell=True, check=True)
subprocess.run(f"git clone -q --depth 1 https://github.com/OpenBMB/VoxCPM {W}/voxcpm", shell=True, check=True)
log("installation faite")
import numpy as np, soundfile as sf, librosa, torch
log("GPU", torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "-")
MINUTES = float(os.environ.get("MINUTES", "60")); PAS = int(os.environ.get("PAS", "1500"))

# 1) Voix d'homme française de livres audio libres : on écoute ~6000 extraits, on garde le locuteur masculin (hauteur
#    médiane 85-150 Hz) qui a le plus de matière et la voix la plus vivante (hauteur qui varie le plus).
from datasets import load_dataset
ds = load_dataset("facebook/multilingual_librispeech", "french", split="train", streaming=True)
par = {}
for i, ex in enumerate(ds):
    if i >= 6000: break
    a = ex["audio"]; y = np.asarray(a["array"], np.float32); sr = a["sampling_rate"]
    if sr != 16000: y = librosa.resample(y, orig_sr=sr, target_sr=16000)
    f0 = librosa.yin(y, fmin=60, fmax=300, sr=16000); f0 = f0[(f0 > 60) & (f0 < 300)]
    if len(f0) < 20: continue
    s = par.setdefault(ex["speaker_id"], {"n": 0, "duree": 0.0, "f0": [], "ex": []})
    s["duree"] += len(y) / 16000; s["f0"].append(float(np.median(f0))); s["ex"].append((y, ex["transcript"], float(np.std(f0))))
log(len(par), "locuteurs écoutés")
hommes = {k: s for k, s in par.items() if 85 <= np.median(s["f0"]) <= 150 and s["duree"] >= 20 * 60}
if not hommes: hommes = {k: s for k, s in par.items() if 85 <= np.median(s["f0"]) <= 150}
choix = max(hommes, key=lambda k: (min(hommes[k]["duree"], MINUTES * 60), np.mean([e[2] for e in hommes[k]["ex"]])))
s = hommes[choix]; log("locuteur", choix, round(s["duree"] / 60, 1), "min, hauteur", round(float(np.median(s["f0"]))), "Hz")
for k in list(par):
    if k != choix: del par[k]

# 2) Transcription avec ponctuation (Whisper) : les transcriptions MLS n'ont ni majuscules ni ponctuation, or la
#    ponctuation guide les pauses et l'intonation.
from faster_whisper import WhisperModel
wm = WhisperModel("large-v3", device="cuda", compute_type="float16")
D = W / "donnees"; D.mkdir(exist_ok=True); lignes, tot = [], 0.0
for j, (y, brut, _) in enumerate(s["ex"]):
    if tot >= MINUTES * 60: break
    p = D / f"{j:04d}.wav"; sf.write(p, y, 16000)
    segs, _ = wm.transcribe(str(p), language="fr", beam_size=1)
    txt = " ".join(x.text.strip() for x in segs).strip() or brut
    lignes.append({"audio": str(p), "text": txt}); tot += len(y) / 16000
(W / "train.jsonl").write_text("\n".join(json.dumps(l, ensure_ascii=False) for l in lignes))
del wm; torch.cuda.empty_cache()
log(len(lignes), "extraits,", round(tot / 60, 1), "min ; exemple :", lignes[0]["text"][:120])

# 3) Entraînement LoRA
from huggingface_hub import snapshot_download
base = snapshot_download("openbmb/VoxCPM2", local_dir=str(W / "VoxCPM2"))
import yaml
conf = yaml.safe_load(open(f"{W}/voxcpm/conf/voxcpm_v2/voxcpm_finetune_lora.yaml"))
conf.update({"pretrained_path": base, "train_manifest": str(W / "train.jsonl"), "num_workers": 2, "preprocessing_num_workers": 2,
             "num_iters": PAS, "max_steps": PAS, "save_interval": PAS // 3, "valid_interval": 10 ** 9,
             "save_path": str(W / "lora"), "tensorboard": str(W / "tb")})
yaml.safe_dump(conf, open(W / "lora.yaml", "w"))
r = subprocess.run(f"cd {W}/voxcpm && python scripts/train_voxcpm_finetune.py --config_path {W}/lora.yaml 2>&1 | tail -60", shell=True, capture_output=True, text=True)
print(r.stdout[-6000:], r.stderr[-2000:], flush=True)
log("entraînement fini")

# 4) Essais : la même phrase de nos chaînes, voix de base puis voix entraînée
ESSAIS = ["Ce joueur a tenté de faire évader toute une prison… sans aucune arme. Et franchement, personne ne l'avait vu venir.",
          "Quatre buts d'affilée ! Le Brésilien de Fulham vient de mettre tout le stade debout. Regarde bien la troisième frappe.",
          "Attends, regarde sa main… Là ! Il vient de couper la bouteille en deux, d'un seul coup. Dis-moi en commentaire si t'aurais osé."]
ckpts = sorted((W / "lora").glob("step_*")) or sorted((W / "lora").glob("*"))
log("points de sauvegarde :", [c.name for c in ckpts])
for i, t in enumerate(ESSAIS):
    subprocess.run(f"cd {W}/voxcpm && python - <<'PY'\nfrom voxcpm import VoxCPM\nimport soundfile as sf\nm = VoxCPM.from_pretrained('{base}', load_denoiser=False)\n"
                   f"sf.write('{OUT}/base_{i}.wav', m.generate(text={t!r}), m.tts_model.sample_rate)\nPY", shell=True)
    for c in ckpts[-2:]:
        subprocess.run(f"cd {W}/voxcpm && python scripts/test_voxcpm_lora_infer.py --lora_ckpt {c} --text {json.dumps(t)} --output {OUT}/{c.name}_{i}.wav", shell=True)
if ckpts:
    subprocess.run(f"cp -r {ckpts[-1]} {OUT}/lora_final", shell=True)
json.dump({"locuteur": choix, "minutes": round(tot / 60, 1), "pas": PAS, "duree_s": round(time.time() - T0)}, open(OUT / "bilan.json", "w"))
log("terminé")
