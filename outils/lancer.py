"""Lanceur vérifié des ateliers GitHub (05/12, créateur : « tes lancements qui échouent à chaque fois, apprends de tes
erreurs »). Claude ne lance PLUS jamais un atelier avec `gh api .../dispatches` à la main : toujours

    python outils/lancer.py <atelier.yml> [cle=valeur ...] [--sans-attendre] [--forcer]

Avant de lancer, il refuse ce qui a déjà fait échouer des lancements :
  - atelier absent de l'usine (04/12 : l'ancien « Fabriquer » du dépôt de données, moteur périmé) ;
  - entrée inconnue ou entrée obligatoire manquante (04/12 : « Unexpected inputs provided: seul ») ;
  - secret utilisé par l'atelier mais absent du dépôt (04/12 : Modal) ;
  - code ou données non poussés (l'atelier tournerait sur l'ancienne version) ;
  - tests des leçons qui cassent (04/12 : YAML invalide poussé deux fois).
Ensuite il suit le lancement et, en cas d'échec, affiche la cause et l'écrit dans data/analyse/lancements.jsonl."""
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

USINE = Path(__file__).resolve().parent.parent
DONNEES = Path(os.environ.get("SQUABOT_DONNEES", USINE.parent / "squabot"))
DEPOT = "84dr55wgm2-eng/squabot-usine"


def _yaml(f):
    import yaml
    return yaml.safe_load(Path(f).read_text()) or {}


def medias_tiers_exposes(w):
    """16/12 (sécurité) : noms des archives NON chiffrées publiées par un atelier qui collecte ou reprend des rushs de comptes tiers.
    L'usine est publique : ses archives sont téléchargeables par tout compte GitHub. Chiffré = un seul fichier .bin (comme boucle.yml)."""
    etapes = [e for j in (w.get("jobs") or {}).values() for e in (j.get("steps") or [])]
    tiers = any(re.search(r"pilote_medias\.py|triche_pilote\.py", str(e.get("run") or "")) or
                ("download-artifact" in str(e.get("uses") or "") and (e.get("with") or {}).get("name") == "pilote-medias") for e in etapes)
    if not tiers: return []
    return [str((e.get("with") or {}).get("name")) for e in etapes if "upload-artifact" in str(e.get("uses") or "")
            and not str((e.get("with") or {}).get("path") or "").strip().endswith(".bin")]


def verifier(atelier, entrees=None, racine=USINE):
    """Contrôles sans réseau. Renvoie la liste des problèmes (vide = on peut lancer)."""
    entrees = entrees or {}
    f = Path(racine) / ".github" / "workflows" / atelier
    if not f.exists():
        dispo = sorted(p.name for p in f.parent.glob("*.yml"))
        return [f"atelier « {atelier} » absent de l'usine (le dépôt de données n'a aucun atelier à lancer). "
                f"Ateliers : {', '.join(dispo)}"]
    w = _yaml(f)
    declencheurs = w.get("on", w.get(True)) or {}
    if isinstance(declencheurs, (str, list)):
        declencheurs = {k: None for k in ([declencheurs] if isinstance(declencheurs, str) else declencheurs)}
    if "workflow_dispatch" not in declencheurs:
        return [f"« {atelier} » ne se lance pas à la main (pas de workflow_dispatch)"]
    prevues = ((declencheurs.get("workflow_dispatch") or {}).get("inputs")) or {}
    pb = [f"entrée inconnue « {k} » (prévues : {', '.join(prevues) or 'aucune'})" for k in entrees if k not in prevues]
    pb += [f"entrée obligatoire « {k} » manquante" for k, d in prevues.items()
           if (d or {}).get("required") and "default" not in (d or {}) and k not in entrees]
    pb += [f"médias tiers en archive publique non chiffrée « {n} » : chiffrer l'archive (.bin) ou garder les rushs hors de l'usine publique"
           for n in medias_tiers_exposes(w)]
    return pb


# 12/12 : secrets dont l'absence ne casse pas l'atelier (le code s'en passe) : jamais un motif de refus du lancement
FACULTATIFS = {"FORMULAIRE_GEMINI"}


def secrets_utilises(atelier, racine=USINE):
    txt = (Path(racine) / ".github" / "workflows" / atelier).read_text()
    return sorted(set(re.findall(r"secrets\.([A-Za-z0-9_]+)", txt)) - {"GITHUB_TOKEN"} - FACULTATIFS)


