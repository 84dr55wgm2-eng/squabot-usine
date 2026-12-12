"""Gros œil sur carte graphique (10/12) : Qwen3-VL sur une carte Modal regarde les images du clip (kaggle/oeil/oeil.py).

Gratuit tant qu'on reste dans le crédit mensuel offert (plafond de dépense à 0 $ côté Modal) : le bot compte ses secondes
dans data/analyse/gpu.json et s'arrête de lui-même à PLAFOND_H heures par mois. Sans clé Modal, sans crédit ou en cas
d'échec, il renvoie None et le reste de la chaîne (IA gratuites, œil local) continue : le bot n'est jamais bloqué par lui.
"""
import datetime as dt, json, os, subprocess, sys, tempfile, shutil, threading
from pathlib import Path
from . import config

MODELE = os.environ.get("SQUABOT_OEIL_GPU") or "Qwen/Qwen3-VL-8B-Instruct"
GROS = os.environ.get("SQUABOT_OEIL_GROS") or "qwen4"       # 11/12 : duel gagné par Qwen4 ; « qwen3 » = revenir à l'œil 8B seul
CARTE = os.environ.get("SQUABOT_OEIL_CARTE") or "L4"          # 24 Go : le modèle 8B tient en demi-précision
PLAFOND_H = 30                                             # heures de carte par mois, sous le crédit offert
PLAFOND_JOUR_S = 2700                                      # 45 min de carte par jour : la fin du mois n'est jamais à sec
MOTEUR = Path(__file__).resolve().parents[1]


def _journal(): return config.RACINE / "data" / "analyse" / "gpu.json"


_VERROU = threading.Lock()       # 12/12 : deux relectures au gros œil en même temps (rédacteur) ne s'écrasent pas le compteur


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
    return consomme() < PLAFOND_H * 3600 and consomme(dt.datetime.utcnow().strftime("%Y-%m-%d")) < PLAFOND_JOUR_S


