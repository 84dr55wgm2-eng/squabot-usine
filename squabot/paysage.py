"""Vidéo longue en vrai 16:9 (06/12, créateur : « le clip montré dans la compilation ne doit pas être un Short ») et
miniature « 2026 » (« la miniature est nulle, on n'est pas en 2014 »).

histoire() : remonte UN Short en paysage à partir de ses clips 𝕏 d'origine. On garde la bande son du Short (voix,
musique, bruitages déjà calés) et son minutage plan par plan ; chaque plan reprend son clip d'origine, au même
moment, plein cadre 1920×1080. Sous-titres mot à mot en bas, titre du plan en haut, source du clip affichée.

miniature() : depuis le clip d'origine (jamais depuis un Short monté : nos sous-titres incrustés salissent le sujet),
la meilleure image, sujet découpé (rembg / BiRefNet, MIT), écrit en HTML puis capturé (méthode satori /
social-media-cover, voir docs/outils-illustration.md)."""
import base64, os, re, subprocess
from pathlib import Path
from PIL import Image, ImageFilter, ImageStat
from . import config

W, H, FPS = 1920, 1080, 30
POL = Path(__file__).parent / "polices"


def _ff(*a):
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *map(str, a)], check=True)


def duree(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except ValueError: return 0.0


def taille(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(f)], capture_output=True, text=True)
    try: w, h = r.stdout.strip().split(",")[:2]; return int(w), int(h)
    except ValueError: return 0, 0


def clip_de(url, cache):
    """Clip d'origine d'un post 𝕏 (téléchargé une fois)."""
    from . import x
    d = Path(cache) / ("x_" + url.rstrip("/").split("/")[-1].split("?")[0])
    m = sorted(d.glob("*.mp4")) if d.exists() else []
    if not m:
        try: m = [Path(f) for f in x.telecharger(url, d) if f.endswith(".mp4")]
        except SystemExit as e: print(" ", e, flush=True); return None
    return m[0] if m else None


def plans_minutes(v):
    """[(plan, début, fin)] : le minutage du Short (temps réels dans sa bande son) relié à ses plans."""
    mi, plans, fin = v.get("minutage") or [], v.get("plans") or [], float(v.get("duree") or 0)
    out = []
    for i, m in enumerate(mi):
        p = plans[i] if len(plans) == len(mi) else next((q for q in plans if (q.get("a") or "")[:40] == m[2]), {})
        out.append((p, float(m[0]), float(mi[i + 1][0]) if i + 1 < len(mi) else fin))
    return out


def _segment(src, debut, dur, ral, sortie):
    """Morceau de clip plein cadre 16:9 ; une source verticale est posée nette sur son propre fond flou."""
    sd = duree(src); ral = max(1.0, min(5.0, ral or 1.0))
    lire = dur / ral
    debut = max(0.0, min(debut, max(0.0, sd - lire)))
    if lire > sd: ral *= lire / max(0.5, sd); lire = sd
    w, h = taille(src)
    lent = f"setpts={ral:.3f}*PTS," if ral > 1.01 else ""
    if w and h and w / h >= 1.3:
        vf = f"[0:v]{lent}scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1,fps={FPS}[v]"
    else:
        vf = (f"[0:v]{lent}split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=40:2,"
              f"eq=brightness=-0.12:saturation=1.2[f];[b]scale=-2:{H}:flags=lanczos[n];[f][n]overlay=(W-w)/2:0,setsar=1,fps={FPS}[v]")
    _ff("-ss", f"{debut:.3f}", "-t", f"{lire + 0.1:.3f}", "-i", src, "-filter_complex",
        vf + f";[v]tpad=stop_mode=clone:stop_duration=2,trim=duration={dur:.3f},format=yuv420p[o]",
        "-map", "[o]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", sortie)


def _ass_temps(t):
    t = max(0, t); return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def _esc(s): return s.replace("{", "(").replace("}", ")").replace("\n", " ")


