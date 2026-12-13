"""Borne la fabrication CI et conserve uniquement des points d'étape publics sans données."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import time

ETAPES = frozenset({
    "demarrage", "verification", "voix", "calage", "realisation", "medias",
    "son", "rendu", "encodage", "habillage", "miniature", "controle", "fin",
})


def _ecrire(chemin, contenu):
    tmp = chemin.with_name(f"{chemin.name}.{os.getpid()}.tmp")   # 13/12 : le rapport et le point d'étape avaient le même fichier temporaire
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(contenu, f)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(chemin)


def etape(nom):
    fichier = os.environ.get("SQUABOT_ETAPE_FABRICATION")
    if fichier and nom in ETAPES:
        _ecrire(Path(fichier), {"etape": nom, "depuis": time.monotonic()})


def _arreter(processus, grace):
    # Une session propre évite qu'un navigateur ou FFmpeg hérite du job après l'arrêt du parent.
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(processus.pid, sig)
        except ProcessLookupError:
            break
        if sig == signal.SIGTERM:
            try:
                processus.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                pass
    processus.wait()


def surveiller(commande, rapport, *, total=3900, par_etape=2400, intervalle=1, grace=5):
    rapport = Path(rapport)
    rapport.parent.mkdir(parents=True, exist_ok=True)
    point = rapport.with_suffix(".etape")
    point.unlink(missing_ok=True)
    debut = time.monotonic()
    def signal_arret(_sig, _frame):
        raise InterruptedError
    ancien = signal.signal(signal.SIGTERM, signal_arret)
    p = None
    derniere, historique = None, []
    try:
        p = subprocess.Popen(commande, start_new_session=True, env={
            **os.environ, "SQUABOT_ETAPE_FABRICATION": str(point),
        })
        while True:
            # 13/12 : l'état du processus est lu AVANT son point d'étape : un processus qui écrit son étape puis s'arrête
            # entre deux lectures laisse quand même sa dernière étape dans le rapport (sinon « demarrage », faux).
            code = p.poll()
            maintenant = time.monotonic()
            try:
                d = json.loads(point.read_text())
                nom, depuis = d["etape"], d["depuis"]
                if nom not in ETAPES or not debut <= depuis <= maintenant:
                    raise ValueError
            except (FileNotFoundError, ValueError, KeyError, TypeError):
                nom, depuis = "demarrage", debut
            if (nom, depuis) != derniere:
                derniere = (nom, depuis)
                historique = (historique + [[nom, round(depuis - debut)]])[-32:]
            age = maintenant - debut
            immobile = maintenant - depuis
            motif = ("sortie" if code is not None else "delai_total" if age >= total else
                     "delai_etape" if immobile >= par_etape else "en_cours")
            _ecrire(rapport, {"etape": nom, "etat": motif,
                              "secondes": round(age), "secondes_etape": round(immobile),
                              "code": code, "historique": historique})
            if code is not None:
                return code if code >= 0 else 128 - code
            if motif != "en_cours":
                _arreter(p, grace)
                return 124
            time.sleep(intervalle)
    except (KeyboardInterrupt, InterruptedError):
        if p is not None:
            _arreter(p, grace)
        return 130
    finally:
        signal.signal(signal.SIGTERM, ancien)
        if p is not None and p.poll() is None:
            _arreter(p, grace)
        point.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("rapport")
    parser.add_argument("commande", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    raise SystemExit(surveiller(args.commande, args.rapport))