def regarder(mp4, consigne="", questions=(), delai=int(os.environ.get("SQUABOT_OEIL_DELAI") or 1800)):
    """→ {"decoupage": texte, "reponses": [{"id", "texte"}], "modele", "secondes"} ou None."""
    if not disponible(): return None
    d = Path(tempfile.mkdtemp(prefix="oeil_")); e, s = d / "e", d / "s"; e.mkdir(); s.mkdir()
    try:
        shutil.copy(str(mp4), e / "clip.mp4")
        (e / "demande.json").write_text(json.dumps({"modele": MODELE, "consigne": consigne, "questions": list(questions)}, ensure_ascii=False))
        out = r = None
        for qui in ([GROS] if GROS == "qwen4" else []) + ["qwen3"]:          # 11/12 : Qwen4 d'abord, l'œil 8B en repli
            if qui == "qwen4":
                cmd = ["calcul/modal_qwen4.py", "--entrees", str(e), "--sortie", str(s), "--mode", "oeil"]
                env = {"SQUABOT_GPU": CARTE, "SQUABOT_DUEL": "qwen4"}; nom = "Qwen4-35B-A3B"
            else:
                cmd = ["calcul/modal_job.py", "--script", "kaggle/oeil/oeil.py", "--entrees", str(e), "--sortie", str(s)]
                env = {"SQUABOT_GPU": CARTE, "SQUABOT_IMAGE": "oeil", "SQUABOT_OEIL_GPU": MODELE}; nom = MODELE
            debut = dt.datetime.utcnow()
            try: r = subprocess.run([sys.executable, "-m", "modal", "run", *cmd], cwd=str(MOTEUR), env={**os.environ, **env},
                                    capture_output=True, text=True, timeout=delai)
            except subprocess.TimeoutExpired: r = None
            ecoule = (dt.datetime.utcnow() - debut).total_seconds()
            f = s / "oeil.json"
            out = json.loads(f.read_text()) if f.exists() else None
            if out and not any(str(x.get("texte") or "").strip() for x in out.get("reponses") or []) and not out.get("decoupage"):
                out = None                                                   # il a tourné mais n'a rien dit : repli
            with _VERROU:
                try: h = json.loads(_journal().read_text())
                except Exception: h = []
                h.append({"quand": debut.strftime("%Y-%m-%d %H:%M"), "secondes": round(ecoule), "carte": CARTE, "modele": nom,
                          "ok": bool(out and not out.get("erreur"))})
                _journal().write_text(json.dumps(h[-500:], ensure_ascii=False, indent=0))
            if out or not disponible(): break
            print(f"  gros œil : {nom} n'a pas répondu, repli", flush=True); f.unlink(missing_ok=True)
        if not out:
            jl = s / "job.log"                               # le script a tourné mais a planté : sa fin dit pourquoi
            fin = jl.read_text(errors="ignore")[-900:] if jl.exists() else ((r.stderr or r.stdout)[-600:] if r else "délai dépassé")
            print("  gros œil : pas de réponse —", fin.replace("\n", " | "), flush=True); return None
        print(f"  gros œil : {out.get('modele')} sur {out.get('carte')}, {out.get('secondes')} s"
              + (f", erreur {out['erreur'][:120]}" if out.get("erreur") else ""), flush=True)
        return None if out.get("erreur") and not out.get("decoupage") else out
    except Exception as ex:
        print("  gros œil : indisponible", str(ex)[:120], flush=True); return None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def decouper(mp4, consigne, mes=None, contexte="", cle=None):
    """Découpage du clip en deux temps (10/12 : d'un seul bloc, le modèle 8B répète la même phrase en boucle) :
    1. le gros œil regarde chaque passage court délimité par les mesures et le décrit en deux phrases ;
    2. une IA d'écriture assemble ces descriptions, les faits mesurés et la consigne en un découpage complet.
    → dict comme comprendre.clip, ou None (sans carte, sans mesure ou en cas d'échec : la suite de la chaîne continue)."""
    if not disponible() or not mes: return None
    from . import perception, recette
    from .llm import demander, extraire_json
    seg = perception.segments(mes)
    if not seg: return None
    q0 = recette.texte("perception.SEGMENT")
    qs = [{"id": k, "de": de, "a": a, "zone": perception.zone_du_passage(mes, de, a),      # les mesures dirigent le regard
           "texte": q0.format(de=de, a=a, contexte=str(contexte)[:300] or "?",
                              mesure=perception.faits_du_passage(mes, de, a))} for k, (de, a) in enumerate(seg)]
    print("  gros œil :", len(qs), "passages,", sum(1 for q in qs if q["zone"]), "avec zoom sur l'action", flush=True)
    r = regarder(mp4, questions=qs)
    if not r or not r.get("reponses"): return None
    vus, fiches = [], []
    for rep in r["reponses"]:
        k = rep.get("id")
        if not (isinstance(k, int) and 0 <= k < len(seg) and str(rep.get("texte") or "").strip()): continue
        fi = perception.recouper(extraire_json(rep["texte"]) if "{" in str(rep["texte"]) else None, str(rep["texte"]), mes, *seg[k])
        fiches.append(fi)
    vus = [perception.ligne_passage(fi) for fi in perception.enchainer(fiches, mes)]
    if not vus: return None
    try:                                                      # le maître enseigne : ces passages deviennent des exemples pour l'élève
        from . import eleve
        print("  élève :", eleve.retenir(mp4, fiches, mes, cle or Path(str(mp4)).stem), "exemple(s) retenus", flush=True)
    except Exception as e: print("  élève : rien retenu", str(e)[:100], flush=True)
    try:
        rep, qui = demander([{"role": "user", "content": consigne + "\n\n" + recette.texte("perception.MONTAGE").format(passages="\n".join(vus))}],
                            json_attendu=True, temperature=0.2, max_tokens=8000)
        d = extraire_json(rep)
    except Exception as e:
        print("  gros œil : assemblage impossible", str(e)[:120], flush=True); return None
    if not isinstance(d, dict) or not d.get("moments"):
        print("  gros œil : découpage illisible", flush=True); return None
    d["modele"] = f"gros œil {r.get('modele')} ({r.get('carte')}) + {qui}"; d["passages_vus"] = vus; d["passages"] = fiches
    return d