def sous_titres(mots, plans, sortie, numero=None, titre=None, fin=None):
    """ASS : sous-titres mot à mot (le mot dit en jaune), titre de plan en haut, carton de chapitre au début."""
    tete = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sous,Montserrat ExtraBold,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,3,2,80,80,70,1
Style: Titre,Montserrat ExtraBold,64,&H00000000,&H00000000,&H0000D7FF,&H0000D7FF,-1,0,0,0,100,100,1,0,3,14,0,8,80,80,60,1
Style: Chap,Montserrat ExtraBold,58,&H00FFFFFF,&H00FFFFFF,&H00000000,&HB4000000,-1,0,0,0,100,100,1,0,3,16,0,7,70,70,60,1
Style: Source,Montserrat ExtraBold,30,&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,-1,0,0,0,100,100,0,0,3,8,0,9,40,40,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    # mots → groupes de 3 au plus, coupés à la ponctuation ; le mot en cours de diction passe en jaune
    groupes, g = [], []
    for m in mots:
        g.append(m)
        if len(g) >= 3 or re.search(r"[.!?,:;…]$", m["w"]): groupes.append(g); g = []
    if g: groupes.append(g)
    for k, g in enumerate(groupes):
        suivant = groupes[k + 1][0]["s"] if k + 1 < len(groupes) else g[-1]["e"] + 0.4
        for j, m in enumerate(g):
            a = m["s"] if j else g[0]["s"]
            b = g[j + 1]["s"] if j + 1 < len(g) else min(suivant, g[-1]["e"] + 0.35)
            if b <= a: continue
            txt = " ".join(("{\\c&H0000E5FF&}" + _esc(x["w"].upper()) + "{\\c&H00FFFFFF&}") if i == j else _esc(x["w"].upper())
                           for i, x in enumerate(g))
            ev.append(f"Dialogue: 0,{_ass_temps(a)},{_ass_temps(b)},Sous,,0,0,0,,{txt}")
    for p, a, b in plans:
        if p.get("texte"):
            ev.append(f"Dialogue: 1,{_ass_temps(a)},{_ass_temps(min(b, a + 1.8))},Titre,,0,0,0,,{{\\fad(80,120)}}{_esc(p['texte'].upper())}")
        src = next((w["x"] for w in (p.get("visuels") or []) if w.get("x")), None)
        if src:
            pseudo = src.split("x.com/")[-1].split("/")[0]
            ev.append(f"Dialogue: 2,{_ass_temps(a)},{_ass_temps(b)},Source,,0,0,0,,𝕏 @{_esc(pseudo)}")
    if titre:
        ev.append(f"Dialogue: 3,{_ass_temps(0)},{_ass_temps(3.2)},Chap,,0,0,0,,{{\\fad(150,250)}}"
                  + (f"{{\\c&H0000E5FF&}}#{numero}{{\\c&H00FFFFFF&}}  " if numero else "") + _esc(titre))
    Path(sortie).write_text(tete + "\n".join(ev) + "\n")


