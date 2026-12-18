"""Exécuteur de plan de montage (17/12, « étages d'intelligence » : étage 0).

Les IA (Gemini, Chat, Dot) dictent un plan EXACT ; ce script l'exécute à l'image près, sans rien décider lui-même.
Il ne contient aucune direction artistique : couleurs, police, positions arrivent dans le plan (gardé dans le dépôt privé).

    python3 outils/monter_plan.py plan.json sortie.mp4

Plan (JSON) :
  da          : {"fond": "#0B0B10", "police": "Sora ExtraBold", "st": {"couleur", "contour", "y", "taille"},
                 "titre": {"taille"}, "accents": {"nom": "#RRGGBB"}}
  plans[]     : {"source", "de", "a" (secondes dans la source), "duree" (facultatif : image figée si plus long),
                 "mise": "plein" | "split",
                 plein : "crop": [x0, y0, x1, y1] en fractions de la source ;
                 split : "haut": [..], "bas": [..], "part_haut": 0.62 (le haut est cadré sans rogner, sur le fond),
                 "son": "original" (voix d'origine gardée) | "voix" (son d'origine coupé),
                 "voix": [{"fichier", "de" (secondes depuis le début du plan)}],
                 "titres": [{"texte", "accent", "de", "a", "y"}] (temps depuis le début du plan),
                 "lumiere": {"ev": +1.0, "gamma": 1.25, "hautes": -0.3} (exposition, gamma, hautes lumières : plan de nuit),
                 "son_fenetres": [[de, a, gain_dB]] (son réel du rush gardé dans ces fenêtres, temps du plan, sous la voix)}
  sous_titres[] : {"de", "a" (temps du Short), "texte", "accent": {"mots": "nom d'accent"}} — 3 mots au plus à l'écran ;
                  da.st.actif = "nom d'accent" : le mot en cours est coloré (temps du groupe partagé entre ses mots)
  fin_seche   : secondes gardées après le dernier plan (coupe sèche, pas d'outro)
  sonie       : LUFS visés (défaut -14), atteints en deux passes (mesure puis correction linéaire)
"""
import json, subprocess, sys, tempfile
from pathlib import Path

L, H, IPS = 1080, 1920, 30
POLICES = Path(__file__).resolve().parent.parent / "squabot" / "polices"


def arret(msg):
    print(f"plan refusé : {msg}", file=sys.stderr); sys.exit(2)


def ff(*a):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *a], check=True, timeout=900)


def a_du_son(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True)
    return bool(r.stdout.strip())


def cadre(c, nom):
    if not (isinstance(c, list) and len(c) == 4 and all(isinstance(v, (int, float)) for v in c)):
        arret(f"crop {nom} : 4 nombres attendus")
    x0, y0, x1, y1 = c
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        arret(f"crop {nom} hors cadre ou inversé : {c}")
    return f"crop=iw*{x1 - x0:.4f}:ih*{y1 - y0:.4f}:iw*{x0:.4f}:ih*{y0:.4f}"


def couvrir(w, h):        # remplit w×h en rognant le surplus (plein cadre)
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"


def loger(w, h, fond):    # tient entier dans w×h, sur le fond (carte d'écran lisible, rien de rogné)
    return f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={fond}"