def _sh(*cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def _gh(chemin, *opts):
    r = _sh("gh", "api", *opts, chemin)
    return r.stdout if r.returncode == 0 else None


def verifier_reseau(atelier):
    pb = []
    noms = _gh(f"repos/{DEPOT}/actions/secrets?per_page=100", "--jq", ".secrets[].name")
    if noms is not None:
        manque = [s for s in secrets_utilises(atelier) if s not in noms.split()]
        if manque: pb.append(f"secrets absents du dépôt : {', '.join(manque)}")
    for nom, d in (("usine", USINE), ("données", DONNEES)):
        if not (d / ".git").exists(): continue
        _sh("git", "fetch", "-q", "origin", "main", cwd=d)
        # 07/12 : le journal des lancements, écrit par le lanceur lui-même, ne bloque jamais le lancement suivant
        # 14/12 : relais.json et relais_chat_compte.json sont écrits seuls par le relais de Chat, comme le journal
        auto = ("data/analyse/garantie.json", "data/analyse/lancements.jsonl", "livrables/",
                "data/analyse/relais.json", "data/analyse/relais_chat_compte.json")
        sale = [l for l in _sh("git", "status", "--porcelain", cwd=d).stdout.splitlines()
                if l[3:].strip() and not l[3:].startswith(auto) and not l.startswith("??")]
        if sale: pb.append(f"{nom} : modifications non commitées ({', '.join(l[3:] for l in sale[:4])})")
        local, distant = (_sh("git", "rev-parse", r, cwd=d).stdout.strip() for r in ("HEAD", "origin/main"))
        if local != distant and _sh("git", "merge-base", "--is-ancestor", "HEAD", "origin/main", cwd=d).returncode != 0:
            pb.append(f"{nom} : commits non poussés (l'atelier tournerait sur l'ancienne version)")
    if not pb:
        rate = tests_verts()
        if rate: pb.append("tests des leçons en échec : " + rate)
    return pb


# 13/12 (créateur : « 10 minutes pour créer un Doc, ce n'est pas normal ») : mesuré sur le test officiel du flux Studio,
# GitHub a pris 25 s (écriture : 8 s) et le lanceur 4 min, parce qu'il rejouait les 461 tests avant CHAQUE lancement,
# même quand ce code venait de les passer. Les tests sont rejoués seulement si le code (usine + données) a changé depuis
# la dernière suite verte. Rien de non poussé ne passe : la vérification git au-dessus a lieu avant.
TESTS_VERTS = Path.home() / ".cache" / "squabot" / "tests_verts.json"


# Le dépôt de données reçoit un enregistrement du bot toutes les quelques minutes (états, journaux, vidéos) : seules les
# règles que les tests lisent comptent dans la version (leur empreinte git), sinon les tests repartiraient à chaque fois.
# 13/12 : pas la feuille de route, Chat-Feuille y écrit à toute heure et le bot refait ses vues toutes les 5 minutes (lancement
# de 01 h 14 UTC : 4 min 42 au lieu de quelques secondes, parce que Chat-Feuille avait écrit pendant les tests).
REGLES_DONNEES = ("comptes", "themes", "recettes", "sources", "voix", "plateformes.yaml", "cerveau.yaml",
                  "musiques.yaml", "data/analyse/lecons.yaml", "squabot")
VERTS_SCHEMA = 2
VERTS_HEURES = 6                                # au-delà, la suite repart quand même (données qui ont pu bouger)


def _version_code():
    v = {}
    if (USINE / ".git").exists(): v["usine"] = _sh("git", "rev-parse", "HEAD", cwd=USINE).stdout.strip()
    if (DONNEES / ".git").exists():
        v["donnees"] = {r: _sh("git", "rev-parse", f"HEAD:{r}", cwd=DONNEES).stdout.strip() for r in REGLES_DONNEES}
    return v


def tests_verts(forcer=False):
    """Suite complète des tests, sauf si ce même code l'a déjà passée. → None si verte, sinon les dernières lignes."""
    v = _version_code()
    try: deja = json.loads(TESTS_VERTS.read_text())
    except Exception: deja = {}
    recent = False
    try: recent = (datetime.now(timezone.utc) - datetime.fromisoformat(deja["le"])).total_seconds() < VERTS_HEURES * 3600
    except Exception: pass
    if not forcer and v and recent and deja.get("schema") == VERTS_SCHEMA and deja.get("version") == v:
        print(f"tests déjà verts pour ce code ({deja.get('resultat', '')}, {deja.get('le', '')[:16]}) : pas rejoués", flush=True)
        return None
    try:
        t = subprocess.run([sys.executable, "-X", "faulthandler", "-m", "pytest", "-q", "-x", "-p", "no:logging", "tests"],
                           cwd=USINE, capture_output=True, text=True, errors="replace", timeout=1200,
                           env={**os.environ, "SQUABOT_DONNEES": str(DONNEES)})
    except subprocess.TimeoutExpired:
        return "Délai de la suite pytest dépassé (20 min), pas de feu vert"
    fin = (t.stdout or "").strip().splitlines()[-3:]
    resume = fin[-1] if fin else ""
    if t.returncode:
        code = str(t.returncode)
        if t.returncode < 0:
            try: code += f" ({signal.Signals(-t.returncode).name})"
            except (ValueError, AttributeError): pass
        traces = (getattr(t, "stderr", "") or "").strip().splitlines()
        diag = traces[:3] + traces[-8:] if len(traces)>11 else traces
        return " | ".join([f"pytest sortie {code}", *fin, *diag])[:3000]
    if not re.search(r"\b[1-9]\d* passed\b", resume) or re.search(r"\b(?:failed|errors?)\b", resume):
        return "pytest sorti à 0 sans résumé de réussite valide : " + resume[:200]
    if _version_code() != v:
        return "Le code ou les règles du dépôt privé ont changé pendant la suite : aucun résultat mis en cache"
    TESTS_VERTS.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tests-verts-", dir=TESTS_VERTS.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump({"schema": VERTS_SCHEMA, "version": v, "le": datetime.now(timezone.utc).isoformat(),
                       "resultat": resume[:80]}, f)
        os.replace(tmp, TESTS_VERTS)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return None


