"""Canari local de l'atelier : uniquement des entrées synthétiques, sans réseau."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


ID = "LAB-SYNTHETIQUE"
WIDTH, HEIGHT, FPS = 1080, 1920, 30
PLAN = (
    {"asset": "rouge", "in": 0, "out": 15, "dst_in": 0, "dst_out": 15},
    {"asset": "bleu", "in": 15, "out": 30, "dst_in": 15, "dst_out": 30},
)


def valider_entree(ident, run_medias):
    if ident != ID or run_medias != "":
        raise ValueError("CAS_REEL_NON_AUTORISE_DANS_CE_RUNNER")


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                    "-y", *args], check=True, timeout=120)


def verifier_master(path):
    data = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,width,height,sample_aspect_ratio,avg_frame_rate,nb_frames",
        "-of", "json", str(path)
    ], timeout=15)
    streams = json.loads(data)["streams"]
    images = [s for s in streams if s["codec_type"] == "video"]
    son = [s for s in streams if s["codec_type"] == "audio"]
    if len(images) != 1 or len(son) != 1:
        raise ValueError("PISTES")
    v = images[0]
    if (v["width"], v["height"], v["sample_aspect_ratio"], v["avg_frame_rate"],
            int(v["nb_frames"])) != (WIDTH, HEIGHT, "1:1", "30/1", FPS):
        raise ValueError("FORMAT")
    return {"largeur": WIDTH, "hauteur": HEIGHT, "fps": FPS, "images": FPS,
            "pistes_audio": 1}


def render(out):
    with tempfile.TemporaryDirectory() as td:
        stage = Path(td)
        master = stage / "synth.mp4"
        morceaux = []
        for i, plan in enumerate(PLAN):
            couleur = ("red", "blue")[i]
            morceaux += ["-f", "lavfi", "-i", f"color={couleur}:s=320x180:r=30:d=1"]
        filtre = ";".join(
            f"[{i}:v]trim=start_frame={p['in']}:end_frame={p['out']},"
            "crop=90:160:114:10,scale=1080:1920,setsar=1,setpts=PTS-STARTPTS"
            f"[v{i}]" for i, p in enumerate(PLAN))
        filtre += ";[v0][v1]concat=n=2:v=1:a=0,setpts=N/(30*TB)[v]"
        ffmpeg(*morceaux, "-f", "lavfi", "-i",
               "sine=frequency=440:sample_rate=48000:duration=1",
               "-filter_complex_threads", "1", "-filter_complex", filtre,
               "-map", "[v]", "-map", "2:a", "-r", "30", "-threads", "2",
               "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
               "-pix_fmt", "yuv420p", str(master))
        metriques = verifier_master(master)
        ffmpeg("-i", str(master), "-vf",
               r"select=eq(n\,0)+eq(n\,15),scale=270:480,tile=2x1",
               "-frames:v", "1", "-threads", "1", str(stage / "planche.jpg"))
        meta = {"schema": "synth-plan.v1", "id": ID, "scenes": PLAN,
                "note": "Canari de montage, non CutPlan v0 réel, aucun rush privé."}
        verdict = {"statut": "NON_EVALUABLE", "motif": "CANARI_SYNTHETIQUE",
                   "mesures_techniques": metriques,
                   "master_sha256": hashlib.sha256(master.read_bytes()).hexdigest()}
        (stage / "cutplan.json").write_text(json.dumps(meta, indent=2) + "\n")
        (stage / "jury.json").write_text(json.dumps(verdict, indent=2) + "\n")
        out.mkdir(exist_ok=False)
        for name in ("synth.mp4", "planche.jpg", "cutplan.json", "jury.json"):
            (out / name).write_bytes((stage / name).read_bytes())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--id", default=ID)
    p.add_argument("--run-medias", default="")
    p.add_argument("--out", default="triche-lab", type=Path)
    args = p.parse_args()
    try:
        valider_entree(args.id, args.run_medias)
    except ValueError:
        raise SystemExit("CAS_REEL_NON_AUTORISE_DANS_CE_RUNNER") from None
    render(args.out)


if __name__ == "__main__":
    main()
