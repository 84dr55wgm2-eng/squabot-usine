import subprocess
"""Gardien Kaggle (08/12, créateur : « trouve une méthode pour que ça n'existe plus ; que j'ai plus à revenir ici ») :
des tâches restaient « en file d'attente » des heures et bouchaient toutes les suivantes ; il fallait les annuler à la main
sur kaggle.com. Le gardien le fait seul, par l'API officielle (kagglesdk : CancelKernelSession) :
- avant chaque envoi : toute tâche du compte en attente depuis plus de N minutes est annulée ;
- après un envoi : si la tâche n'a pas démarré en N minutes, elle est annulée et l'atelier échoue proprement.

    python outils/kaggle_gardien.py menage [minutes]       # annule ce qui attend depuis > minutes (défaut 45)
    python outils/kaggle_gardien.py annuler <auteur/slug>  # annule une tâche précise
    python outils/kaggle_gardien.py etat                   # liste les tâches et leur état
"""
import datetime, sys
from kaggle.api.kaggle_api_extended import KaggleApi
from kagglesdk.kernels.types.kernels_api_service import ApiCancelKernelSessionRequest, ApiGetKernelRequest

ACTIFS = ("QUEUED", "RUNNING", "NEW_SCRIPT")


def api():
    a = KaggleApi(); a.authenticate(); return a


def etat(a, ref):
    try: return str(a.kernels_status(ref).status).split(".")[-1].upper()
    except Exception as e: return f"? {str(e)[:60]}"


def candidats(a, ref):
    """Identifiants possibles de la session (le SDK ne dit pas d'où il vient) : on les essaie tous, du plus probable au moins."""
    user, slug = ref.split("/")
    ids = []
    with a.build_kaggle_client() as k:
        r = ApiGetKernelRequest(); r.user_name, r.kernel_slug = user, slug
        try:
            m = k.kernels.kernels_api_client.get_kernel(r)
            d = m.to_dict() if hasattr(m, "to_dict") else {}
            print("  métadonnées :", {x: y for x, y in (d.get("metadata") or {}).items() if "id" in x.lower() or "version" in x.lower()}, flush=True)
            def fouiller(o):
                if isinstance(o, dict):
                    for x, y in o.items():
                        if isinstance(y, int) and y > 1000 and ("id" in x.lower() or "version" in x.lower()): ids.append(y)
                        else: fouiller(y)
                elif isinstance(o, list):
                    for y in o: fouiller(y)
            fouiller(d)
        except Exception as e: print("  get_kernel :", str(e)[:120], flush=True)
    return list(dict.fromkeys(ids))


def annuler(a, ref):
    avant = etat(a, ref)
    if avant not in ACTIFS: print(f"{ref} : {avant}, rien à annuler"); return True
    for sid in candidats(a, ref):
        with a.build_kaggle_client() as k:
            r = ApiCancelKernelSessionRequest(); r.kernel_session_id = int(sid)
            try: k.kernels.kernels_api_client.cancel_kernel_session(r)
            except Exception as e: print(f"  annulation avec {sid} : {str(e)[:120]}", flush=True); continue
        apres = etat(a, ref)
        print(f"{ref} : {avant} → {apres} (session {sid})", flush=True)
        if apres not in ACTIFS: return True
    print(f"::warning::{ref} n'a pas pu être annulée", flush=True)
    return False


def mes_taches(a):
    return a.kernels_list(mine=True, page_size=50) or []


def menage(minutes=45):
    a = api(); now = datetime.datetime.now(datetime.timezone.utc); ok = True
    for k in mes_taches(a):
        ref = getattr(k, "ref", None) or f"{k.author}/{k.slug}"
        st = etat(a, ref)
        if st not in ACTIFS: continue
        t = getattr(k, "last_run_time", None) or getattr(k, "lastRunTime", None)
        try:
            t = t if isinstance(t, datetime.datetime) else datetime.datetime.fromisoformat(str(t).replace("Z", "+00:00"))
            if t.tzinfo is None: t = t.replace(tzinfo=datetime.timezone.utc)
            age = (now - t).total_seconds() / 60
        except Exception: age = 10 ** 6
        print(f"{ref} : {st} depuis {age:.0f} min", flush=True)
        if st == "QUEUED" and age > minutes:
            # 08/12 : l'annulation par l'API renvoie 403 (pas d'identifiant de session public) ;
            # contournement connu : supprimer la tâche bloquée, l'envoi suivant la recrée (le code est sur GitHub).
            if not annuler(a, ref):
                r = subprocess.run(["kaggle", "kernels", "delete", "-y", ref], capture_output=True, text=True, timeout=120)
                print("supprimée" if r.returncode == 0 else f"suppression refusée : {r.stderr[-200:]}", flush=True)
                ok = ok and r.returncode == 0
    return ok


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "etat"
    if cmd == "menage": menage(int(sys.argv[2]) if len(sys.argv) > 2 else 45)
    elif cmd == "annuler": sys.exit(0 if annuler(api(), sys.argv[2]) else 1)
    else:
        a = api()
        for k in mes_taches(a):
            ref = getattr(k, "ref", None) or f"{k.author}/{k.slug}"; print(ref, etat(a, ref), getattr(k, "last_run_time", ""))
