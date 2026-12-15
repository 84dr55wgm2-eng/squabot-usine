"""Offline synthetic renderer; joins only complete, intact scene receipts."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter

HERE = Path(__file__).resolve().parent
KINDS = ("cycles",)
FPS = 24

def cmd(*args):
    return subprocess.check_output([str(a) for a in args], timeout=360).decode().strip()

def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()

def render(path, lanes, idx, scenes, frames, threads):
    if not 1 <= lanes <= scenes <= 20 or not 0 <= idx < lanes or not 1 <= frames <= 96 or not 1 <= threads <= 8:
        raise ValueError("bad lane or fixture size")
    path.mkdir(parents=True, exist_ok=True)
    profile = {
        "blender": cmd("blender", "--version").splitlines()[0],
        "ffmpeg": cmd("ffmpeg", "-version").splitlines()[0],
        "device": "CPU",
        "fixture_sha256": sha(HERE / "c1b_cycles_scene.py"),
        "fps": FPS, "frames": frames, "scenes": scenes, "threads": threads,
    }
    batch = perf_counter()
    rows = []
    for i in range(idx, scenes, lanes):
        out = path / f"s{i:02}.mp4"
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            start = perf_counter()
            with (path / f"s{i:02}.log").open("wb") as log:
                subprocess.run(
                    ["blender", "-b", "-noaudio", "--factory-startup", "--python-exit-code", "1",
                     "--python", str(HERE / "c1b_cycles_scene.py"), "--", str(work), str(i),
                     "--frames", str(frames), "--threads", str(threads)],
                    stdout=log, stderr=subprocess.STDOUT, check=True, timeout=540)
            t = perf_counter()
            if len(list(work.glob("frame-*.png"))) != frames:
                raise ValueError("missing PNG frames")
            temp = out.with_suffix(".partial.mp4")
            cmd("ffmpeg", "-y", "-v", "error", "-framerate", FPS, "-i", work / "frame-%04d.png",
                "-frames:v", frames, "-an", "-c:v", "libx264", "-threads", 1, "-pix_fmt", "yuv420p",
                "-preset", "veryfast", "-crf", 18, temp)
            temp.replace(out)
            rows.append({"index": i, "sha256": sha(out), "bytes": out.stat().st_size,
                         "cycles_s": round(t-start, 3), "encode_s": round(perf_counter()-t, 3)})
    doc = {"lane": idx, "lanes": lanes, "profile": profile, "seconds": round(perf_counter()-batch, 3), "rows": rows}
    (path / "receipt.json").write_text(json.dumps(doc))
    return doc

def assemble(out, paths):
    start = perf_counter()
    profile, lanes = None, None
    by_idx, seen_lanes = {}, set()
    for p in paths:
        p = p.resolve()
        d = json.loads((p / "receipt.json").read_text())
        if profile is None:
            profile, lanes = d["profile"], d["lanes"]
        if d["profile"] != profile or d["lanes"] != lanes or d["lane"] in seen_lanes or not 0 <= d["lane"] < lanes:
            raise ValueError("mismatched receipt profile or lane")
        seen_lanes.add(d["lane"])
        expected = list(range(d["lane"], profile["scenes"], lanes))
        if [j["index"] for j in d["rows"]] != expected:
            raise ValueError("bad scene ownership")
        for j in d["rows"]:
            i = j["index"]
            src = p / f"s{i:02}.mp4"
            if i in by_idx or not src.is_file() or src.stat().st_size != j["bytes"] or sha(src) != j["sha256"]:
                raise ValueError("unverified scene file")
            by_idx[i] = src
    if not profile or len(seen_lanes) != lanes or set(by_idx) != set(range(profile["scenes"])):
        raise ValueError("incomplete batch")
    out.mkdir(parents=True, exist_ok=True)
    master = out / "master.mp4"
    tmp = out / "master.partial.mp4"
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        sequence = []
        for i, original in sorted(by_idx.items()):
            link = work / f"s{i:02}.mp4"
            link.symlink_to(original)
            sequence.append(f"file '{link.name}'\n")
        (work / "list.txt").write_text("".join(sequence))
        cmd("ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "1", "-i", work / "list.txt",
            "-c", "copy", "-movflags", "+faststart", tmp)
    # Decoded identity is the main criterion; byte identity is reported separately.
    nv = int(cmd("ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
                 "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", tmp))
    if nv != profile["frames"] * profile["scenes"]:
        raise ValueError("bad assembled frame count")
    dec = cmd("ffmpeg", "-v", "error", "-i", tmp, "-map", "0:v:0", "-f", "hash", "-hash", "sha256", "-")
    tmp.replace(master)
    return {"seconds": round(perf_counter()-start, 3), "frames": nv,
            "sha256": sha(master), "decoded_video": dec, "profile": profile}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="op", required=True)
    r = sub.add_parser("shard")
    r.add_argument("dir", type=Path)
    r.add_argument("lanes", type=int)
    r.add_argument("lane", type=int)
    r.add_argument("--scenes", type=int, default=20)
    r.add_argument("--frames", type=int, default=48)
    r.add_argument("--threads", type=int, default=2)
    j = sub.add_parser("assemble")
    j.add_argument("dir", type=Path)
    j.add_argument("paths", nargs="+", type=Path)
    a = p.parse_args()
    b = render(a.dir, a.lanes, a.lane, a.scenes, a.frames, a.threads) if a.op == "shard" else assemble(a.dir, a.paths)
    print(json.dumps(b, sort_keys=True))

if __name__ == "__main__":
    main()
