"""05/12 (Frigo ép. 3 écrit par Claude effacé de la bible par le pilote : `git pull --rebase -X theirs` garde une seule
version de data/series/*.json) : avant d'envoyer, on fusionne la bible distante dans la locale.
Épisodes : union par id (un « rejete » d'un côté l'emporte) ; persos : union ; arc : celui du dernier épisode écrit.
Usage, dans le dossier des données : python outils/fusion_bible.py  (après git fetch origin main)."""
import json, subprocess, sys
from pathlib import Path


def fusion(local, distant):
    eps = {e.get("id") or f"n{e.get('n')}-{e.get('titre')}": dict(e) for e in distant.get("episodes") or []}
    for e in local.get("episodes") or []:
        k = e.get("id") or f"n{e.get('n')}-{e.get('titre')}"
        if k in eps:
            rej = eps[k].get("rejete") or e.get("rejete")
            eps[k].update(e)
            if rej: eps[k]["rejete"] = rej
        else: eps[k] = dict(e)
    out = dict(distant); out.update(local)
    out["episodes"] = sorted(eps.values(), key=lambda e: (str(e.get("id") or ""), e.get("n", 0)))
    out["persos"] = {**(distant.get("persos") or {}), **(local.get("persos") or {})}
    # arc : celui du côté qui a écrit le dernier épisode non jeté (par id = date)
    def dernier(b): return max((str(e.get("id") or "") for e in b.get("episodes") or [] if not e.get("rejete")), default="")
    out["arc"] = (local if dernier(local) >= dernier(distant) else distant).get("arc")
    return out


def main(racine="."):
    for f in sorted(Path(racine, "data", "series").glob("*.json")):
        rel = f.relative_to(racine).as_posix()
        r = subprocess.run(["git", "-C", racine, "show", f"origin/main:{rel}"], capture_output=True, text=True)
        if r.returncode: continue
        local, distant = json.loads(f.read_text()), json.loads(r.stdout)
        if local == distant: continue
        f.write_text(json.dumps(fusion(local, distant), ensure_ascii=False, indent=1))
        print("bible fusionnée :", rel)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
