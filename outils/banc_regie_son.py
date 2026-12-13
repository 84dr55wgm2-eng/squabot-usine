"""Banc 20 plans générés et deux exports à écouter à l'aveugle. Aucun service distant."""
import argparse
import copy
import json
from pathlib import Path
import random
import re
import statistics
import subprocess

import numpy as np
import soundfile as sf

from squabot import fabrique, regie_son as r, son

FPS, SR, LONG = 30, 48000, 2
W, H = 240, 424
NOM = "boom-hit-medium"
OFFSETS = (-270, 165, 210, -132, 67, 300, -200, 102, -75, 248,
           -312, 141, 84, -174, 215, -120, 280, 53, -190, 117)


def appel(args, timeout=60):
    return subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-y", *map(str,args)],
                          capture_output=True, check=True, timeout=timeout)


def dessiner(d):
    """Un plan de deux secondes par impact : le contact est à la 1re image touchant la ligne."""
    y, x = np.mgrid[:H,:W]
    sol, rayon = 334, 16
    f = d / "contacts.mp4"
    ff = subprocess.Popen(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-an", "-threads", "2",
                           "-c:v", "libx264", "-preset", "fast", "-crf", "24", "-pix_fmt", "yuv420p", str(f)],
                          stdin=subprocess.PIPE)
    contacts = []
    try:
        for i in range(len(OFFSETS)):
            arrivee = 23 + (i*7 % 14)
            premier = None
            for k in range(FPS*LONG):
                dy = min(sol - rayon, int(82 + (sol - rayon - 82) * (k/arrivee)**2))
                if k > arrivee:
                    dy -= max(0,int(83*np.sin(np.pi*min(1.0, (k-arrivee)/27))))
                cx = 79 + 15*(i%6)
                ballon = ((x-cx)**2+(y-dy)**2 <= rayon**2)
                if premier is None and ballon[sol].any():
                    premier = i*LONG+k/FPS
                frame = np.empty((H,W,3),np.uint8)
                frame[:] = (24+i%3*9,41+i%4*9,63+i%5*7)
                frame[sol:, :, :] = (55,73,81)
                frame[sol:sol+2, :, :] = (140,174,185)
                frame[ballon] = (243,202,90)
                ff.stdin.write(frame.tobytes())
            if premier is None:
                raise RuntimeError("contact absent")
            contacts.append(premier)
    finally:
        ff.stdin.close()
        if ff.wait(timeout=20) != 0:
            raise RuntimeError("encodage des plans impossible")
    return f, contacts


def plans_mots(contacts):
    plans, mots = [], []
    for i, t in enumerate(contacts):
        a, b = f"plan{i}", f"impact{i}"
        mots += [{"w": a, "s": i*LONG}, {"w": b, "s": t+OFFSETS[i]/1000}]
        plans.append({"a":a,"bruit":{"a":b,"son":NOM,"gain":.54}})
    v = fabrique.resoudre_plans({"plans":plans}, mots, len(contacts)*LONG)
    for i, p in enumerate(v):
        p["_sous"] = [{"cle":f"p{i}","debut":i*LONG,"fin":(i+1)*LONG}]
    return v


def repere(signal, t_sec, motif, sync):
    n = int((t_sec - .49) * SR)
    fin = int((t_sec + .49) * SR) + len(motif)
    zone = signal[n:fin]
    # Cherche le même bruitage sur les échantillons, pas un pic arbitraire dans la musique.
    taille = 1 << (len(zone) + len(motif)-2).bit_length()
    conv = np.fft.irfft(np.fft.rfft(zone,n=taille)*np.fft.rfft(motif[::-1],n=taille),n=taille)
    k = int(np.argmax(conv[len(motif)-1:len(zone)]))
    return (n+k)/SR+sync


def mesurer(plans, contacts):
    # L’attaque seule suffit et reste mesurable quand la réverbération dépasse la fin.
    motif = son.sfx(NOM, SR)[:int(.18 * SR)]
    sync = son.kit(NOM)["sync_at"]
    dry = np.zeros(SR*len(contacts)*LONG)
    for p in plans:
        for t, nom, g in p["_bruits"]:
            son.poser_bruit(dry,t,nom,g,SR)
    return [round(1000*(repere(dry,t,motif,sync)-t),2) for t in contacts]


def niveau(f):
    p = appel(["-i",f,"-af","loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json","-f","null","-"])
    m = re.search(rb'\{\s*"input_i".*?\}',p.stderr,re.S)
    return json.loads(m.group(0).decode())


