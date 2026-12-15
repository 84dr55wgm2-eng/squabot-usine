"""Banc M1-09b hors production : prépare et mesure un lot privé sans réseau."""
import argparse
import hashlib
import json
import math
import re
import shutil
import sys
import tempfile
import time
from fractions import Fraction
from pathlib import Path
from statistics import median

import bench_restauration as bench

CATEGORIES = {"score", "visage", "contour"}
ALIAS = re.compile(r"P[0-9]{2}$")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def source_path(root, path):
    dest = (root / path).resolve()
    if not dest.is_relative_to(root.resolve()) or not dest.is_file():
        raise ValueError("source absente ou hors du dossier privé")
    return dest


def manifest(rows, lab=False):
    if not rows or (not lab and len(rows) != 20):
        raise ValueError("20 plans requis pour le lot de décision")
    seen, spans = set(), {}
    for row in rows:
        i, sha, cat = row["id"], row["sha256"], row["categorie"]
        start, count = row["debut_image"], row["images"]
        if (not ALIAS.fullmatch(i) or i in seen or not re.fullmatch(r"[a-f0-9]{64}", sha)
                or cat not in CATEGORIES or type(start) is not int or start < 0
                or type(count) is not int or not 12 <= count <= 150):
            raise ValueError("plan invalide ou alias dupliqué")
        if any(start < end and start + count > old for old, end in spans.get(sha, [])):
            raise ValueError("plans qui se chevauchent dans une même source")
        spans.setdefault(sha, []).append((start, start + count))
        seen.add(i)
    if not lab and (len(spans) < 10 or {r["categorie"] for r in rows} != CATEGORIES):
        raise ValueError("10 sources et les 3 catégories sont requises")


def timeline(path, fps, count):
    # Détecte un VFR ou une image sautée même si le débit moyen et le total coïncident.
    obj = json.loads(bench.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                "-show_frames", "-show_streams", "-show_entries",
                                "frame=best_effort_timestamp:stream=time_base,sample_aspect_ratio",
                                "-of", "json", str(path)]))
    stream, = obj["streams"]
    if stream.get("sample_aspect_ratio") not in (None, "1:1"):
        raise ValueError("pixels non carrés")
    base = Fraction(stream["time_base"])
    pts = [int(f["best_effort_timestamp"]) for f in obj["frames"]]
    if len(pts) != count or not pts or any(
        abs((p - pts[0]) * base - Fraction(n, 1) / fps) > base
        for n, p in enumerate(pts)
    ) or any(a >= b for a, b in zip(pts, pts[1:])):
        raise ValueError("chronologie non alignée")


def encode(source, path, filters, lossless):
    codec = ["-c:v", "ffv1"] if lossless else ["-c:v", "libx264", "-crf", "33"]
    bench.run(["ffmpeg", "-nostdin", "-v", "error", "-threads", "2", "-i", str(source),
               "-vf", filters, "-filter_threads", "2", "-an", "-fps_mode", "passthrough",
               "-threads", "2", *codec, "-color_range", "tv", "-colorspace", "bt709",
               "-color_primaries", "bt709", "-color_trc", "bt709", str(path)])


def prepare(row, root, directory, lab):
    src = source_path(root, row["source"])
    if digest(src) != row["sha256"]:
        raise ValueError("SHA-256 source différent")
    w, h, fps, total = bench.video_info(src)
    start, count = row["debut_image"], row["images"]
    # Aucun agrandissement du master : un export déjà petit n'est pas une référence 1440p.
    want = (288, 512) if lab else (1440, 2560)
    if w * want[1] != h * want[0] or w < want[0] or h < want[1] or start + count > total:
        raise ValueError("master non vertical 9:16, trop petit ou intervalle absent")
    if not lab:
        color = json.loads(bench.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                      "-show_entries", "stream=color_space,color_primaries,color_transfer,color_range,field_order",
                                      "-of", "json", str(src)]))["streams"][0]
        if (any(color.get(key) != "bt709" for key in ("color_space", "color_primaries", "color_transfer"))
                or color.get("color_range") != "tv" or color.get("field_order") != "progressive"):
            raise ValueError("master attendu : progressif SDR BT.709, plage limitée, métadonnées présentes")
    timeline(src, Fraction(fps), total)
    master, weak = directory / "master.mkv", directory / "degrade.mkv"
    encode(src, master, f"trim=start_frame={start}:end_frame={start+count},setpts=PTS-STARTPTS,"
           f"scale={want[0]}:{want[1]}:flags=lanczos,setsar=1,format=yuv420p", True)
    encode(master, weak, f"scale={want[0]//4}:{want[1]//4}:flags=area,format=yuv420p", False)
    for path in (master, weak):
        timeline(path, Fraction(fps), count)
    return master, weak


