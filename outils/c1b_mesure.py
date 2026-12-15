"""Bilan du banc C1b en conteneur (atelier c1b-container-bench.yml, synthétique, rien de privé) : file d'attente,
démarrage du conteneur (étape GitHub « Initialize containers » = pull + extraction + lancement), rendu, total
jusqu'au MP4 assemblé, et temps Cycles par plan pour la charge lourde.

Usage dans le dernier travail de l'atelier : python3 outils/c1b_mesure.py <dossier de l'artefact c1b-master>"""
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from c1_mesure import _d, _duree_etape, _etape, _gh, _stats  # noqa: E402

CONTENEUR = "Initialize containers"
RENDRE = "Rendre les plans de cette voie"
ENVOYER = "Envoyer les plans"
RECEVOIR = "Recevoir les plans"
ASSEMBLER = "Assembler et vérifier"


def bilan(run, jobs, plans, assemblage):
    scenes = [j for j in jobs if j["name"].startswith("scene")]
    join = next((j for j in jobs if j["name"].startswith("join")), None)
    if not scenes or join is None or len(plans) != len(scenes):
        raise ValueError(f"relevé incomplet : {len(scenes)} travaux de plans, {len(plans)} reçus, assemblage {bool(join)}")
    att_max, att_med = _stats(_d(j["created_at"], j["started_at"]) for j in scenes)
    cont_max, cont_med = _stats(_duree_etape(j, CONTENEUR) for j in scenes)
    rendus = [p["seconds"] for p in plans]
    cycles = sorted(r["cycles_s"] for p in plans for r in p.get("rows", []) if "cycles_s" in r)
    total = _d(run["created_at"], (_etape(join, ASSEMBLER) or {}).get("completed_at"))
    b = {
        "voies": len(scenes),
        "file_attente_s": {"plans_max": att_max, "plans_mediane": att_med,
                           "assemblage": _d(join["created_at"], join["started_at"])},
        "demarrage_conteneur_s": {"plans_max": cont_max, "plans_mediane": cont_med,
                                  "assemblage": _duree_etape(join, CONTENEUR)},
        "rendu_s": {"plus_longue_voie": max(rendus), "somme_des_voies": round(sum(rendus), 3),
                    "etape_max": _stats(_duree_etape(j, RENDRE) for j in scenes)[0]},
        "transferts_s": {"envoi_max": _stats(_duree_etape(j, ENVOYER) for j in scenes)[0],
                         "telechargement": _duree_etape(join, RECEVOIR)},
        "assemblage_s": assemblage["seconds"],
        "total_s": total,
        "hors_rendu_s": round(total - max(rendus)) if total is not None else None,
    }
    if cycles:
        n = len(cycles)
        med = cycles[n // 2] if n % 2 else (cycles[n // 2 - 1] + cycles[n // 2]) / 2
        b["cycles_par_plan_s"] = {"mediane": round(med, 3), "max": cycles[-1], "plans": n}
    return b


def main():
    dossier = Path(sys.argv[1])
    depot, run_id = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"]
    run = _gh(f"repos/{depot}/actions/runs/{run_id}")
    jobs = _gh(f"repos/{depot}/actions/runs/{run_id}/jobs?per_page=100")["jobs"]
    plans = [json.loads(p.read_text()) for p in sorted(dossier.glob("shards/c1b-scene-*/metrics.json"))]
    assemblage = json.loads((dossier / "assemblage.json").read_text())
    b = bilan(run, jobs, plans, assemblage)
    b["charge"], b["image"] = os.environ.get("CHARGE", ""), os.environ.get("IMAGE", "")
    b["image_decodee_sha256"] = assemblage.get("decoded_video")
    print("C1B-BILAN " + json.dumps(b, ensure_ascii=False))
    resume = os.environ.get("GITHUB_STEP_SUMMARY")
    if resume:
        with open(resume, "a") as f:
            f.write(f"## Banc C1b ({b['charge']}) sur {b['voies']} machine(s)\n\n```json\n"
                    f"{json.dumps(b, ensure_ascii=False, indent=1)}\n```\n")
    Path("bilan.json").write_text(json.dumps(b, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
