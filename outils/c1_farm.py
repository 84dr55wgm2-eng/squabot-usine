"""Synthetic scene-farm benchmark. No network, accounts, private inputs or publication."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).parent
MANIFEST = ROOT / "c1_synthetic.json"
FPS = 30
WIDTH, HEIGHT = 1080, 1920


def cmd(*argv):
    return subprocess.check_output(argv, stderr=subprocess.PIPE, timeout=180, text=True)


def sha(x):
    return sha256(json.dumps(x, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def media_hash(path):
    with path.open("rb") as f:
        return sha256(f.read()).hexdigest()


def load(path):
    d = json.loads(Path(path).read_text())
    if not isinstance(d, dict) or set(d) != {"schema", "scenes"} or d["schema"] != "c1.synthetic.v1":
        raise ValueError("unknown synthetic manifest")
    s = d["scenes"]
    if not isinstance(s, list) or not 1 <= len(s) <= 20:
        raise ValueError("expected at most 20 scenes")
    ids = set()
    for i, scene in enumerate(s):
        if (not isinstance(scene, dict) or set(scene)!={"id","frames","color","x"}
            or not isinstance(scene["id"],str) or not re.fullmatch(r"s[0-9]{2}",scene["id"])
            or scene["id"] in ids or type(scene["frames"]) is not int or not 1 <= scene["frames"] <= 90
            or not isinstance(scene["color"],str) or not re.fullmatch(r"[a-fA-F0-9]{6}",scene["color"])
            or type(scene["x"]) is not int or not 0 <= scene["x"] <= WIDTH-320):
            raise ValueError(f"bad scene at {i}")
        ids.add(scene["id"])
    return s


def fingerprint():
    return cmd("ffmpeg", "-version").splitlines()[0]


def key(scene, profile):
    return sha(("v1", profile, WIDTH, HEIGHT, FPS, "mpeg4-q3-testsrc2", scene))


def paths(cache, digest):
    return cache/(digest+".mp4"), cache/(digest+".json")


def lookup(cache, digest):
    clip, rec = paths(cache, digest)
    if not clip.is_file() or not rec.is_file():
        return None
    meta = json.loads(rec.read_text())
    if meta.get("scene_key") != digest or meta.get("sha256") != media_hash(clip):
        raise ValueError("corrupt or mismatched scene object")
    return clip


def render(scene, profile, cache):
    h = key(scene, profile)
    if lookup(cache,h) is not None:
        return False
    clip, receipt = paths(cache,h)
    with TemporaryDirectory(dir=cache) as tmp:
        video, rec = Path(tmp)/"scene.mp4", Path(tmp)/"scene.json"
        cmd("ffmpeg","-nostdin","-v","error","-filter_threads","1","-filter_complex_threads","1",
            "-f","lavfi","-i",f"color=c=0x{scene['color']}:s={WIDTH}x{HEIGHT}:r={FPS}",
            "-f","lavfi","-i",f"testsrc2=s=320x240:r={FPS}",
            "-filter_complex",f"[0:v][1:v]overlay=x={scene['x']}:y=720,format=yuv420p",
            "-frames:v",str(scene["frames"]),"-an","-c:v","mpeg4","-threads","1","-q:v","3",
            "-g","12","-bf","0","-movflags","+faststart",str(video))
        rec.write_text(json.dumps({"scene_key":h,"sha256":media_hash(video),
                                   "frames":scene["frames"],"bytes":video.stat().st_size}))
        os.replace(video,clip)
        os.replace(rec,receipt)
    return True


def build(scenes, profile, cache, workers):
    cache.mkdir(parents=True,exist_ok=True)
    t=perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        done=list(ex.map(lambda s: render(s,profile,cache),scenes))
    return {"rendered":sum(done),"hits":len(done)-sum(done),"seconds":round(perf_counter()-t,3)}


def assemble(scenes, profile, search, out):
    t=perf_counter()
    out.mkdir(parents=True,exist_ok=True)
    refs=[]
    for scene in scenes:
        h=key(scene,profile)
        matches=[p for c in search if (p:=lookup(c,h)) is not None]
        if len(matches)!=1:
            raise ValueError(f"expected exactly one receipt for {scene['id']}: {len(matches)}")
        refs.append(matches[0].resolve())
    frames=sum(s["frames"] for s in scenes)
    media=out/"master.mp4"
    if media.exists():
        raise ValueError("refusing to overwrite an existing master")
    with TemporaryDirectory(dir=out) as tmp:
        temp=Path(tmp)
        local=temp/"parts"; local.mkdir()
        listings=[]
        for i,source in enumerate(refs):
            dest=local/f"{i:02}.mp4"
            try:
                os.link(source,dest)
            except OSError:
                shutil.copyfile(source,dest)
            listings.append(f"file parts/{dest.name}\n")
        (temp/"parts.txt").write_text("".join(listings))
        mux=temp/"master.mp4"
        cmd("ffmpeg","-nostdin","-v","error","-f","concat","-safe","1","-i",str(temp/"parts.txt"),
            "-f","lavfi","-i",f"sine=frequency=440:sample_rate=48000:duration={frames/FPS}",
            "-map","0:v","-map","1:a","-c:v","copy","-c:a","aac","-b:a","96k",str(mux))
        streams=json.loads(cmd("ffprobe","-v","error","-show_entries",
                   "stream=codec_type,width,height,nb_frames,r_frame_rate,duration","-of","json",str(mux)))["streams"]
        v,a=streams
        if (v["codec_type"],a["codec_type"],v["width"],v["height"],v["r_frame_rate"],int(v["nb_frames"])) != (
                "video","audio",WIDTH,HEIGHT,f"{FPS}/1",frames) or abs(float(a["duration"])-frames/FPS)>1/FPS:
            raise ValueError("nonconforming master")
        p=json.loads(cmd("ffprobe","-v","error","-select_streams","v","-show_entries","packet=pts_time","-of","json",str(mux)))["packets"]
        if len(p)!=frames or any(abs(float(pkt["pts_time"])-i/FPS)>2e-6 for i,pkt in enumerate(p)):
            raise ValueError("non-contiguous output timestamps")
        dt=round(perf_counter()-t,3)
        pixels=cmd("ffmpeg","-nostdin","-v","error","-threads","1","-i",str(mux),
                   "-map","0:v","-an","-c:v","rawvideo","-threads","1","-f","hash","-hash","sha256","-").strip()
        pcm=cmd("ffmpeg","-nostdin","-v","error","-i",str(mux),"-map","0:a","-vn","-c:a","pcm_s16le",
                "-f","hash","-hash","sha256","-").strip()
        os.replace(mux,media)
    return {"frames":frames,"seconds":dt,"decoded_video":pixels,"decoded_audio":pcm,
            "bytes":media.stat().st_size,"scene_bytes":sum(p.stat().st_size for p in refs)}


def revise(scenes, profile, caches, root, index, color):
    """Reprise d'une seule scène : seul le plan `index` (nouvelle couleur) est rendu, dans root/objects ; les autres
    viennent des objets déjà rendus (`caches`), puis le master est réassemblé dans root/master."""
    if not 0 <= index < len(scenes) or not re.fullmatch(r"[a-fA-F0-9]{6}",color):
        raise ValueError("bad revision")
    rev=[{**x,"color":color} if i==index else x for i,x in enumerate(scenes)]
    if rev==scenes:
        raise ValueError("revision must change a scene")
    fresh=root/"objects"
    t=perf_counter()
    missing=[x for x in rev if not any(lookup(c,key(x,profile)) is not None for c in caches)]
    r=build(missing,profile,fresh,1)
    seconds=round(perf_counter()-t,3)
    m=assemble(rev,profile,[*caches,fresh],root/"master")
    return {"rendered":r["rendered"],"hits":len(rev)-len(missing),"seconds":seconds,"master":m}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest",type=Path,default=MANIFEST)
    sub=ap.add_subparsers(dest="action",required=True)
    local=sub.add_parser("local"); local.add_argument("root",type=Path);local.add_argument("--repeat",type=int,choices=range(1,6),default=1)
    shard=sub.add_parser("shard"); shard.add_argument("cache",type=Path);shard.add_argument("lanes",type=int,choices=(1,5,20));shard.add_argument("index",type=int)
    join=sub.add_parser("assemble");join.add_argument("out",type=Path);join.add_argument("caches",type=Path,nargs="+")
    redo=sub.add_parser("revise");redo.add_argument("root",type=Path);redo.add_argument("caches",type=Path,nargs="+")
    redo.add_argument("--scene",type=int,default=7);redo.add_argument("--color",default="e03030")
    a=ap.parse_args()
    s=load(a.manifest)
    profile=fingerprint()
    if a.action=="shard":
        if not 0 <= a.index < a.lanes:
            ap.error("index not within lane count")
        r=build(s[a.index::a.lanes],profile,a.cache,1)
        print(json.dumps(r))
        return
    if a.action=="revise":
        print(json.dumps(revise(s,profile,a.caches,a.root,a.scene,a.color)))
        return
    if a.action=="assemble":
        print(json.dumps(assemble(s,profile,a.caches,a.out)))
        return
    a.root.mkdir(parents=True,exist_ok=False)
    reference=None
    for trial in range(a.repeat):
        for lanes in (1,5,20):
            root=a.root/f"{trial}-{lanes}"
            cache=root/"objects"
            r=build(s,profile,cache,lanes)
            m=assemble(s,profile,[cache],root/"baseline")
            signatures=(m["decoded_video"],m["decoded_audio"])
            if reference and signatures!=reference:
                raise ValueError("fanout changed decoded result")
            reference=signatures
            print(json.dumps({"trial":trial,"lanes_local":lanes,**r,"master":m}),flush=True)
    rev=[{**x,"color":"e03030"} if i==7 else x for i,x in enumerate(s)]
    cached=a.root/"0-1"/"objects"
    r=build(rev,profile,cached,5)
    if (r["rendered"],r["hits"])!=(1,len(s)-1):
        raise ValueError("not an incremental one-scene rebuild")
    m=assemble(rev,profile,[cached],a.root/"revised")
    clean=a.root/"clean"/"objects"
    build(rev,profile,clean,5)
    cold=assemble(rev,profile,[clean],a.root/"clean"/"master")
    if (m["decoded_video"],m["decoded_audio"])!=(cold["decoded_video"],cold["decoded_audio"]) or (
            m["decoded_video"]==reference[0] or m["decoded_audio"]!=reference[1]):
        raise ValueError("revised cut differs from cold or changed the unchanged audio")
    try:
        assemble(s,profile,[a.root/"unavailable"],a.root/"must-not-exist")
    except ValueError as e:
        if "exactly one receipt" not in str(e):
            raise
    else:
        raise ValueError("missing receipt accepted")
    print(json.dumps({"revision":r,"video_matches_clean":True,"audio_unchanged":True,"missing_receipt_rejected":True}),flush=True)


if __name__=="__main__":
    main()