def decision(scores, reviews, lab, categories=None):
    if lab or len(scores) != 20 or set(scores) != set(reviews):
        return {"adoption": False, "raison": "lot ou jury incomplet"}
    categories = categories or {}
    if any(r.get("identite") not in (("intacte",) if categories.get(i) == "visage" else ("intacte", "non_applicable"))
           or r.get("chiffres") not in (("intacts",) if categories.get(i) == "score" else ("intacts", "non_applicable"))
           or r.get("scintillement") != "non_aggrave" or r.get("verifie") is not True
           for i, r in reviews.items()):
        return {"adoption": False, "raison": "défaut ou verdict non vérifié"}
    deltas = []
    for variants in scores.values():
        baseline, candidate = variants["lanczos"], variants.get("modele")
        if not candidate or not {"vmaf", "ssimulacra2"} <= candidate.keys() & baseline.keys():
            return {"adoption": False, "raison": "mesures perceptuelles ou modèle absents"}
        d = [candidate["psnr_y_db"][q] - baseline["psnr_y_db"][q] for q in ("median", "p10")]
        if any(not math.isfinite(value) for value in d):
            return {"adoption": False, "raison": "PSNR non fini"}
        deltas.append(d)
    gain, tail = median([x[0] for x in deltas]), min([x[1] for x in deltas])
    # Le seuil p10 est appliqué à chaque plan pour ne pas cacher une queue dégradée.
    return {"adoption": gain >= 1 and tail > 0, "gain_median_db": gain, "gain_p10_pire_plan_db": tail}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("sources", type=Path)
    p.add_argument("sortie", type=Path, help="nouveau dossier privé")
    p.add_argument("--candidats", type=Path)
    p.add_argument("--jury", type=Path)
    p.add_argument("--labo", action="store_true", help="contrôle technique ; adoption toujours interdite")
    p.add_argument("--preparer-seulement", action="store_true")
    args = p.parse_args()
    rows = json.loads(args.manifest.read_text())["plans"]
    manifest(rows, args.labo)
    available = bench.filter_available("libvmaf")
    ss = shutil.which("ssimulacra2")
    if args.jury and not args.candidats:
        p.error("jury fourni sans candidats")
    if not args.labo and not args.preparer_seulement and not (available and ss):
        p.error("FFmpeg avec libvmaf et SSIMULACRA2 réel requis")
    reviews = json.loads(args.jury.read_text()) if args.jury else {}
    args.sortie.mkdir(mode=0o700)
    scores, provenance, start = {}, {}, time.monotonic()
    for row in rows:
        i = row["id"]
        directory = args.sortie / i
        directory.mkdir(mode=0o700)
        master, weak = prepare(row, args.sources, directory, args.labo)
        provenance[i] = {"master_sha256": digest(master), "degrade_sha256": digest(weak)}
        if args.preparer_seulement:
            continue
        info = bench.video_info(master)
        variants = {"lanczos": (weak, ""),
                    "filtre_cpu": (weak, "deblock=filter=weak,hqdn3d=1.2:1:3:2,")}
        if args.candidats:
            candidate = source_path(args.candidats, i + ".mkv")
            timeline(candidate, Fraction(info[2]), info[3])
            if bench.video_info(candidate) != info:
                raise ValueError("format modèle différent du master")
            candidate_sha = digest(candidate)
            provenance[i]["candidat_sha256"] = candidate_sha
            review = reviews.get(i)
            if review and (review.get("candidat_sha256") != candidate_sha
                           or review.get("master_sha256") != provenance[i]["master_sha256"]):
                raise ValueError("verdict associé à une autre version")
            variants["modele"] = (candidate, "")
        with tempfile.TemporaryDirectory(dir=args.sortie) as tmp:
            scores[i] = {
                name: bench.measure(master.resolve(), video.resolve(), info, Path(tmp) / name,
                                    filtres, available, ss, stride=8, index_aligned=True)
                for name, (video, filtres) in variants.items()
            }
    # PSNR n'est pas une mesure d'identité, de texte ni de scintillement.
    report = {"labo": args.labo, "vmaf": available, "ssimulacra2": bool(ss),
              "secondes_cpu_murales": round(time.monotonic() - start, 3), "provenance": provenance,
              "scores": scores, "decision": decision(scores, reviews, args.labo, {r["id"]: r["categorie"] for r in rows})}
    (args.sortie / "rapport.json").write_text(json.dumps(bench.json_safe(report), indent=2) + "\n")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError) as exc:
        sys.exit(str(exc))
