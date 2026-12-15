"""Qwen VoiceDesign offline only. No speaker reference, account or network."""
import argparse
import json
import os
import re
import time
from pathlib import Path

REVISION = "5ecdb67327fd37bb2e042aab12ff7391903235d3"
ID = re.compile(r"[A-Za-z0-9_-]{1,40}")


def valider(d):
    if set(d) != {"jobs"} or not 1 <= len(d["jobs"]) <= 24:
        raise ValueError("1 à 24 synthèses maximum")
    ids = set()
    for j in d["jobs"]:
        if set(j) != {"id", "dit", "description", "seed"}:
            raise ValueError("schéma strict : aucune référence sonore ou identité")
        if not ID.fullmatch(j["id"]) or j["id"] in ids:
            raise ValueError("identifiant invalide ou réutilisé")
        ids.add(j["id"])
        if not 10 <= len(j["dit"]) <= 850 or not 20 <= len(j["description"]) <= 650:
            raise ValueError("longueur non conforme")
        if type(j["seed"]) is not int or not 0 <= j["seed"] < 2**32:
            raise ValueError("seed invalide")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("jobs", type=Path)
    p.add_argument("snapshot", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--cpu", action="store_true")
    a = p.parse_args()
    data = json.loads(a.jobs.read_text())
    valider(data)
    if a.snapshot.name != REVISION or not (a.snapshot / "model.safetensors").is_file():
        raise SystemExit("monter le snapshot Qwen officiel épinglé, aucun téléchargement automatique")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel
    from transformers import set_seed
    if not a.cpu and not torch.cuda.is_available():
        raise SystemExit("pas de GPU local ; --cpu est un choix explicite")
    device = "cpu" if a.cpu else "cuda:0"
    dtype = torch.float32 if a.cpu else torch.bfloat16
    if not a.cpu and not torch.cuda.is_bf16_supported():
        raise SystemExit("ce pilote demande un GPU BF16")
    a.sortie.mkdir(mode=0o700)
    debut = time.monotonic()
    model = Qwen3TTSModel.from_pretrained(str(a.snapshot.resolve()), device_map=device,
                                         dtype=dtype, local_files_only=True,
                                         attn_implementation="sdpa")
    chargement = time.monotonic() - debut
    with (a.sortie / "mesures.jsonl").open("x") as log:
        for j in data["jobs"]:
            if not a.cpu:
                torch.cuda.reset_peak_memory_stats()
            set_seed(j["seed"])
            t = time.monotonic()
            wav, sr = model.generate_voice_design(text=j["dit"], language="French",
                                                   instruct=j["description"], max_new_tokens=840)
            if len(wav) != 1 or not sr or not 0 < len(wav[0]) / sr <= 75:
                raise ValueError("durée candidate invalide")
            sf.write(a.sortie / (j["id"] + ".wav"), wav[0], sr)
            dt = time.monotonic() - t
            log.write(json.dumps(dict(id=j["id"], revision=REVISION,
                                      secondes=dt, audio_s=len(wav[0])/sr,
                                      chargement_s=chargement,
                                      vram_bytes=None if a.cpu else
                                      torch.cuda.max_memory_reserved())) + "\n")
            log.flush()


if __name__ == "__main__":
    main()
