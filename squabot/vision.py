"""07/12 (créateur : « le bot ne sait pas ce qu'il voit » ; NickEh30 : la voix dit « par les toits », l'image montre un
fourgon) : le bot REGARDE chaque plan de la vidéo finie avec un modèle de vision local et gratuit (Qwen3-VL-2B, Apache 2.0,
sur processeur, ~25 s par image), qui DÉCRIT ce qu'il voit sans connaître la phrase. Un modèle de texte gratuit compare ensuite
la description à la phrase dite (essai du 07/12 : le petit modèle décrit bien mais juge mal quand on lui donne la phrase).
GTA est reconnu à part par CLIP (controle.gta_a_l_image)."""
import json, os, re, tempfile
from pathlib import Path

MODELE = os.environ.get("SQUABOT_VISION", "Qwen/Qwen3-VL-2B-Instruct")
_M = {}
QUESTION = ("Décris en une phrase ce qu'on voit sur cette image : qui, quelle action, quel lieu, quel objet. Précise si c'est "
            "une vraie vidéo filmée, un jeu vidéo (dis lequel si tu le reconnais) ou un dessin animé. Ignore les sous-titres.")


def _charger():
    if not _M:
        import torch
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
        torch.set_num_threads(os.cpu_count() or 4)
        _M["m"] = Qwen3VLForConditionalGeneration.from_pretrained(MODELE, dtype=torch.float32)
        _M["p"] = AutoProcessor.from_pretrained(MODELE)
    return _M["m"], _M["p"]


def decrire(image):
    m, p = _charger()
    msgs = [{"role": "user", "content": [{"type": "image", "image": str(image)}, {"type": "text", "text": QUESTION}]}]
    x = p.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt")
    o = m.generate(**x, max_new_tokens=70, do_sample=False)
    return p.batch_decode(o[:, x["input_ids"].shape[1]:], skip_special_tokens=True)[0].strip()


def phrases_des_plans(v, duree):
    """[(n, début, fin, phrase)] à partir du minutage (ancre du plan) et du script."""
    mt = v.get("minutage") or []
    phr = [x.strip() for x in re.split(r"(?<=[.!?…])\s+|\n+", v.get("script") or "") if x.strip()]
    out = []
    for i, x in enumerate(mt):
        t0, ancre = float(x[0]), str(x[2] or "")
        t1 = float(mt[i + 1][0]) if i + 1 < len(mt) else duree
        ph = next((p for p in phr if ancre and p.startswith(ancre[:25])), "")
        if ph and t1 - t0 >= 0.8: out.append((i + 1, t0, t1, ph))
    return out


def regarder(v, mp4, juger=None, decrire_f=None):
    """→ liste de défauts (format du contrôle). Rien si le modèle ou le juge manquent (le contrôle continue sans)."""
    import cv2
    cap = cv2.VideoCapture(str(mp4)); fps = cap.get(5) or 30; duree = (cap.get(7) or 0) / fps
    plans = phrases_des_plans(v, duree)
    if not plans: return []
    decrire_f = decrire_f or decrire
    vus = []
    with tempfile.TemporaryDirectory() as d:
        for n, t0, t1, ph in plans:
            cap.set(1, int((t0 + 0.45 * (t1 - t0)) * fps)); ok, im = cap.read()
            if not ok: continue
            h, w = im.shape[:2]; s = 448 / max(h, w)
            f = Path(d) / f"{n}.jpg"; cv2.imwrite(str(f), cv2.resize(im, (int(w * s), int(h * s))))
            vus.append({"n": n, "de": round(t0, 1), "a": round(t1, 1), "phrase": ph, "image": decrire_f(f)})
    if not vus: return []
    v["vision"] = vus                                        # gardé dans le contrôle : ce que le bot a VU, plan par plan
    from . import recette
    texte = recette.texte("vision.JUGE").format(titre=v.get("titre", ""), plans="\n".join(
        f"{x['n']}. Voix : « {x['phrase']} » — Image : {x['image']}" for x in vus))
    if juger is None:
        from .llm import demander, extraire_json
        juger = lambda t: extraire_json(demander([{"role": "user", "content": t}], json_attendu=True, temperature=0.1, leger=True)[0])
    try: rep = juger(texte) or {}
    except Exception as e:
        print("  vision : juge indisponible", str(e)[:100], flush=True); return []
    par = {x["n"]: x for x in vus}
    non = [(par[r["n"]], r) for r in rep.get("plans") or [] if r.get("montre") == "non" and r.get("n") in par]
    pb = []
    for x, r in non:
        pb.append({"gravite": "grave" if len(non) >= 2 else "moyen",
                   "quoi": f"(vision) la voix dit « {x['phrase'][:90]} » mais l'image montre : {x['image'][:140]} ({r.get('pourquoi', '')[:60]})",
                   "ou": f"{x['de']}→{x['a']} s"})
    return pb


def localiser(image, cible):
    """07/12 (créateur, Højbjerg : « une flèche sur le joueur, la vidéo en pause un instant, pour ceux qui ne le connaissent
    pas ») : où est `cible` (« le joueur en blanc qui frappe ») sur l'image ? → (x, y, l, h) en fractions (centre et taille),
    ou None. Qwen3-VL sait désigner un objet (cadre en millièmes de l'image)."""
    m, p = _charger()
    q = (f"Locate {cible} in this image. Answer only JSON: "
         '[{"bbox_2d": [x1, y1, x2, y2], "label": "..."}]')
    msgs = [{"role": "user", "content": [{"type": "image", "image": str(image)}, {"type": "text", "text": q}]}]
    x = p.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt")
    o = m.generate(**x, max_new_tokens=60, do_sample=False)
    rep = p.batch_decode(o[:, x["input_ids"].shape[1]:], skip_special_tokens=True)[0]
    return lire_cadre(rep)


def lire_cadre(rep):
    n = re.search(r"\[\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\]", rep or "")
    if not n: return None
    x1, y1, x2, y2 = (float(v) / 1000 for v in n.groups())
    if not (0 <= x1 < x2 <= 1.001 and 0 <= y1 < y2 <= 1.001) or (x2 - x1) * (y2 - y1) > 0.6: return None
    return round((x1 + x2) / 2, 3), round((y1 + y2) / 2, 3), round(x2 - x1, 3), round(y2 - y1, 3)
