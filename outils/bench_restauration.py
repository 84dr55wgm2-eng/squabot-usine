"""Compare restoration candidates to Lanczos against one aligned SDR reference."""

import argparse
import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from statistics import median


def run(command, directory=None):
    return subprocess.run(
        command, cwd=directory, capture_output=True, text=True, check=True, timeout=600,
    ).stdout


def video_info(path):
    output = run([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
        "-show_entries", "stream=width,height,avg_frame_rate,nb_read_frames",
        "-of", "json", str(path),
    ])
    stream, = json.loads(output)["streams"]
    return (stream["width"], stream["height"], stream["avg_frame_rate"], int(stream["nb_read_frames"]))


def filter_available(name):
    return any(
        len(fields := line.split()) >= 2 and fields[1] == name
        for line in run(["ffmpeg", "-hide_banner", "-filters"]).splitlines()
    )


def summarize(values):
    ordered = sorted(values)
    if not ordered:
        raise ValueError("No per-frame scores")
    return {
        "frames": len(ordered),
        "median": median(ordered),
        "p10": ordered[math.ceil(len(ordered) / 10) - 1],
    }


def sample_pngs(source, destination, filters):
    destination.mkdir()
    run([
        "ffmpeg", "-nostdin", "-v", "error", "-threads", "4", "-i", str(source),
        "-vf", filters, "-an", "-fps_mode", "passthrough", "-threads", "1",
        str(destination / "%08d.png"),
    ])
    return sorted(destination.glob("*.png"))


def ssimulacra2_scores(executable, reference, candidate, reference_info, directory, preprocessing, stride):
    width, height, _, frames = reference_info
    selector = f"select=not(mod(n\\,{stride})),"
    scale = f"scale={width}:{height}:flags=lanczos:in_color_matrix=bt709,format=rgb24"
    reference_frames = sample_pngs(reference, directory / "reference", selector + scale)
    candidate_frames = sample_pngs(candidate, directory / "candidate", preprocessing + selector + scale)
    expected = math.ceil(frames / stride)
    if len(reference_frames) != expected or len(candidate_frames) != expected:
        raise ValueError("SSIMULACRA2 samples do not cover the same frame indices")
    return summarize([
        float(run([executable, str(original), str(distorted)]).strip())
        for original, distorted in zip(reference_frames, candidate_frames)
    ])


def measure(reference, candidate, reference_info, directory, preprocessing="", vmaf=False, ssimulacra2=None, stride=30, *, index_aligned=False):
    directory.mkdir()
    width, height, fps, frames = reference_info
    candidate_width, candidate_height, candidate_fps, candidate_frames = video_info(candidate)
    if width * candidate_height != height * candidate_width:
        raise ValueError(f"Reference and candidate must have the same aspect ratio: {candidate}")
    if (candidate_fps, candidate_frames) != (fps, frames):
        raise ValueError(f"Reference and candidate must have matching fps and frame counts: {candidate}")

    # Seul le banc de lot active ce chemin, après contrôle complet des PTS.
    # Évite que 66 ms vs 67 ms (arrondi du conteneur) décale les paires.
    timestamp = f"N/(({fps})*TB)" if index_aligned else "PTS-STARTPTS"

    def evaluate(metric):
        graph = (
            f"[0:v]settb=AVTB,setpts={timestamp},format=yuv420p[ref];"
            f"[1:v]settb=AVTB,setpts={timestamp},{preprocessing}"
            f"scale={width}:{height}:flags=lanczos,format=yuv420p[test];"
            f"[test][ref]{metric}"
        )
        run([
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "4", "-i", str(reference),
            "-threads", "4", "-i", str(candidate), "-filter_complex_threads", "2",
            "-filter_complex", graph, "-an", "-f", "null", "-",
        ], directory)

    evaluate("psnr=stats_file=psnr.log:shortest=1:repeatlast=0")
    evaluate("ssim=stats_file=ssim.log:shortest=1:repeatlast=0")
    psnr = [float(score) for score in re.findall(r"\bpsnr_y:(\S+)", (directory / "psnr.log").read_text())]
    ssim = [float(score) for score in re.findall(r"\bAll:(\S+)", (directory / "ssim.log").read_text())]
    if len(psnr) != frames or len(ssim) != frames:
        raise ValueError(f"Metrics did not cover all {frames} frames")
    result = {"psnr_y_db": summarize(psnr), "ssim": summarize(ssim)}
    if vmaf:
        evaluate("libvmaf=log_fmt=json:log_path=vmaf.json:n_threads=2:shortest=1:repeatlast=0")
        scores = [frame["metrics"]["vmaf"] for frame in json.loads((directory / "vmaf.json").read_text())["frames"]]
        if len(scores) != frames:
            raise ValueError("VMAF did not cover every aligned frame")
        result["vmaf"] = summarize(scores)
    if ssimulacra2:
        result["ssimulacra2"] = ssimulacra2_scores(
            ssimulacra2, reference, candidate, reference_info, directory, preprocessing, stride,
        )
    return result


def json_safe(value):
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, float) and not math.isfinite(value):
        return "inf" if value > 0 else "undefined"
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="Clean progressive SDR master")
    parser.add_argument("degraded", type=Path, help="Aligned degraded copy, possibly smaller")
    parser.add_argument("--basicvsr", type=Path, help="Aligned output from an externally run BasicVSR++ model")
    parser.add_argument("--ssimulacra2-stride", type=int, default=30, help="Score every Nth frame when ssimulacra2 is on PATH")
    args = parser.parse_args()
    if args.ssimulacra2_stride < 1:
        parser.error("--ssimulacra2-stride must be positive")

    reference, degraded = args.reference.resolve(), args.degraded.resolve()
    info = video_info(reference)
    vmaf = filter_available("libvmaf")
    ssimulacra2 = shutil.which("ssimulacra2")
    variants = {
        "lanczos": (degraded, ""),
        "deblock_denoise_lanczos": (degraded, "deblock=filter=weak,hqdn3d=1.2:1:3:2,"),
    }
    if args.basicvsr:
        variants["basicvsr_plus_plus"] = (args.basicvsr.resolve(), "")

    with tempfile.TemporaryDirectory() as temporary:
        scores = {
            name: measure(
                reference, candidate, info, Path(temporary) / name, filters, vmaf,
                ssimulacra2, args.ssimulacra2_stride,
            )
            for name, (candidate, filters) in variants.items()
        }
    baseline = scores["lanczos"]["psnr_y_db"]
    comparison = {}
    for name, metrics in scores.items():
        if name == "lanczos":
            continue
        candidate = metrics["psnr_y_db"]
        delta = candidate["median"] - baseline["median"]
        delta_p10 = candidate["p10"] - baseline["p10"]
        comparison[name] = {
            "delta_median_db": delta,
            "delta_p10_db": delta_p10,
            "passes_psnr_gate": delta >= 1 and delta_p10 > 0,
        }
    if vmaf:
        vmaf_status = "measured"
    else:
        vmaf_status = "libvmaf filter unavailable in this FFmpeg build"
    report = {
        "scores": scores,
        "comparison": comparison,
        "vmaf": vmaf_status,
        "ssimulacra2": "sampled" if ssimulacra2 else "executable unavailable",
    }
    print(json.dumps(json_safe(report), indent=2))


if __name__ == "__main__":
    main()
