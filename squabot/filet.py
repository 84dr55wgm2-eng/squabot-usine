"""Filet horaire des journaux publics (créateur, 15/12).

Relit les journaux des ateliers terminés depuis 2 h. Si un élément privé en cours (voir masque.py) y apparaît en
clair, le journal de ce lancement est effacé. N'affiche que des nombres, jamais ce qui a été trouvé.
"""
import datetime as dt, io, json, os, urllib.request, zipfile
from . import masque

API = "https://api.github.com/repos/"


def fuites(texte, elements):
    """Nombre d'éléments privés présents en clair dans un texte."""
    return sum(1 for e in elements if e in texte)


def _appel(url, jeton, methode="GET"):
    r = urllib.request.Request(url, method=methode)
    r.add_unredirected_header("Authorization", f"Bearer {jeton}")  # jamais envoyé au stockage après redirection
    r.add_header("Accept", "application/vnd.github+json")
    with urllib.request.urlopen(r, timeout=60) as rep:
        return rep.read()


def ronde(depot, jeton, racine, heures=2, appel=_appel):
    elements = masque.elements(racine)
    depuis = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=heures)).strftime("%Y-%m-%dT%H:%M:%SZ")
    bilan = {"lances": 0, "lus": 0, "fuites": 0, "effaces": 0, "erreurs": 0}
    for page in range(1, 11):
        d = json.loads(appel(f"{API}{depot}/actions/runs?status=completed&per_page=100&page={page}&created=>={depuis}", jeton))
        runs = d.get("workflow_runs", [])
        for run in runs:
            bilan["lances"] += 1
            if run.get("name", "").startswith("Filet"):
                continue
            try:
                z = zipfile.ZipFile(io.BytesIO(appel(f"{API}{depot}/actions/runs/{run['id']}/logs", jeton)))
                texte = "\n".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist())
                bilan["lus"] += 1
            except Exception:
                bilan["erreurs"] += 1; continue
            n = fuites(texte, elements)
            if n:
                bilan["fuites"] += n
                try:
                    appel(f"{API}{depot}/actions/runs/{run['id']}/logs", jeton, "DELETE"); bilan["effaces"] += 1
                except Exception:
                    bilan["erreurs"] += 1
        if len(runs) < 100:
            break
    return bilan


if __name__ == "__main__":
    from . import config
    b = ronde(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"], config.RACINE)
    print(json.dumps(b))
    f = config.RACINE / "data" / "analyse" / "filet.json"
    if f.parent.exists():
        hist = json.loads(f.read_text()) if f.exists() else []
        hist = (hist + [{"le": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), **b}])[-200:]
        f.write_text(json.dumps(hist, ensure_ascii=False, indent=0))
