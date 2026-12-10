# Gros œil sur carte graphique (10/12, créateur : « maintenant que Modal fonctionne, qu'est-ce que ça change ? ») :
# Qwen3-VL (Apache 2.0) regarde les IMAGES du clip, pas une planche de vignettes, sans quota ni clé.
# Entrées : clip.mp4 + demande.json {"modele", "consigne", "questions": [{"id", "de", "a", "texte"}]}
# Sortie  : /kaggle/working/oeil.json {"modele", "carte", "secondes", "decoupage", "reponses": [{"id", "texte"}]}
import json, os, subprocess, sys, time
t0 = time.time()
import cv2, torch
from PIL import Image
E, S = "/kaggle/input/entrees", "/kaggle/working"
d = json.load(open(f"{E}/demande.json"))
MODELE = d.get("modele") or "Qwen/Qwen3-VL-8B-Instruct"
try:
    from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
except Exception as e:                      # image sans les bonnes bibliothèques : on installe un ensemble accordé, une fois
    print("installation :", str(e)[:120], flush=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "torch", "torchvision", "transformers", "accelerate"], check=False)
    from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
m = Qwen3VLForConditionalGeneration.from_pretrained(MODELE, dtype=torch.float16, device_map="cuda")
p = AutoProcessor.from_pretrained(MODELE)
charge = round(time.time() - t0, 1); print("modèle chargé en", charge, "s", flush=True)
cap = cv2.VideoCapture(f"{E}/clip.mp4")
duree = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / (cap.get(cv2.CAP_PROP_FPS) or 30); cap.release()
os.makedirs("/tmp/im", exist_ok=True)


def images(de, a, n, cote, zone=None, nom="[{t} s]"):
    """n images du passage. zone = [x0, y0, x1, y1] en fractions : l'image est recadrée sur l'action puis agrandie, pour que
    des joueurs de 20 pixels deviennent lisibles (10/12 : en vue entière, le modèle inventait numéros et porteur du ballon)."""
    cap = cv2.VideoCapture(f"{E}/clip.mp4"); out = []
    for k in range(n):
        t = de + (a - de) * (k + 0.5) / n
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
        if not ok: continue
        if zone:
            H, L = fr.shape[:2]; x0, y0, x1, y1 = zone
            fr = fr[max(0, int(y0 * H)):max(int(y0 * H) + 8, int(y1 * H)), max(0, int(x0 * L)):max(int(x0 * L) + 8, int(x1 * L))]
        im = Image.fromarray(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)); k_ = cote / max(im.size)
        im = im.resize((max(8, round(im.width * k_)), max(8, round(im.height * k_))), Image.LANCZOS)
        f = f"/tmp/im/{de:.2f}_{k}_{cote}_{int(bool(zone))}.jpg"; im.save(f, quality=90); out.append((nom.format(t=round(t, 1)), f))
    cap.release(); return out


def demander(ims, texte, jetons):
    contenu = []
    for etiq, f in ims: contenu += [{"type": "text", "text": etiq}, {"type": "image", "image": f}]
    contenu.append({"type": "text", "text": texte})
    x = p.apply_chat_template([{"role": "user", "content": contenu}], tokenize=True, add_generation_prompt=True,
                              return_dict=True, return_tensors="pt").to("cuda")
    with torch.inference_mode(): o = m.generate(**x, max_new_tokens=jetons, do_sample=False, repetition_penalty=1.15)
    return p.batch_decode(o[:, x["input_ids"].shape[1]:], skip_special_tokens=True)[0].strip()


r = {"modele": MODELE, "carte": torch.cuda.get_device_name(0), "duree": round(duree, 1), "chargement_s": charge, "decoupage": "", "reponses": []}
try:
    if d.get("consigne") and duree > 0:
        n = int(min(64, max(12, duree * 4)))                    # 4 images par seconde, 64 au plus
        r["decoupage"] = demander(images(0, duree, n, 448), d["consigne"] + f"\n\nTu vois {n} images du clip dans l'ordre, "
                                  "chacune précédée de son minutage entre crochets. Réponds par le JSON demandé, rien d'autre.", 6000)
        print("découpage :", len(r["decoupage"]), "caractères", flush=True)
    for q in d.get("questions") or []:
        de, a = float(q["de"]), float(q["a"]); z = q.get("zone")
        if z:                                                    # 2 vues entières pour le contexte, puis 8 images zoomées sur l'action
            ims = images(de, a, 2, 384, nom="[vue entière, {t} s]") + images(de, a, 8, 672, zone=z, nom="[zoom sur l'action, {t} s]")
        else: ims = images(de, a, 8, 672)                         # 8 images du passage, plus grandes
        r["reponses"].append({"id": q.get("id"), "texte": demander(ims, q["texte"], 220)})
        print("passage", q.get("id"), round(time.time() - t0), "s", flush=True)
except Exception as e:
    r["erreur"] = str(e)[:300]; print("erreur :", r["erreur"], flush=True)
r["secondes"] = round(time.time() - t0, 1)
json.dump(r, open(f"{S}/oeil.json", "w"), ensure_ascii=False); print({k: v for k, v in r.items() if k not in ("decoupage", "reponses")})
