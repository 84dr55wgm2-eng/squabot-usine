"""Banc FFmpeg hors production pour comparer rendu complet et rendu incrémental."""
import argparse
import hashlib
import json
from pathlib import Path
import resource
import subprocess
import tempfile
import time

from squabot import cache_segments as cache

FPS, W, H, LONG = 12, 288, 512, 24
IMAGE = W*H*3


def ff(*args, **kw):
    return subprocess.run(["ffmpeg","-nostdin","-v","error", *map(str,args)],
                          check=True,timeout=90, **kw)


def cpu():
    a=resource.getrusage(resource.RUSAGE_SELF); b=resource.getrusage(resource.RUSAGE_CHILDREN)
    return a.ru_utime+a.ru_stime+b.ru_utime+b.ru_stime


def lirehashes(p):
    r=ff("-i",p,"-map","0:v:0","-vf","format=rgb24","-f","framemd5","-",capture_output=True)
    return [l.decode().split(",")[-1].strip() for l in r.stdout.splitlines() if not l.startswith(b"#")]


def etape(plan, chemin, version, cache_dir=None, poser_cache=False):
    t=time.monotonic(); c=cpu()
    deps=[]
    for i,(p,dec,zone) in enumerate(plan):
        if type(dec) is not int or not 0 <= dec <= 30 or type(zone) is not int or not 0 <= zone <= 80:
            raise ValueError("Paramètre de cadre hors limite")
        deps.append((i*LONG,(i+1)*LONG,{"source":cache.source(p),"dec":dec,"bande":zone}))
    blocs=cache.planifier(deps,globale={"profil":"fond-local-v1"},version_moteur=version,
                          format_rgb=[W,H,FPS,"rgb24"],taille=LONG)
    def rendre(a,b):
        p,dec,zone=plan[a//LONG]
        filtre=(f"fps={FPS},scale={W+dec*2}:{H+dec*2}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H},setsar=1,"
                "unsharp=5:5:0.6:5:5:0,format=rgb24")
        if zone:
            filtre+=f",drawbox=x=14:y=390:w=200:h={zone}:color=0x34a6ce@0.7:t=fill"
        r=ff("-threads",2,"-filter_threads",1,"-ss",f"{(a%LONG)/FPS:.6f}","-i",p,
             "-map","0:v:0","-an","-vf",filtre,"-frames:v",b-a,"-threads",1,
             "-pix_fmt","rgb24","-f","rawvideo","-",capture_output=True)
        if len(r.stdout)!=IMAGE*(b-a):
            raise ValueError("Source trop courte ou flux non décodable")
        return r.stdout
    stats={}
    if cache_dir is None:
        def complets():
            for b in blocs:
                brut=rendre(b.debut,b.fin)
                for j in range(0,len(brut),IMAGE):
                    yield memoryview(brut)[j:j+IMAGE]
        images=complets()
    else:
        images=cache.iterer(cache_dir,blocs,IMAGE,rendre,stats)
    # Mix témoin séparé, identique pour tous ; aucun splice AAC ou GOP.
    cmd=["ffmpeg","-nostdin","-v","error","-y","-threads","1","-filter_threads","1",
         "-f","rawvideo","-pixel_format","rgb24","-video_size",f"{W}x{H}","-framerate",str(FPS),"-i","pipe:0",
         "-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-map","0:v:0","-map","1:a:0","-shortest",
         "-c:v","ffv1","-pix_fmt","bgr0","-c:a","pcm_s16le","-threads","1",str(chemin)]
    with tempfile.TemporaryFile() as journal:
        with subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=journal) as proc:
            try:
                for frame in images: proc.stdin.write(frame)
                proc.stdin.close()
                if proc.wait(timeout=90)!=0: raise RuntimeError("Réassemblage FFmpeg en échec")
            finally:
                if proc.poll() is None: proc.kill(); proc.wait()
    return {"mur_s":round(time.monotonic()-t,3),"cpu_s":round(cpu()-c,3),**stats}


def audio(p):
    p=ff("-i",p,"-map","0:a:0","-f","s16le","-",capture_output=True)
    return hashlib.sha256(p.stdout).hexdigest()


def main():
    p=argparse.ArgumentParser()
    p.add_argument("sources",type=Path)
    p.add_argument("dossier",type=Path)
    p.add_argument("sortie",type=Path)
    a=p.parse_args()
    u=json.loads(a.sources.read_text())
    if len(u)<3: raise ValueError("Au moins trois sources réelles")
    root=a.dossier.resolve()
    sources=[(root/x["fichier"]).resolve() for x in u]
    if not all(p.is_relative_to(root) for p in sources): raise ValueError("Source hors corpus")
    if not all(cache.source(p)==x["sha256"] for p,x in zip(sources,u)): raise ValueError("Source différente du manifeste")
    a.sortie.mkdir(exist_ok=False,parents=True)
    ffv=subprocess.run(["ffmpeg","-version"],capture_output=True,text=True,check=True,timeout=8).stdout
    version=cache.empreinte([ffv,cache.source(Path(__file__)),cache.source(Path(cache.__file__))])
    ancien=[(sources[i%len(sources)],0,0) for i in range(8)]
    modifie=ancien.copy(); modifie[3]=(ancien[3][0],4,32)
    out=a.sortie
    essais={}
    for nom,liste,d in [("initial",ancien,None),("amorce",ancien,out/"cache"),
                        ("complet",modifie,None),("incremente",modifie,out/"cache")]:
        essais[nom]=etape(liste,out/(nom+".mkv"),version,d)
    pre=lirehashes(out/"initial.mkv"); a0=lirehashes(out/"amorce.mkv")
    cible=lirehashes(out/"complet.mkv"); chaud=lirehashes(out/"incremente.mkv")
    hors=list(range(3*LONG))+list(range(4*LONG,len(pre)))
    exact=len(pre)==len(cible)==8*LONG and cible==chaud and a0==pre
    sans_chgt=sum(pre[i]==chaud[i] for i in hors)
    audios=[audio(out/(k+".mkv")) for k in essais]
    mesures={"essais":essais,"frames_complet_vs_incremental_identiques":exact,
             "hors_retouche_identiques":sans_chgt,"hors_retouche_total":len(hors),
             "dans_retouche_modifiees":sum(pre[i]!=chaud[i] for i in range(3*LONG,4*LONG)),
             "audio_identique":len(set(audios))==1,"mur_facteur":essais["complet"]["mur_s"]/essais["incremente"]["mur_s"],
             "cpu_facteur":essais["complet"]["cpu_s"]/essais["incremente"]["cpu_s"],
             "octets_cache":sum(p.stat().st_size for p in (out/"cache").glob("*.rgbz"))}
    (out/"mesures.json").write_text(json.dumps(mesures,indent=2)+"\n")
    print(json.dumps(mesures))
    if not exact or sans_chgt!=len(hors) or len(set(audios))!=1:
        raise SystemExit("Écart de rendu : ne pas activer le cache")


if __name__=="__main__":
    main()
