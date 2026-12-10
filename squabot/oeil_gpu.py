"""Gros œil sur carte graphique (10/12) : Qwen3-VL sur une carte Modal regarde les images du clip (kaggle/oeil/oeil.py).

Gratuit tant qu'on reste dans le crédit mensuel offert (plafond de dépense à 0 $ côté Modal) : le bot compte ses secondes
dans data/analyse/gpu.json et s'arrête de lui-même à PLAFOND_H heures par mois. Sans clé Modal, sans crédit ou en cas
d'échec, il renvoie None et le reste de la chaîne (IA gratuites, œil local) continue : le bot n'est jamais bloqué par lui.
"""
import datetime as dt, json, os, subprocess, sys, tempfile, shutil
from pathlib import Path
from . import config

MODELE = os.environ.get("SQUABOT_OEIL_GPU", "Qwen/Qwen3-VL-8B-Instruct")
CARTE = os.environ.get("SQUABOT_OEIL_CARTE", "L4")          # 24 Go : le modèle 8B tient en demi-précision
PLAFOND_H = 30                                             # heures de carte par mois, sous le crédit offert
MOTEUR = Path(__file__).resolve().parents[1]


def _journal(): return config.RACINE / "data" / "analyse" / "gpu.json"


def consomme(mois=None):
    """Secondes de carte utilisées ce mois-ci."""
    mois = mois or dt.datetime.utcnow().strftime("%Y-%m")
    try: h = json.loads(_journal().read_text())
    except Exception: h = []
    return sum(x.get("secondes", 0) for x in h if str(x.get("quand", "")).startswith(mois))


def disponible():
    if not (os.environ.get("MODAL_TOKEN_ID") and os.environ.get("MODAL_TOKEN_SECRET")): return False
    try: import modal  # noqa: F401
    except Exception: return False
    return consomme() < PLAFOND_H * 3600


def regarder(mp4, consigne="", questions=(), delai=1800):
    """→ {"decoupage": texte, "reponses": [{"id", "texte"}], "modele", "secondes"} ou None."""
    if not disponible(): return None
    d = Path(tempfile.mkdtemp(prefix="oeil_")); e, s = d / "e", d / "s"; e.mkdir(); s.mkdir()
    try:
        shutil.copy(str(mp4), e / "clip.mp4")
        (e / "demande.json").write_text(json.dumps({"modele": MODELE, "consigne": consigne, "questions": list(questions)}, ensure_ascii=False))
        debut = dt.datetime.utcnow()
        r = subprocess.run([sys.executable, "-m", "modal", "run", "calcul/modal_job.py", "--script", "kaggle/oeil/oeil.py",
                            "--entrees", str(e), "--sortie", str(s)], cwd=str(MOTEUR), env={**os.environ, "SQUABOT_GPU": CARTE, "SQUABOT_IMAGE": "oeil", "SQUABOT_OEIL_GPU": MODELE},
                           capture_output=True, text=True, timeout=delai)
        ecoule = (dt.datetime.utcnow() - debut).total_seconds()
        f = s / "oeil.json"
        out = json.loads(f.read_text()) if f.exists() else None
        try: h = json.loads(_journal().read_text())
        except Exception: h = []
        h.append({"quand": debut.strftime("%Y-%m-%d %H:%M"), "secondes": round(ecoule), "carte": CARTE, "modele": MODELE,
                  "ok": bool(out and not out.get("erreur"))})
        _journal().write_text(json.dumps(h[-500:], ensure_ascii=False, indent=0))
        if not out:
            jl = s / "job.log"                               # le script a tourné mais a planté : sa fin dit pourquoi
            fin = jl.read_text(errors="ignore")[-900:] if jl.exists() else (r.stderr or r.stdout)[-600:]
            print("  gros œil : pas de réponse —", fin.replace("\n", " | "), flush=True); return None
        print(f"  gros œil : {out.get('modele')} sur {out.get('carte')}, {out.get('secondes')} s"
              + (f", erreur {out['erreur'][:120]}" if out.get("erreur") else ""), flush=True)
        return None if out.get("erreur") and not out.get("decoupage") else out
    except Exception as ex:
        print("  gros œil : indisponible", str(ex)[:120], flush=True); return None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def decouper(mp4, consigne):
    """Découpage complet du clip par le gros œil → dict comme comprendre.clip, ou None."""
    from .llm import extraire_json
    r = regarder(mp4, consigne=consigne)
    if not r or not r.get("decoupage"): return None
    try: d = extraire_json(r["decoupage"])
    except Exception: d = None
    if not isinstance(d, dict) or not d.get("moments"):
        print("  gros œil : découpage illisible", flush=True); return None
    d["modele"] = f"gros œil {r.get('modele')} ({r.get('carte')})"
    return d
