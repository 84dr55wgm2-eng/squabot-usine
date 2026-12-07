"""Essai Concat (07/12, créateur : « on va utiliser Concat ») : pilote le moteur de Concat (programme à part, AGPL, rien
copié ici) par son API JSON-RPC sur l'entrée standard : un projet vertical, des plans bout à bout, une transition à chaque
coupe, puis l'export mp4. Usage : python outils/concat_essai.py <concat-cli> <dossier_plans> <sortie.mp4> [transitions…]
"""
import json, os, pathlib, subprocess, sys, tempfile, time

TRANSITIONS = ["concat.whip-pan", "concat.zoom-transition", "concat.flash-transition", "concat.glitch-transition",
               "concat.light-leak-transition", "concat.film-burn"]


class Concat:
    def __init__(self, binaire):
        self.p = subprocess.Popen([binaire, "api"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.n = 0
        self.evenements = []

    def appel(self, methode, **params):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": methode, "params": params}) + "\n")
        self.p.stdin.flush()
        while True:
            ligne = self.p.stdout.readline()
            if not ligne: raise RuntimeError(f"Concat s'est arrêté pendant {methode}")
            m = json.loads(ligne)
            if m.get("id") == self.n:
                if "error" in m: raise RuntimeError(f"{methode} : {m['error']}")
                return m.get("result")
            self.evenements.append(m)

    def attendre(self, fin, echec, delai=1800):
        t0 = time.time()
        while time.time() - t0 < delai:
            for m in self.evenements:
                if m.get("method") == fin: return m.get("params")
                if m.get("method") == echec: raise RuntimeError(f"{echec} : {m.get('params')}")
            ligne = self.p.stdout.readline()
            if not ligne: raise RuntimeError("Concat s'est arrêté pendant l'export")
            m = json.loads(ligne)
            if m.get("method", "").endswith("progress"): print(" ", m.get("params"), flush=True)
            self.evenements.append(m)
        raise TimeoutError(fin)


def monter(binaire, plans, sortie, transitions=None, duree_tr=0.5):
    transitions = transitions or TRANSITIONS
    c = Concat(binaire)
    lieu = tempfile.mkdtemp()
    projet = c.appel("project.create", location=lieu, name="essai",
                     video={"width": 1080, "height": 1920, "rateNum": 30, "rateDen": 1})
    print("projet :", json.dumps(projet)[:300], flush=True)
    chemin = os.path.join(lieu, "essai")
    if isinstance(projet, dict) and projet.get("path"): chemin = projet["path"]
    debut = 0.0
    for i, f in enumerate(plans):
        m = c.appel("media.import", path=chemin, file=str(pathlib.Path(f).resolve()))
        print("  import :", json.dumps(m)[:400], flush=True)
        mid = m.get("createdId") or m.get("id") or m.get("mediaId") or (m.get("media") or {}).get("id")
        lon = (((m.get("project") or {}).get("media") or {}).get(mid) or {}).get("length")
        duree = lon / 705_600_000 if lon else 2.5   # unités de Concat : 705 600 000 par seconde
        print(f"plan {i + 1} : {mid} ({duree:.2f} s)", flush=True)
        c.appel("edit.apply", path=chemin, command={"op": "addClipAtFirstFree", "mediaId": mid, "start": debut})
        if i:
            tr = transitions[(i - 1) % len(transitions)]
            c.appel("edit.apply", path=chemin, command={"op": "addTransitionClip", "start": debut - duree_tr / 2,
                                                        "duration": duree_tr, "transitionId": tr, "name": tr})
            print(f"  coupe à {debut:.2f} s : {tr}", flush=True)
        debut += duree
    c.appel("project.save", path=chemin)
    job = c.appel("export.run", path=chemin, output=str(pathlib.Path(sortie).resolve()), crf=20, preset="fast")
    print("export :", job, flush=True)
    print("fini :", c.attendre("export.done", "export.failed"), flush=True)
    return sortie


if __name__ == "__main__":
    b, dossier, sortie = sys.argv[1:4]
    plans = sorted(pathlib.Path(dossier).glob("*.mp4"))
    monter(b, plans, sortie, sys.argv[4:] or None)
