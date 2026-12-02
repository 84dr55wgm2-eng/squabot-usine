# Essai image → vidéo gratuit (Kaggle) : Wan 2.2 TI2V-5B (normal) et FastWan 2.2 (distillé, 3-4 étapes) sur 3 images.
import os, subprocess, sys, time, json, gc
subprocess.run("nvidia-smi --query-gpu=name,memory.total --format=csv", shell=True)
subprocess.run("pip install -q -U 'diffusers==0.43.0' transformers accelerate ftfy imageio imageio-ffmpeg sentencepiece", shell=True, check=True)
import torch, numpy as np
from PIL import Image
from diffusers import WanImageToVideoPipeline, AutoencoderKLWan
from diffusers.utils import export_to_video, load_image
from transformers import UMT5EncoderModel, AutoTokenizer
print("torch", torch.__version__, "cuda", torch.cuda.is_available(), torch.cuda.get_device_name(0), flush=True)
BASE = "https://raw.githubusercontent.com/84dr55wgm2-eng/squabot-usine/main/kaggle/clips-test/"
NEG = ("static, still image, frozen, blurry, low quality, worst quality, jpeg artifacts, deformed, distorted face, "
       "extra limbs, extra fingers, text, subtitles, watermark, flicker, morphing")
CLIPS = {
 "p01": "The elderly potato man stands in heavy rain on old stone steps at night, his shoulders shake as he cries, raindrops "
        "splash on his cardigan, he slowly lifts his head and looks up with sad watery eyes, the camera slowly pushes in. "
        "3D Pixar animation, cinematic lighting.",
 "p02": "The pineapple man in a shiny gold suit stands in a warm lit doorway with arms crossed, he smirks arrogantly, "
        "tilts his head and laughs, rain falls outside behind him. 3D Pixar animation, cinematic lighting.",
 "p10": "The avocado woman holds a red umbrella over the old potato man sitting on a bench in the rain, she leans toward "
        "him and smiles kindly, he looks up at her surprised and grateful, rain falls, the streetlight glows. "
        "3D Pixar animation, cinematic lighting.",
}
H, W, F = 832, 480, 81
os.makedirs("/kaggle/working/sortie", exist_ok=True)
rapport = {}

# 1) Textes encodés une fois, sur le processeur (bf16) : évite les débordements du fp16 du T5 et libère la carte
tok = AutoTokenizer.from_pretrained("Wan-AI/Wan2.2-TI2V-5B-Diffusers", subfolder="tokenizer")
te = UMT5EncoderModel.from_pretrained("Wan-AI/Wan2.2-TI2V-5B-Diffusers", subfolder="text_encoder", torch_dtype=torch.bfloat16)
def enc(t):
    x = tok([t], padding="max_length", max_length=512, truncation=True, add_special_tokens=True, return_attention_mask=True, return_tensors="pt")
    with torch.no_grad():
        e = te(x.input_ids, x.attention_mask).last_hidden_state
    n = int(x.attention_mask.sum()); e[:, n:] = 0
    return e.to(torch.float16)
t0 = time.time()
EMB = {k: enc(p) for k, p in CLIPS.items()}; EMB_NEG = enc(NEG)
print("textes encodés", round(time.time() - t0), "s", flush=True)
del te; gc.collect()

def essai(nom, repo, etapes, guidance):
    t0 = time.time()
    vae = AutoencoderKLWan.from_pretrained(repo, subfolder="vae", torch_dtype=torch.float32)
    pipe = WanImageToVideoPipeline.from_pretrained(repo, vae=vae, text_encoder=None, tokenizer=None, torch_dtype=torch.float16)
    pipe.enable_model_cpu_offload()
    try: pipe.vae.enable_tiling()
    except Exception as e: print("tiling", e)
    print(nom, "chargé", round(time.time() - t0), "s", flush=True)
    for k in CLIPS:
        t1 = time.time()
        try:
            img = load_image(BASE + k + ".jpg").resize((W, H))
            out = pipe(image=img, prompt_embeds=EMB[k].to("cuda"), negative_prompt_embeds=EMB_NEG.to("cuda") if guidance > 1 else None,
                       height=H, width=W, num_frames=F, num_inference_steps=etapes, guidance_scale=guidance,
                       generator=torch.Generator("cpu").manual_seed(7)).frames[0]
            f = f"/kaggle/working/sortie/{nom}_{k}.mp4"
            export_to_video(out, f, fps=24)
            d = round(time.time() - t1); rapport[f"{nom}_{k}"] = d
            print("FAIT", nom, k, d, "s", flush=True)
        except Exception as e:
            import traceback; traceback.print_exc(); print("RATE", nom, k, e, flush=True)
        torch.cuda.empty_cache()
    del pipe, vae; gc.collect(); torch.cuda.empty_cache()

essai("fastwan", "FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers", 4, 1.0)
essai("wan22", "Wan-AI/Wan2.2-TI2V-5B-Diffusers", 20, 5.0)
json.dump(rapport, open("/kaggle/working/sortie/rapport.json", "w"))
print("RAPPORT", rapport, flush=True)