def histoire(v, short_mp4, cache, sortie, numero=None, titre=None):
    """Un Short remonté en 16:9 depuis ses clips d'origine. Renvoie le chemin de la vidéo, ou None."""
    from . import voix
    travail = Path(sortie).with_suffix(""); travail.mkdir(parents=True, exist_ok=True)
    pm = plans_minutes(v)
    if not pm: print(f"  {v['id']} : pas de minutage", flush=True); return None
    morceaux, dernier, lu = [], None, {}
    for i, (p, a, b) in enumerate(pm):
        vis = next((w for w in (p.get("visuels") or []) if w.get("x")), None)
        if vis: dernier = vis
        elif dernier: vis = {**dernier, "debut": lu.get(dernier["x"], 0.0), "ralenti": 1}
        else: print(f"  {v['id']} plan {i} : pas de clip d'origine", flush=True); return None
        src = clip_de(vis["x"], cache)
        if not src: print(f"  {v['id']} : clip introuvable {vis['x']}", flush=True); return None
        deb = vis.get("debut")
        deb = float(deb) if isinstance(deb, (int, float)) else lu.get(vis["x"], 0.0)
        seg = travail / f"{i:02d}.mp4"
        _segment(src, deb, b - a, float(vis.get("ralenti") or 1), seg)
        lu[vis["x"]] = deb + (b - a) / max(1.0, float(vis.get("ralenti") or 1))
        morceaux.append(seg)
    liste = travail / "liste.txt"; liste.write_text("".join(f"file '{m.resolve()}'\n" for m in morceaux))
    image = travail / "image.mp4"
    _ff("-f", "concat", "-safe", "0", "-i", liste, "-c", "copy", image)
    wav = travail / "voix.wav"
    _ff("-i", short_mp4, "-vn", "-ac", "1", "-ar", "16000", wav)
    try: mots = voix.calage(wav, v.get("script") or "", langue=(config.compte(v["compte"]) or {}).get("langue", "fr"))
    except Exception as e: print("  calage :", e, flush=True); mots = []
    ass = travail / "sous.ass"
    sous_titres(mots, pm, ass, numero, titre)
    _ff("-i", image, "-i", short_mp4, "-filter_complex", f"[0:v]subtitles={ass}:fontsdir={POL}[v]", "-map", "[v]",
        "-map", "1:a", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-c:a", "aac", "-b:a", "192k", "-shortest",
        "-movflags", "+faststart", sortie)
    return Path(sortie)


# ------------------------------------------------------------------ miniature 2026

def _nettete(im):
    g = im.convert("L").resize((480, 270)).filter(ImageFilter.FIND_EDGES)
    return ImageStat.Stat(g).var[0]


def meilleure_image(src, debut, fin, travail, n=10, garder=3):
    """Les images les plus nettes d'un passage du clip d'origine (sans aucun texte à nous)."""
    travail = Path(travail); travail.mkdir(parents=True, exist_ok=True)
    out = []
    for k in range(n):
        t = debut + (fin - debut) * (k + 0.5) / n
        f = travail / f"img_{k:02d}.png"
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", str(f)])
        if f.exists():
            im = Image.open(f).convert("RGB")
            out.append((_nettete(im), f))
    return [f for _, f in sorted(out, reverse=True)[:garder]]


_SESSION = []


def detourer(f, sortie):
    from rembg import remove, new_session
    if not _SESSION: _SESSION.append(new_session("birefnet-general-lite"))
    o = remove(Image.open(f).convert("RGB"), session=_SESSION[0])
    a = o.getchannel("A"); bb = a.point(lambda x: 255 if x > 40 else 0).getbbox()
    if not bb: return None, 0
    part = sum(1 for x in a.resize((160, 90)).getdata() if x > 128) / (160 * 90)
    if bb[0] <= 2 or bb[2] >= o.width - 2: part = -part          # sujet coupé par un bord gauche/droit : écarté
    o.crop(bb).save(sortie)
    return Path(sortie), part


def _b64(f): return "data:image/png;base64," + base64.b64encode(Path(f).read_bytes()).decode()


def _police(nom): return "data:font/ttf;base64," + base64.b64encode((POL / nom).read_bytes()).decode()


