"""Rendus comparatifs d'un lot de labo (LOT-TG-1612) : A0 témoin, A1 repère visuel seul, A2 son seul, A3 les deux.
Hors production : ne publie rien, ne lit aucune fiche de chaîne. Les quatre versions sortent du MÊME témoin, par le MÊME
encodage (A0 compris), pour que seules les couches et le son ajouté diffèrent (protocole de Chat, LOT-TG-1612-CHAT@2).
Le repère (PNG, place, secondes) et le son (fichier, seconde de l'attaque, gain) sont DICTÉS par le plan : rien n'est deviné ici.

  python3 outils/lot_rendus.py plan.json sortie/
plan.json : {"temoin": "A-temoin.mp4", "sha256": "…", "couches": [{type: asset, fichier, de, a, x, y, largeur, opacite}],
             "son": {"fichier": "impact.wav", "attaque_s": 2.32, "gain_db": -6}}   (couches ou son absents = version non rendue)
"""
import hashlib, json, re, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import triche_pilote as tp


def sha(f): return hashlib.sha256(Path(f).read_bytes()).hexdigest()


def images(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames",
                        "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip()
    return int(r or 0)


def niveau(f):
    """(LUFS intégré, crête vraie en dBTP) mesurés par ffmpeg ; (None, None) si la vidéo n'a pas de son."""
    r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(f), "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    i, p = re.findall(r"I:\s+(-?[\d.]+) LUFS", r), re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r)
    return (float(i[-1]), float(p[-1])) if i and p else (None, None)


def encoder(video, sortie, son=None):
    """Encodage unique des quatre versions. son = None, ou le son dicté, mêlé SANS normalisation (la piste d'origine garde son gain)."""
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video)]
    audio = ["-map", "0:a?"]
    if son:
        ms = max(0, round(float(son["attaque_s"]) * 1000))
        cmd += ["-i", str(son["chemin"]), "-filter_complex",
                f"[1:a]volume={float(son.get('gain_db', 0))}dB,adelay={ms}:all=1[s];[0:a][s]amix=inputs=2:duration=first:normalize=0[a]"]
        audio = ["-map", "[a]"]
    cmd += ["-map", "0:v:0", *audio, "-map_metadata", "-1", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-b:a", "128k", "-movflags", "+faststart", str(sortie)]
    subprocess.run(cmd, check=True, timeout=900)
    return Path(sortie)


def rendre(plan, dossier, sortie):
    dossier, sortie = Path(dossier), Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    temoin = dossier / plan["temoin"]
    if plan.get("sha256") and sha(temoin) != plan["sha256"]:
        raise SystemExit(f"témoin différent du manifeste : {sha(temoin)[:12]} au lieu de {plan['sha256'][:12]}")
    couches = [c for c in plan.get("couches") or [] if c.get("type") == "asset"]
    son = dict(plan["son"], chemin=dossier / plan["son"]["fichier"]) if plan.get("son") else None
    pose = tp.poser_couches(temoin, couches, dossier, sortie / "_pose.mp4") if couches else None
    versions = {"A0": (temoin, None)}
    if pose: versions["A1"] = (pose, None)
    if son: versions["A2"] = (temoin, son)
    if pose and son: versions["A3"] = (pose, son)
    bilan = {"temoin": {"sha256": sha(temoin), "images": images(temoin)}, "versions": {}}
    for nom, (video, s) in versions.items():
        f = encoder(video, sortie / f"{nom}.mp4", s)
        lufs, crete = niveau(f)
        bilan["versions"][nom] = {"sha256": sha(f), "images": images(f), "duree_s": round(tp.duree(f), 3), "lufs": lufs, "crete_dbtp": crete,
                                  "repere": bool(video is pose), "son_ajoute": bool(s)}
    if pose: pose.unlink()
    (sortie / "bilan.json").write_text(json.dumps(bilan, ensure_ascii=False, indent=1))
    return bilan


if __name__ == "__main__":
    plan_f = Path(sys.argv[1])
    print(json.dumps(rendre(json.loads(plan_f.read_text()), plan_f.parent, sys.argv[2]), ensure_ascii=False, indent=1))
