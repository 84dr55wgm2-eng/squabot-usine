"""Bilan du banc C1 sur GitHub (synthétique, rien de privé) : file d'attente, installation, rendu, transferts,
assemblage, total, reprise d'une scène et sortie identique ou non à un rendu sur une seule machine.

Les durées viennent des horodatages des travaux du lancement (API GitHub, en lecture seule) et des reçus du banc
`c1_farm.py`. Usage dans le travail final de l'atelier c1-scene-farm.yml :

    python3 outils/c1_mesure.py --plans shards --assemblage assemblage.json --reprise reprise.json \
        --reference reference.json --master output/master.mp4 --master-reference reference/master/master.mp4
"""
import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess

# noms des étapes de l'atelier (le bilan les retrouve par leur nom)
INSTALLER = "Installer FFmpeg"
RENDRE = "Rendre les plans de cette voie"
ENVOYER = "Envoyer les plans"
RECEVOIR = "Recevoir les plans"
ASSEMBLER = "Assembler et vérifier"
REPRENDRE = "Reprise d'une seule scène"


def _t(x):
    return datetime.fromisoformat(x.replace("Z", "+00:00")) if x else None


def _d(a, b):
    a, b = _t(a), _t(b)
    return round((b - a).total_seconds()) if a and b else None


def _etape(job, nom):
    return next((s for s in job.get("steps") or [] if s.get("name") == nom), None)


def _duree_etape(job, nom):
    s = _etape(job, nom)
    return _d(s.get("started_at"), s.get("completed_at")) if s else None


def _stats(v):
    v = [x for x in v if x is not None]
    return (max(v), round(median(v), 1)) if v else (None, None)


def bilan(run, jobs, plans, assemblage, fin):
    """run/jobs : réponses de l'API GitHub ; plans : reçus `shard` de chaque voie ; assemblage : reçu `assemble` ;
    fin : horodatage de la fin de l'assemblage (la vidéo est prête)."""
    scenes = [j for j in jobs if j["name"].startswith("scene")]
    join = next((j for j in jobs if j["name"].startswith("join")), None)
    if not scenes or join is None or len(plans) != len(scenes):
        raise ValueError(f"relevé incomplet : {len(scenes)} travaux de plans, {len(plans)} reçus, assemblage {bool(join)}")
    attente_max, attente_med = _stats(_d(j["created_at"], j["started_at"]) for j in scenes)
    inst_max, inst_med = _stats(_duree_etape(j, INSTALLER) for j in scenes)
    envoi_max, envoi_med = _stats(_duree_etape(j, ENVOYER) for j in scenes)
    rendus = [p["seconds"] for p in plans]
    return {
        "voies": len(scenes),
        "file_attente_s": {"plans_max": attente_max, "plans_mediane": attente_med,
                           "assemblage": _d(join["created_at"], join["started_at"])},
        "installation_ffmpeg_s": {"plans_max": inst_max, "plans_mediane": inst_med,
                                  "assemblage": _duree_etape(join, INSTALLER)},
        "rendu_s": {"plus_longue_voie": max(rendus), "somme_des_voies": round(sum(rendus), 3),
                    "etape_max": _stats(_duree_etape(j, RENDRE) for j in scenes)[0]},
        "transferts_s": {"envoi_max": envoi_max, "envoi_mediane": envoi_med,
                         "telechargement": _duree_etape(join, RECEVOIR)},
        "phase_plans_s": _d(min(j["created_at"] for j in scenes), max(j["completed_at"] for j in scenes)),
        "assemblage_s": assemblage["seconds"],
        "total_s": _d(run["created_at"], fin),
    }


def _fichier(p):
    return sha256(Path(p).read_bytes()).hexdigest()


def _gh(chemin):
    return json.loads(subprocess.check_output(["gh", "api", chemin], text=True))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for o in ("--plans", "--assemblage", "--reprise", "--reference", "--master", "--master-reference"):
        ap.add_argument(o, type=Path, required=True)
    a = ap.parse_args()
    depot, run_id = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"]
    run = _gh(f"repos/{depot}/actions/runs/{run_id}")
    jobs = _gh(f"repos/{depot}/actions/runs/{run_id}/jobs?per_page=100")["jobs"]
    plans = [json.loads(p.read_text()) for p in sorted(a.plans.glob("c1-scene-*/job-stats.json"))]
    assemblage, reprise, reference = (json.loads(p.read_text()) for p in (a.assemblage, a.reprise, a.reference))
    join = next(j for j in jobs if j["name"].startswith("join"))
    fin = (_etape(join, ASSEMBLER) or {}).get("completed_at")
    b = bilan(run, jobs, plans, assemblage, fin)
    b["reprise_une_scene"] = {"plans_refaits": reprise["rendered"], "plans_repris": reprise["hits"],
                              "rendu_s": reprise["seconds"], "assemblage_s": reprise["master"]["seconds"],
                              "etape_s": _duree_etape(join, REPRENDRE)}
    b["identique"] = {
        "fichier_bit_a_bit": _fichier(a.master) == _fichier(a.master_reference),
        "image_decodee": assemblage["decoded_video"] == reference["decoded_video"],
        "son_decode": assemblage["decoded_audio"] == reference["decoded_audio"],
        "sha256_master": _fichier(a.master),
        "image_decodee_sha256": assemblage["decoded_video"],
    }
    b["machine"] = {"os": os.environ.get("ImageOS", ""), "version_image": os.environ.get("ImageVersion", ""),
                    "ffmpeg": subprocess.check_output(["ffmpeg", "-version"], text=True).splitlines()[0]}
    print("C1-BILAN " + json.dumps(b, ensure_ascii=False))
    resume = os.environ.get("GITHUB_STEP_SUMMARY")
    if resume:
        with open(resume, "a") as f:
            f.write(f"## Banc C1 sur {b['voies']} machine(s)\n\n```json\n{json.dumps(b, ensure_ascii=False, indent=1)}\n```\n")
    Path("bilan.json").write_text(json.dumps(b, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