def page(fond, sujet, haut, bas, accent="#FFD400", style="cote"):
    """Miniature en HTML : fond = la scène floutée/assombrie, sujet découpé en très grand avec contour et halo,
    2-3 mots énormes. style « cote » (texte à gauche) ou « derriere » (mot géant derrière le sujet)."""
    ombre = ("drop-shadow(5px 0 0 #fff) drop-shadow(-5px 0 0 #fff) drop-shadow(0 5px 0 #fff) drop-shadow(0 -5px 0 #fff)"
             f" drop-shadow(0 0 40px {accent}aa) drop-shadow(0 18px 30px #000c)")
    if style == "derriere":
        texte = f"""<div class="geant">{haut}</div>"""
        bas_html = f"""<div class="bande">{bas}</div>""" if bas else ""
        sujet_css = "left:50%;transform:translateX(-50%);height:104%;bottom:-2%"
    else:
        texte = f"""<div class="mots"><span>{haut}</span><span class="acc">{bas}</span></div>"""
        bas_html = ""
        sujet_css = "right:-2%;height:112%;bottom:-6%"
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{{font-family:M;src:url({_police('Montserrat-ExtraBold.ttf')})}}
@font-face{{font-family:I;src:url({_police('InterDisplay-Black.otf')})}}
html,body{{margin:0;width:1280px;height:720px;overflow:hidden;background:#000}}
.fond{{position:absolute;inset:-30px;background:url({_b64(fond)}) center/cover;filter:blur(10px) brightness(.5) saturate(1.5)}}
.halo{{position:absolute;inset:0;background:radial-gradient(circle at 68% 55%,{accent}55 0,transparent 55%),
 linear-gradient(90deg,#000c 0,#0006 45%,transparent 70%)}}
.sujet{{position:absolute;{sujet_css};filter:{ombre}}}
.mots{{position:absolute;left:46px;top:50%;transform:translateY(-50%) rotate(-3deg);width:640px;font-family:I;
 font-size:118px;line-height:.92;letter-spacing:-2px;color:#fff;text-transform:uppercase;
 text-shadow:0 6px 0 #000,0 0 30px #000a;-webkit-text-stroke:3px #000;paint-order:stroke fill}}
.mots span{{display:block}} .acc{{color:{accent}}}
.geant{{position:absolute;top:2%;left:0;right:0;text-align:center;font-family:I;font-size:250px;line-height:1;
 letter-spacing:-6px;color:{accent};text-transform:uppercase;text-shadow:0 10px 40px #000a}}
.bande{{position:absolute;left:50%;bottom:34px;transform:translateX(-50%) rotate(-2deg);background:#fff;color:#000;
 font-family:I;font-size:58px;padding:6px 26px;text-transform:uppercase;box-shadow:0 10px 30px #0009;white-space:nowrap}}
</style></head><body><div class="fond"></div><div class="halo"></div>{texte}
<img class="sujet" src="{_b64(sujet)}">{bas_html}</body></html>"""


def capturer(html, sortie):
    from playwright.sync_api import sync_playwright
    h = Path(sortie).with_suffix(".html"); h.write_text(html)
    with sync_playwright() as pw:
        b = pw.chromium.launch(**({"executable_path": os.environ["SQUABOT_CHROMIUM"]} if os.environ.get("SQUABOT_CHROMIUM") else {})); pg = b.new_page(viewport={"width": 1280, "height": 720})
        pg.goto(h.resolve().as_uri()); pg.wait_for_timeout(300)
        pg.screenshot(path=str(sortie), type="jpeg", quality=92); b.close()
    return Path(sortie)


def miniature(src, debut, fin, haut, bas, sortie, accent="#FFD400", style="cote"):
    """Miniature 1280×720 depuis le clip d'origine. Renvoie le chemin, ou None si aucun sujet net."""
    travail = Path(sortie).parent / (Path(sortie).stem + "_t")
    best = None
    for f in meilleure_image(src, debut, fin, travail):
        d, part = detourer(f, travail / (f.stem + "_sujet.png"))
        if d and 0.08 <= part <= 0.65:          # un vrai sujet : ni une miette, ni tout l'écran
            score = _nettete(Image.open(f)) * (1 - abs(part - 0.3))
            if not best or score > best[0]: best = (score, f, d)
    if not best: print("  miniature : aucun sujet net dans le clip", flush=True); return None
    return capturer(page(best[1], best[2], haut, bas, accent, style), sortie)