def segment(p, k, d, da):
    src = p.get("source")
    if not src or not Path(src).exists(): arret(f"plan {k} : source introuvable")
    de, a = float(p.get("de", 0)), float(p.get("a", 0))
    if a <= de: arret(f"plan {k} : fin avant début")
    dur = max(a - de, float(p.get("duree") or 0))
    fond = da.get("fond", "#000000").replace("#", "0x")
    if p.get("mise", "plein") == "plein":
        vf = f"[0:v]{cadre(p.get('crop', [0, 0, 1, 1]), 'plein')},{couvrir(L, H)}"
    elif p["mise"] == "split":
        hh = int(round(H * float(p.get("part_haut", 0.62)) / 2) * 2)
        vf = (f"[0:v]split[h][b];[h]{cadre(p.get('haut'), 'haut')},{loger(L, hh, fond)}[h2];"
              f"[b]{cadre(p.get('bas'), 'bas')},{couvrir(L, H - hh)}[b2];[h2][b2]vstack")
    else:
        arret(f"plan {k} : mise inconnue {p.get('mise')}")
    lu = p.get("lumiere") or {}
    if lu.get("ev"): vf += f",exposure=exposure={float(lu['ev']):.3f}"
    if lu.get("gamma"): vf += f",eq=gamma={float(lu['gamma']):.3f}"
    if lu.get("hautes"): vf += f",curves=all='0/0 0.6/0.6 1/{max(0.6, 1 + float(lu['hautes']) * 0.5):.3f}'"
    if dur > a - de:   # plan plus long que la source : dernière image tenue
        vf += f",tpad=stop_mode=clone:stop_duration={dur - (a - de):.3f}"
    vf += f",fps={IPS},setsar=1,format=yuv420p[v]"
    fen = [w for w in p.get("son_fenetres") or [] if isinstance(w, list) and len(w) >= 2]
    garder = (p.get("son", "voix") == "original" or fen) and a_du_son(src)
    af = f"[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{dur:.3f}"
    if fen and p.get("son", "voix") != "original":   # son réel seulement dans les fenêtres dictées
        dedans = "+".join(f"between(t,{float(w[0]):.3f},{float(w[1]):.3f})" for w in fen)
        af += "".join(f",volume={10 ** (float(w[2] if len(w) > 2 else 0) / 20):.4f}:enable='between(t,{float(w[0]):.3f},{float(w[1]):.3f})'"
                      for w in fen) + f",volume=0:enable='not({dedans})'"
    af = af + "[s]" if garder else f"anullsrc=r=48000:cl=stereo,atrim=0:{dur:.3f}[s]"
    out = d / f"s{k:02d}.mp4"
    ff("-ss", f"{de:.3f}", "-t", f"{a - de:.3f}", "-i", src, "-filter_complex", vf + ";" + af, "-map", "[v]", "-map", "[s]",
       "-t", f"{dur:.3f}", "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-c:a", "pcm_s16le", str(out).replace(".mp4", ".mov"))
    return Path(str(out).replace(".mp4", ".mov")), dur


def couleur_ass(h):
    h = h.lstrip("#"); return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def ts(s):
    return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"