def cause(run_id):
    """Les lignes utiles du journal du premier travail en échec."""
    jobs = json.loads(_gh(f"repos/{DEPOT}/actions/runs/{run_id}/jobs") or "{}").get("jobs", [])
    job = next((j for j in jobs if j.get("conclusion") == "failure"), None)
    if not job: return "échec sans travail en échec (annulé ?)"
    log = _gh(f"repos/{DEPOT}/actions/jobs/{job['id']}/logs") or ""
    lignes = [re.sub(r"^\S+Z ", "", l) for l in log.splitlines()]
    utiles = [l for l in lignes if re.search(r"Traceback|Error|error|refus|::error|FAILED|assert", l)
              and not re.search(r"onnxruntime|DeprecationWarning|^\[command\]|liberror", l)]
    return "\n".join(utiles[-8:]) or "\n".join(lignes[-15:])


def lancer(atelier, entrees, attendre=True, forcer=False):
    pb = verifier(atelier, entrees)
    if not pb and not forcer: pb = verifier_reseau(atelier)
    if pb:
        print("LANCEMENT REFUSÉ :\n  - " + "\n  - ".join(pb)); return 2
    t0 = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    opts = ["-X", "POST", "-f", "ref=main"] + [x for k, v in entrees.items() for x in ("-f", f"inputs[{k}]={v}")]
    for essai in range(5):          # 05/12 (leçon relance-reessaie) : panne passagère de GitHub (502/503) → on réessaie
        r = _sh("gh", "api", *opts, f"repos/{DEPOT}/actions/workflows/{atelier}/dispatches")
        if r.returncode == 0 or not re.search(r"HTTP 5\d\d", r.stderr or ""): break
        print(f"GitHub en panne passagère ({r.stderr.strip()[:60]}), nouvel essai dans {20 * (essai + 1)} s", flush=True)
        time.sleep(20 * (essai + 1))
    if r.returncode != 0:
        print("LANCEMENT REFUSÉ par GitHub :", r.stderr.strip()); return 2
    run = None
    for _ in range(20):
        time.sleep(4)
        s = _gh(f"repos/{DEPOT}/actions/workflows/{atelier}/runs?event=workflow_dispatch&per_page=5&created=%3E%3D{t0}",
                "--jq", ".workflow_runs[0].id")
        if s and s.strip() not in ("", "null"): run = s.strip(); break
    print(f"lancé : {atelier} {entrees or ''} → https://github.com/{DEPOT}/actions/runs/{run}")
    if not attendre or not run: return 0
    while True:
        etat = json.loads(_gh(f"repos/{DEPOT}/actions/runs/{run}") or "{}")
        if etat.get("status") == "completed": break
        time.sleep(30)
    fin = etat.get("conclusion")
    print("résultat :", fin)
    if fin != "success":
        c = cause(run)
        print(c)
        j = DONNEES / "data" / "analyse" / "lancements.jsonl"
        if j.parent.exists():
            with j.open("a") as fh:
                fh.write(json.dumps({"date": t0, "atelier": atelier, "entrees": entrees, "run": run, "fin": fin,
                                     "cause": c[-600:]}, ensure_ascii=False) + "\n")
        return 1
    return 0


if __name__ == "__main__":
    if "--tests" in sys.argv:                 # suite complète seule (verte → les lancements suivants ne la rejouent pas)
        r = tests_verts(forcer=True); print(r or "tests verts"); sys.exit(1 if r else 0)
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if not a: print(__doc__); sys.exit(2)
    sys.exit(lancer(a[0], dict(x.split("=", 1) for x in a[1:]), "--sans-attendre" not in sys.argv, "--forcer" in sys.argv))
