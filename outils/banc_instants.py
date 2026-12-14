"""Lit une annotation privée figée; ne prédit ni la classe ni la vérité de l'action."""
import argparse
import hashlib
import json
from pathlib import Path
import time
import cv2

from squabot.regard import instants_candidats


def scorer(instants, events):
    return [any(e["debut"] <= t <= e["fin"] for t in instants) for e in events]


def mesurer(manifeste, racine):
    rel = []
    for ligne in manifeste["clips"]:
        f = (racine / ligne["fichier"]).resolve()
        if not f.is_relative_to(racine) or not f.is_file():
            raise ValueError("Média hors corpus")
        if "sha256" in ligne:
            with f.open("rb") as fd:
                if hashlib.file_digest(fd, "sha256").hexdigest() != ligne["sha256"]:
                    raise ValueError("Empreinte du fichier différente")
        ev = ligne["evenements"]
        if any(not 0 <= e["debut"] <= e["fin"] < 60 for e in ev):
            raise ValueError("L'intervalle de référence sort des 60 premières secondes")
        debut = time.perf_counter()
        obj = instants_candidats(f, suivi=ligne.get("suivi"))
        mur = time.perf_counter() - debut
        budgets = {k: len(v) for k, v in obj["instants"].items()}
        if len(set(budgets.values())) != 1:
            raise ValueError("Budget inégal")
        rel.append({"id": ligne["id"], "mesures": obj, "secondes_mur": round(mur,3), "budget": budgets,
                    "couverture": {k: scorer(v, ev) for k,v in obj["instants"].items()},
                    "evenements": ev})
    return rel


if __name__ == "__main__":
    cv2.setNumThreads(1)
    p = argparse.ArgumentParser()
    p.add_argument("manifeste",type=Path)
    p.add_argument("medias",type=Path)
    p.add_argument("sortie",type=Path)
    a=p.parse_args()
    a.sortie.write_text(json.dumps(mesurer(json.loads(a.manifeste.read_text()),a.medias.resolve()),indent=2))
