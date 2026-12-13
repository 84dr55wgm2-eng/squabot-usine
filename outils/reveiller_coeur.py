"""Demande un réveil de secours uniquement quand la file est disponible."""

import argparse
import json
import os
import subprocess
from datetime import datetime, timezone

ACTIFS = ("queued", "in_progress", "waiting", "requested", "pending")


def demander(repo, workflow, ref, delai, ignorer=None, *, gh=None, maintenant=None):
    """Les erreurs de lecture arrêtent le réveil et un POST incertain n'est pas répété."""
    if gh is None:
        def gh(*args):
            return subprocess.run(
                ["gh", *args], check=True, capture_output=True, text=True, timeout=20,
            ).stdout
    endpoint = f"repos/{repo}/actions/workflows/{workflow}/runs"

    def lire(**params):
        champs = [arg for param, valeur in params.items() for arg in ("-f", f"{param}={valeur}")]
        return json.loads(gh("api", "-X", "GET", endpoint, "-f", f"branch={ref}", *champs))["workflow_runs"]

    try:
        for statut in ACTIFS:
            # Le seul ID ignoré est le Cœur qui programme sa propre relève.
            if any(str(run["id"]) != ignorer for run in lire(status=statut, per_page=2)):
                return "atelier actif ou en file"
        if delai:
            recents = lire(per_page=1)
            if recents:
                dernier = datetime.fromisoformat(recents[0]["created_at"].replace("Z", "+00:00"))
                heure = maintenant or datetime.now(timezone.utc)
                if (heure - dernier).total_seconds() < delai:
                    return "réveil récent"
    except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError):
        return "lecture indisponible, réveil reporté"

    try:
        gh("workflow", "run", workflow, "--repo", repo, "--ref", ref)
    except (subprocess.SubprocessError, OSError):
        return "dispatch incertain, aucun nouvel envoi dans ce passage"
    return "lancement demandé"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("workflow")
    cli.add_argument("--repo", default=os.getenv("GITHUB_REPOSITORY"), required=not os.getenv("GITHUB_REPOSITORY"))
    cli.add_argument("--ref", default="main")
    cli.add_argument("--delai", type=int, default=120)
    cli.add_argument("--ignorer", choices=["courant"])
    args = cli.parse_args()
    if args.delai < 0:
        cli.error("--delai doit être positif ou nul")
    if args.ignorer and args.workflow != "coeur.yml":
        cli.error("--ignorer est réservé à la relève du Cœur")
    ignorer = os.getenv("GITHUB_RUN_ID") if args.ignorer else None
    etat = demander(args.repo, args.workflow, args.ref, args.delai, ignorer)
    print(f"{args.workflow} : {etat}", flush=True)
    return int(etat.startswith(("lecture indisponible", "dispatch incertain")))


if __name__ == "__main__":
    raise SystemExit(main())