def ass(plan, debuts, d):
    da = plan.get("da", {}); st = da.get("st", {}); acc = da.get("accents", {})
    police = da.get("police", "Sora ExtraBold")
    blanc, contour = couleur_ass(st.get("couleur", "#FFFFFF")), couleur_ass(st.get("contour", "#000000"))
    tete = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
            "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: ST,{police},{int(st.get('taille', 88))},{blanc},{blanc},{contour},&H00000000&,0,0,0,0,100,100,0,0,1,4,0,5,60,60,0,1\n"
            f"Style: TI,{police},{int(da.get('titre', {}).get('taille', 104))},{blanc},{blanc},{contour},&H00000000&,0,0,0,0,100,100,0,0,1,3,0,5,60,60,0,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    pop = "\\fscx80\\fscy80\\t(0,130,\\fscx104\\fscy104)\\t(130,200,\\fscx100\\fscy100)"   # pop 130 ms, dépassement 4 %
    ev = []
    for p, t0 in zip(plan["plans"], debuts):
        for ti in p.get("titres", []):
            c = couleur_ass(acc.get(ti.get("accent"), st.get("couleur", "#FFFFFF")))
            y = int(H * float(ti.get("y", 0.18)))
            ev.append(f"Dialogue: 1,{ts(t0 + ti['de'])},{ts(t0 + ti['a'])},TI,,0,0,0,,"
                      f"{{\\an5\\pos(540,{y})\\1c{c}{pop}\\fad(0,90)}}{ti['texte']}")
    y_plein = int(H * float(st.get("y", 0.74)))
    def y_a(t):   # DA : sur la ligne de séparation pendant un écran partagé, à y (74 %) en plein cadre
        for p, t0, t1 in zip(plan["plans"], debuts, debuts[1:] + [1e9]):
            if t0 <= t < t1 and p.get("mise") == "split":
                return int(round(H * float(p.get("part_haut", 0.62)) / 2) * 2)
        return y_plein
    for s in plan.get("sous_titres", []):
        mots = s["texte"].split(); n = max(1, -(-len(mots) // 3)); pas = (s["a"] - s["de"]) / n
        surl = {}
        for expr, nom in (s.get("accent") or {}).items():
            for m in expr.split(): surl[m.lower()] = couleur_ass(acc.get(nom, "#FFFFFF"))
        actif = couleur_ass(acc[st["actif"]]) if st.get("actif") in acc else None
        for i in range(n):
            g = mots[i * 3:(i + 1) * 3]
            def ecrire(j_actif=None):
                return " ".join(f"{{\\1c{actif if j == j_actif else surl[m.lower()]}}}{m.upper()}{{\\1c{blanc}}}"
                                if j == j_actif or m.lower() in surl else m.upper() for j, m in enumerate(g))
            t0g = s["de"] + i * pas; pos = f"{{\\an5\\pos(540,{y_a(t0g)})}}"
            if not actif:
                ev.append(f"Dialogue: 0,{ts(t0g)},{ts(t0g + pas)},ST,,0,0,0,,{pos}{ecrire()}"); continue
            pm = pas / len(g)                                  # mot en cours coloré, temps du groupe partagé entre ses mots
            for j in range(len(g)):
                ev.append(f"Dialogue: 0,{ts(t0g + j * pm)},{ts(t0g + (j + 1) * pm)},ST,,0,0,0,,{pos}{ecrire(j)}")
    f = d / "habillage.ass"; f.write_text(tete + "\n".join(ev) + "\n"); return f


def main(chemin, sortie):
    plan = json.loads(Path(chemin).read_text())
    if not plan.get("plans"): arret("aucun plan")
    plan["plans"][-1]["a"] = float(plan["plans"][-1]["a"]) + float(plan.get("fin_seche", 0))
    with tempfile.TemporaryDirectory() as t:
        d = Path(t); segs, debuts, t0 = [], [], 0.0
        for k, p in enumerate(plan["plans"]):
            f, dur = segment(p, k, d, plan.get("da", {})); segs.append(f); debuts.append(t0); t0 += dur
        (d / "liste.txt").write_text("".join(f"file '{s}'\n" for s in segs))
        ff("-f", "concat", "-safe", "0", "-i", str(d / "liste.txt"), "-c", "copy", str(d / "brut.mov"))
        # voix-off posées à leur seconde exacte, puis sonie finale
        entrees, filtres, n = ["-i", str(d / "brut.mov")], [], 1
        for p, tp in zip(plan["plans"], debuts):
            for v in p.get("voix", []):
                if not Path(v["fichier"]).exists(): arret("voix introuvable")
                entrees += ["-i", v["fichier"]]
                ms = int(round((tp + float(v.get("de", 0))) * 1000))
                filtres.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[v{n}]"); n += 1
        mix = "".join(f"[v{i}]" for i in range(1, n))
        sonie = float(plan.get("sonie", -14))
        # passe 1 : mixage seul, mesuré ; passe 2 : correction linéaire sur la mesure (sonie exacte, pas d'à-peu-près)
        ff(*entrees, "-filter_complex", ";".join(filtres + [f"[0:a]{mix}amix=inputs={n}:normalize=0:duration=first[a]"]),
           "-map", "[a]", "-c:a", "pcm_s16le", str(d / "mix.wav"))
        r = subprocess.run(["ffmpeg", "-nostdin", "-i", str(d / "mix.wav"), "-af", f"loudnorm=I={sonie}:TP=-1.5:LRA=11:print_format=json",
                            "-f", "null", "-"], capture_output=True, text=True, timeout=600)
        try:
            me = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
            ln = (f"loudnorm=I={sonie}:TP=-1.5:LRA=11:measured_I={me['input_i']}:measured_TP={me['input_tp']}:"
                  f"measured_LRA={me['input_lra']}:measured_thresh={me['input_thresh']}:offset={me['target_offset']}:linear=true")
        except (ValueError, KeyError):
            ln = f"loudnorm=I={sonie}:TP=-1.5:LRA=11"
        entrees += ["-i", str(d / "mix.wav")]
        fa = f"[{n}:a]{ln},aresample=48000[a]"
        sub = ass(plan, debuts, d)
        vf = f"[0:v]ass={sub}:fontsdir={POLICES}[v]"
        ff(*entrees, "-filter_complex", vf + ";" + fa, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-profile:v", "high",
           "-pix_fmt", "yuv420p", "-r", str(IPS), "-crf", "18", "-preset", "medium", "-c:a", "aac", "-ar", "48000", "-b:a", "192k",
           "-movflags", "+faststart", str(sortie))
    print(f"monté : {sortie} ({t0:.2f} s, {len(segs)} plans)")


if __name__ == "__main__":
    if len(sys.argv) != 3: arret("usage : monter_plan.py plan.json sortie.mp4")
    main(sys.argv[1], sys.argv[2])
