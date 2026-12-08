# Clonage de NOS voix Gemini (08/12) : référence ~12 s + texte exact → même phrase test dite par le clone. GPU (Modal/Kaggle).
import glob, os, subprocess, sys, time
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "voxcpm @ git+https://github.com/OpenBMB/VoxCPM", "soundfile"], check=True)
import soundfile as sf, torch
from voxcpm import VoxCPM
E_, S = "/kaggle/input/entrees", "/kaggle/working"
m = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False, optimize=False, device="cuda" if torch.cuda.is_available() else "cpu")
for ref in sorted(glob.glob(f"{E_}/*.wav")):
    cid = os.path.basename(ref)[:-4]
    txt = open(ref[:-4] + ".txt", encoding="utf-8").read().strip(); test = open(ref[:-4] + ".test.txt", encoding="utf-8").read().strip()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", ref, f"{S}/{cid}-original.mp3"])
    for essai in (1, 2):
        t0 = time.time(); torch.manual_seed(essai)
        w = m.generate(text=test, prompt_wav_path=ref, prompt_text=txt, reference_wav_path=ref, cfg_value=2.0, inference_timesteps=10)
        sf.write("/tmp/c.wav", w, m.tts_model.sample_rate)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", "/tmp/c.wav", f"{S}/{cid}-clone{essai}.mp3"])
        print(cid, "clone", essai, f"{time.time() - t0:.0f} s", flush=True)
