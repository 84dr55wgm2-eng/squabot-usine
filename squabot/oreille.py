"""L'oreille du bot (11/12, créateur : « comprendre les sons directement, pas seulement leur transcription », « relier
les sons aux événements visuels »). Un petit modèle d'écoute libre (CED-tiny, Apache-2.0, 7 Mo, sur le processeur) note
chaque demi-seconde du clip sur 527 sortes de sons ; on n'en garde que les familles utiles au montage, horodatées sur la
même horloge que l'image : rire, cri, foule qui réagit, applaudissements, sifflet, choc, musique, parole."""
import json, subprocess, urllib.request
from pathlib import Path
import numpy as np

DEPOT = "https://huggingface.co/mispeech/ced-tiny/resolve/main/"
DOSSIER = Path.home() / ".cache" / "squabot-modeles" / "ced-tiny"
HZ = 16000
# famille → (mots cherchés dans le nom anglais de la classe AudioSet, seuil)
FAMILLES = {
    "rire": (("laugh", "giggle", "chuckle", "snicker"), 0.30),
    "cri": (("shout", "scream", "yell", "screech", "whoop", "bellow"), 0.30),
    "foule": (("cheering", "crowd", "booing", "chant", "hubbub"), 0.35),
    "applaudissements": (("applause", "clapping"), 0.30),
    "sifflet": (("whistle", "whistling"), 0.30),
    "choc": (("explosion", "bang", "slam", "smash", "crash", "gunshot", "thump", "burst", "boom", "breaking", "shatter"), 0.30),
    "surprise": (("gasp",), 0.25),
    "musique": (("music",), 0.50),
    "parole": (("speech", "conversation", "narration"), 0.50),
}
_ETAT = {}


def _modele():
    if "s" not in _ETAT:
        DOSSIER.mkdir(parents=True, exist_ok=True)
        for f in ("model.onnx", "config.json"):
            if not (DOSSIER / f).exists() or (DOSSIER / f).stat().st_size < 1000:
                urllib.request.urlretrieve(DEPOT + f, DOSSIER / f)
        import onnxruntime as ort
        o = ort.SessionOptions(); o.intra_op_num_threads = 2
        _ETAT["s"] = ort.InferenceSession(str(DOSSIER / "model.onnx"), o, providers=["CPUExecutionProvider"])
        noms = json.loads((DOSSIER / "config.json").read_text())["id2label"]
        noms = [noms[str(i)].lower() for i in range(len(noms))]
        _ETAT["familles"] = {f: [i for i, n in enumerate(noms) if any(m in n for m in mots)] for f, (mots, _) in FAMILLES.items()}
    return _ETAT["s"], _ETAT["familles"]


def onde(mp4, de=0.0, a=None):
    """Le son du clip en mono 16 kHz (tableau de nombres entre -1 et 1), ou un tableau vide s'il n'y a pas de son."""
    cmd = ["ffmpeg", "-v", "error", "-ss", str(de)] + (["-t", str(a - de)] if a else []) + ["-i", str(mp4), "-vn", "-ac", "1", "-ar", str(HZ), "-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=300)
    return np.frombuffer(r.stdout, dtype=np.float32)


def notes(x, fenetre=2.0, pas=0.5, juger=None):
    """Note de chaque famille de sons, tous les `pas` secondes → (instants, {famille: [notes entre 0 et 1]})."""
    n, p = int(fenetre * HZ), int(pas * HZ)
    if len(x) < HZ // 2: return [], {}
    if len(x) < n: x = np.pad(x, (0, n - len(x)))
    debuts = list(range(0, len(x) - n + 1, p))
    if juger is None:
        s, fam = _modele()
        def juger(lot): return s.run(None, {"waveform": lot})[0]      # déjà des notes entre 0 et 1 (vérifié : ne pas repasser de sigmoïde)
    else: fam = None
    sorties = []
    for i in range(0, len(debuts), 16):
        lot = np.stack([x[d:d + n] for d in debuts[i:i + 16]]).astype(np.float32)
        sorties.append(juger(lot))
    pr = np.concatenate(sorties)
    if fam is None: fam = _ETAT.get("familles") or {f: [k] for k, f in enumerate(FAMILLES)}
    return [round((d + n / 2) / HZ, 2) for d in debuts], {f: pr[:, idx].max(axis=1).tolist() if idx else [0.0] * len(pr) for f, idx in fam.items()}


def evenements(instants, par_famille, pas=0.5, trou=0.6):
    """Regroupe les notes au-dessus du seuil en événements {quoi, de, a, force}, triés dans le temps."""
    out = []
    for f, vals in par_famille.items():
        seuil, cours = FAMILLES[f][1], None
        for t, v in zip(instants, vals):
            if v >= seuil:
                if cours and t - cours["a"] <= trou + pas: cours["a"] = t; cours["force"] = max(cours["force"], v)
                else:
                    cours = {"quoi": f, "de": t, "a": t, "force": v}; out.append(cours)
    for e in out:
        e["de"], e["a"], e["force"] = round(max(0.0, e["de"] - pas / 2), 1), round(e["a"] + pas / 2, 1), round(float(e["force"]), 2)
    return sorted(out, key=lambda e: (e["de"], e["quoi"]))


def ecouter(mp4, de=0.0, a=None):
    """Les événements sonores d'un clip, horodatés sur l'horloge du clip. Garde le résultat à côté du clip."""
    garde = Path(str(mp4) + ".oreille.json")
    if de == 0.0 and a is None and garde.exists():
        try: return json.loads(garde.read_text())
        except Exception: pass
    try:
        inst, fam = notes(onde(mp4, de, a))
        ev = evenements(inst, fam)
        for e in ev: e["de"], e["a"] = round(e["de"] + de, 1), round(e["a"] + de, 1)
    except Exception as ex:
        print("  oreille :", type(ex).__name__, str(ex)[:80], flush=True); return []
    if de == 0.0 and a is None:
        try: garde.write_text(json.dumps(ev, ensure_ascii=False))
        except Exception: pass
    return ev


def phrase(ev, sans=("parole", "musique"), maxi=8):
    """Ce que l'oreille a entendu, en une ligne pour le rédacteur (les réactions, pas la parole ni la musique de fond)."""
    forts = [e for e in ev if e["quoi"] not in sans]
    forts = sorted(sorted(forts, key=lambda e: -e["force"])[:maxi], key=lambda e: e["de"])
    return " ; ".join(f"{e['quoi']} de {e['de']:.1f} à {e['a']:.1f} s" for e in forts)
