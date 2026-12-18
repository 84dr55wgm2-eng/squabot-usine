"""Archive chiffrée des ateliers (dépôt public : aucune archive lisible, 18/12).
  sceller <sortie.sqb> <chemin ou motif>...   tar des fichiers, arborescence comme upload-artifact, puis AES-256 (openssl)
  ouvrir  <archive.sqb | dossier> <dest>       déchiffre et extrait chaque .sqb
  deposer <téléchargé> <dest> <nom|fusion|dossiers> range ce que download-artifact a reçu (anciennes archives en clair
                                               d'avant le 18/12 : copiées telles quelles, en lecture seulement)
Clé : variable CLE (16 caractères minimum). Sans clé valable : refus, rien n'est écrit."""
import glob, os, subprocess, sys, tarfile
from pathlib import Path

OSSL = ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-pass", "env:CLE"]


def _cle():
    if len(os.environ.get("CLE", "")) < 16:
        sys.exit("archive : clé absente ou trop courte (secret SQUABOT_CLE), rien n'est écrit")


def _racine_motif(m):
    p = Path(m)
    parts = []
    for x in p.parts:
        if any(c in x for c in "*?["): break
        parts.append(x)
    r = Path(*parts) if parts else Path(".")
    return r if (r.is_dir() and len(parts) < len(p.parts)) or p.is_dir() else r.parent


def fichiers(motifs):
    inclus, exclus, racines = [], set(), []
    for m in motifs:
        m = m.strip()
        if not m: continue
        if m.startswith("!"):
            for x in glob.glob(m[1:], recursive=True):
                x = Path(x)
                exclus.update(str(y.resolve()) for y in ([x] + (list(x.rglob("*")) if x.is_dir() else [])))
            continue
        racines.append(_racine_motif(m).resolve())
        for x in glob.glob(m, recursive=True):
            x = Path(x)
            inclus += [y for y in ([x] if x.is_file() else x.rglob("*")) if y.is_file()]
    vus, res = set(), []
    for f in inclus:
        k = str(f.resolve())
        if k not in vus and k not in exclus:
            vus.add(k); res.append(f.resolve())
    racine = Path(os.path.commonpath([str(r) for r in racines])) if racines else Path(".").resolve()
    return racine, res


def sceller(sortie, motifs):
    _cle()
    racine, fs = fichiers(motifs)
    if not fs:
        print("archive : aucun fichier"); return 2
    sortie = Path(sortie); sortie.parent.mkdir(parents=True, exist_ok=True)
    tmp = sortie.with_suffix(".part")
    with open(tmp, "wb") as out:
        p = subprocess.Popen(OSSL + ["-salt", "-e"], stdin=subprocess.PIPE, stdout=out)
        with tarfile.open(fileobj=p.stdin, mode="w|") as t:
            for f in fs: t.add(str(f), arcname=os.path.relpath(f, racine), recursive=False)
        p.stdin.close()
        if p.wait(): tmp.unlink(missing_ok=True); sys.exit("archive : échec du chiffrement")
    tmp.rename(sortie)
    print(f"archive : {len(fs)} fichier(s) scellé(s)")
    return 0


def ouvrir(src, dest):
    _cle()
    src = Path(src)
    archives = [src] if src.is_file() else sorted(src.rglob("*.sqb"))
    if not archives: sys.exit("archive : aucune archive .sqb à ouvrir")
    for a in archives:
        d = Path(dest); d.mkdir(parents=True, exist_ok=True)
        with open(a, "rb") as inp:
            p = subprocess.Popen(OSSL + ["-d"], stdin=inp, stdout=subprocess.PIPE)
            try:
                with tarfile.open(fileobj=p.stdout, mode="r|") as t:
                    t.extractall(d, filter="data")
            except tarfile.TarError:
                p.kill(); p.wait(); sys.exit("archive : déchiffrement refusé (mauvaise clé ?)")
            if p.wait(): sys.exit("archive : déchiffrement refusé (mauvaise clé ?)")
    print(f"archive : {len(archives)} archive(s) ouverte(s)")
    return 0


def deposer(tmp, dest, mode):
    import shutil
    tmp, dest = Path(tmp), Path(dest)
    if mode == "nom":                                   # une archive nommée : son contenu directement dans dest
        deposer_un(tmp, dest); return 0
    for sd in sorted(x for x in tmp.iterdir() if x.is_dir()):   # un sous-dossier par archive reçue
        deposer_un(sd, dest if mode == "fusion" else dest / sd.name)
    return 0


def deposer_un(src, d):
    import shutil
    if list(src.rglob("*.sqb")):
        ouvrir(src, d)
    else:
        shutil.copytree(src, d, dirs_exist_ok=True)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "deposer": sys.exit(deposer(*sys.argv[2:]))
    if len(sys.argv) < 4 or sys.argv[1] not in ("sceller", "ouvrir"): sys.exit(__doc__)
    if sys.argv[1] == "sceller":
        motifs = [l for a in sys.argv[3:] for l in a.splitlines()]
        sys.exit(sceller(sys.argv[2], motifs))
    sys.exit(ouvrir(sys.argv[2], sys.argv[3]))