def demo(d, video, plans_a, plans_b):
    nb, t = 6, 6*LONG
    narration = d/"voix.wav"
    appel(["-loglevel","error","-f","lavfi","-i","flite=text='Listen to the ball as it touches the ground. Does the sound land on contact?':voice=slt",
           "-af","apad","-t",t,"-ar",SR,narration])
    pistes, clips = {}, {}
    for i, hz in enumerate([151,211,179,256,138,195]):
        pos = np.arange(4*SR)/SR
        rng = np.random.default_rng(49+i)
        wave = .12*np.sin(2*np.pi*hz*pos)*(0.6+0.4*np.sin(2*np.pi*2.1*pos))+.022*rng.standard_normal(len(pos))
        f = d/f"ambiance{i}.wav"
        sf.write(f,wave,SR)
        cle = f"p{i}"
        fabrique.ORIGINE[cle] = (str(f),.5)
        fabrique.TEMPS_SOURCE[cle] = {"source":str(f),"debut":.5,"lineaire":True}
        fabrique.SONS[cle] = .29
        clips[cle] = (cle, "")
        pistes[cle] = str(f)
    raccords = []
    for i, mode in ((0,"J"),(2,"L")):
        a,b = f"p{i}",f"p{i+1}"
        raccords.append(dict(type=mode,coupe=2*(i+1),secondes=.18,sortant=a,entrant=b,
                             sha256_sortant=r.empreinte(pistes[a]),sha256_entrant=r.empreinte(pistes[b])))
    args = [("ancien",plans_a,()),("recalage",plans_b,raccords)]
    random.SystemRandom().shuffle(args)
    sortie = {}
    for lettre,(variante,plans,rc) in zip(("A","B"),args):
        f = d/f"{lettre}.wav"
        son.mixer(narration,f,t,[],bruits=[x for p in plans[:nb] for x in p["_bruits"]])
        journal = fabrique.son_des_clips(plans[:nb],clips,f,voix_seule=narration,raccords=rc)
        if rc and len(journal)!=2:
            raise RuntimeError("J et L non mixés")
        sortie[lettre] = [variante, f, niveau(f), journal]
    cible = min(float(x[2]["input_i"]) for x in sortie.values()) - .15
    rapports = {}
    for lettre,(variante,f,stats,journal) in sortie.items():
        gain = cible - float(stats["input_i"])
        out = d/f"M1-07-{lettre}.mp4"
        appel(["-loglevel","error","-i",video,"-i",f,"-t",t,"-map","0:v:0","-map","1:a:0",
               "-c:v","copy","-af",f"volume={gain:.2f}dB","-c:a","aac","-b:a","96k","-movflags","+faststart",out])
        vu = niveau(out)
        rapports[lettre] = dict(variante=variante,lufs=float(vu["input_i"]),true_peak=float(vu["input_tp"]),raccords=journal)
    return rapports


def main():
    p=argparse.ArgumentParser()
    p.add_argument("dossier", type=Path)
    p.add_argument("--sans-demo", action="store_true")
    a=p.parse_args(); d=a.dossier
    d.mkdir(parents=True, exist_ok=True)
    video,contacts = dessiner(d)
    ancien=plans_mots(contacts); nouveau=copy.deepcopy(ancien)
    cles={f"p{i}":(f"v{i}","") for i in range(len(contacts))}
    meta={f"v{i}":{"source":str(video),"debut":i*LONG,"lineaire":True} for i in range(len(contacts))}
    ident = r.empreinte(video)
    preuves=[dict(cle=f"p{i}",effet=NOM,pts_source=t,origine="annotation_image",confiance=1.,sha256_source=ident)
             for i,t in enumerate(contacts)]
    ops=[]
    for i,p in enumerate(nouveau):  # le moteur limite à dix contacts par vidéo, chaque plan est un cas individuel du banc.
        ops.extend(r.caler([p],cles,meta,[preuves[i]],FPS,son.kit))
    avant,apres=mesurer(ancien,contacts),mesurer(nouveau,contacts)
    result = {"origine":"plans synthétiques, contacts visuels rendus", "n":len(contacts),
              "couverture":len(ops),"avant_ms":avant,"apres_ms":apres,
              "mediane_avant_ms":statistics.median(map(abs,avant)),"mediane_apres_ms":statistics.median(map(abs,apres))}
    if not a.sans_demo:
        result["cle_aveugle"] = demo(d,video,ancien,nouveau)
    (d/"mesures.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="cle_aveugle"},ensure_ascii=False))


if __name__=="__main__":
    main()
