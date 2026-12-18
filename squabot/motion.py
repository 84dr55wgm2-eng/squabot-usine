"""Motion design 2026 (08/12, créateur : « globe, animation de données, titres, tout ») : un plan « motion » du script
devient une séquence verticale 1080×1920 rendue par HyperFrames (GSAP + d3, tout en local, rien d'envoyé dehors).

Plan : {"type": "motion", "a": "...", "motion": {"modele": <nom>, ...paramètres}}
  globe   : {"pays": "France", "puis": "Brazil", "titre": "PARIS → RIO"}            (noms anglais de l'atlas)
  barres  : {"titre": "...", "valeurs": [["Godts", 11], ["Doué", 7]], "unite": "buts"}
  compteur: {"valeur": 120, "avant": "", "apres": " M€", "titre": "..."}
  titre   : {"texte": "IL L'A FAIT", "sous": "à 21 ans"}
  versus  : {"gauche": "PSG", "droite": "OM", "g": 3, "d": 0, "titre": "..."}
Les blocs du catalogue HyperFrames (world-map, count-up, caption-kinetic-slam…) ont servi de modèle ; ces gabarits sont
réécrits en vertical et paramétrables. Couleurs par chaîne : compte["couleur"] (défaut jaune).
"""
import html, json, shutil, subprocess
from pathlib import Path

W, H = 1080, 1920
MODELES = ("globe", "barres", "compteur", "titre", "versus")


def _e(s): return html.escape("" if s is None else str(s))


def _page(corps, script, duree, fond="#0b1020", couleur="#ffd60a", libs=("gsap.min.js",), *, charte=None):
    js = "".join(f'<script src="{l}"></script>' for l in libs)
    extra, c = "", {}
    if charte:
        from .effets_2027 import contraste
        couleur, fond = charte["accent"], charte["encre"]
        c = {k:charte[k] for k in ("clair", "accent", "encre", "bandeau")}
        c["suraccent"] = max((c["clair"], c["encre"]), key=lambda x: contraste(couleur, x))
        data = html.escape(json.dumps({**c, "police_titre":charte["police_titre"], "police_texte":charte["police_texte"]}),quote=True)
        extra = '@font-face{font-family:X;src:url(police-texte.otf);font-weight:100 1000}' + (
            ':root{' + ''.join(f'--{k}:{v};' for k,v in c.items()) + '}'
            '.titre,#tx,.sc,#vs,#n{font-family:T,sans-serif;font-weight:900}')
    else:
        data = ""
    return f"""<!doctype html><html><head><meta charset="UTF-8">{js}<style>
@font-face{{font-family:T;src:url(police.otf){";font-weight:100 1000" if charte else ""}}}{extra}
*{{margin:0;padding:0;box-sizing:border-box}} html,body{{width:{W}px;height:{H}px;overflow:hidden;background:{fond};font-family:{"X" if charte else "T"},sans-serif;color:var(--clair,#fff)}}
.c{{color:{couleur}}} .titre{{position:absolute;left:60px;right:60px;top:170px;font-size:92px;line-height:1.02;text-align:center;text-transform:uppercase;letter-spacing:-.01em}}
#grain{{position:absolute;inset:0;opacity:.07;background-image:repeating-radial-gradient(circle at 17% 32%,var(--clair,#fff) 0 1px,transparent 1px 3px);mix-blend-mode:overlay}}
</style></head><body><div id="root" data-charte="{data}" data-composition-id="motion" data-width="{W}" data-height="{H}" data-start="0" data-duration="{duree:.2f}">
<div class="clip" data-start="0" data-duration="{duree:.2f}" data-track-index="0" style="position:absolute;inset:0">{corps}<div id="grain"></div></div></div>
<script>window.__timelines=window.__timelines||{{}};var D={duree:.2f},C="{couleur}";var tl=gsap.timeline({{paused:true}}), P={json.dumps(c)};
{script}
tl.to("#root",{{scale:1.06,duration:D,ease:"none"}},0);window.__timelines["motion"]=tl;</script></body></html>"""


def globe(m, duree, couleur):
    corps = f'<svg id="g" width="{W}" height="{H}"></svg><div class="titre" id="t">{_e(m.get("titre"))}</div>'
    script = f"""var A={json.dumps(m.get("pays") or "France")},B={json.dumps(m.get("puis") or "")};
var svg=d3.select("#g"),proj=d3.geoOrthographic().scale(470).translate([{W/2},{H/2+120}]).clipAngle(90),path=d3.geoPath(proj);
var monde=topojson.feature(ATLAS,ATLAS.objects.countries).features;
svg.append("circle").attr("cx",{W/2}).attr("cy",{H/2+120}).attr("r",470).attr("fill",P.encre||"#0f2a4a");
svg.append("path").datum(d3.geoGraticule10()).attr("fill","none").attr("stroke",P.clair?P.clair+"18":"#ffffff18").attr("d",path);
var pays=svg.selectAll("path.p").data(monde).enter().append("path").attr("class","p").attr("stroke",P.encre||"#0b1020").attr("stroke-width",1)
 .attr("fill",function(d){{return d.properties.name===A||d.properties.name===B?C:(P.encre?d3.interpolateRgb(P.encre,P.clair)(.28):"#2f5d8a")}});
function cible(n){{var f=monde.find(function(d){{return d.properties.name===n}});return f?d3.geoCentroid(f):[0,20]}}
var a=cible(A),b=B?cible(B):a,etat={{k:0}};
function dessine(){{var t=etat.k,lon=t<.5?a[0]:a[0]+(b[0]-a[0])*(t-.5)*2,lat=t<.5?a[1]:a[1]+(b[1]-a[1])*(t-.5)*2;
 proj.rotate([-lon+(1-Math.min(1,t*2))*160,-lat]);svg.selectAll("path").attr("d",path)}}
dessine();tl.to(etat,{{k:1,duration:D*.85,ease:"power2.inOut",onUpdate:dessine}},0);
tl.from("#t",{{y:-80,opacity:0,duration:.5,ease:"back.out(2)"}},.2);"""
    return corps, script, ("gsap.min.js", "d3.min.js", "topojson-client.min.js", "atlas.js")


def barres(m, duree, couleur):
    vals = (m.get("valeurs") or [["A", 1]])[:6]; mx = max(float(v) for _, v in vals) or 1
    lignes = "".join(f'<div class="l"><div class="n">{_e(n)}</div><div class="b" style="--w:{float(v)/mx*100:.1f}%"><span data-v="{float(v)}">0</span></div></div>'
                     for n, v in vals)
    corps = f'''<style>#bs{{position:absolute;left:70px;right:70px;top:520px;display:flex;flex-direction:column;gap:46px}}
.n{{font-size:56px;margin-bottom:12px}} .b{{height:110px;width:0;background:{couleur};border-radius:18px;display:flex;align-items:center;justify-content:flex-end;padding-right:26px}}
.b span{{font-size:64px;color:var(--suraccent,#0b1020)}}</style><div class="titre">{_e(m.get("titre"))}</div><div id="bs">{lignes}</div>
<div style="position:absolute;bottom:260px;width:100%;text-align:center;font-size:52px;opacity:.8">{_e(m.get("unite"))}</div>'''
    script = """tl.from(".titre",{y:-60,opacity:0,duration:.45,ease:"back.out(2)"},.1);
document.querySelectorAll(".b").forEach(function(b,i){var s=b.querySelector("span"),o={v:0},v=+s.dataset.v;
 tl.to(b,{width:getComputedStyle(b).getPropertyValue("--w"),duration:.9,ease:"power3.out"},.4+i*.18);
 tl.to(o,{v:v,duration:.9,ease:"power3.out",onUpdate:function(){s.textContent=(v%1?o.v.toFixed(1):Math.round(o.v))}},.4+i*.18);});"""
    return corps, script, ("gsap.min.js",)


def compteur(m, duree, couleur):
    corps = f'''<div class="titre">{_e(m.get("titre"))}</div><div id="n" style="position:absolute;top:760px;width:100%;text-align:center;font-size:260px;line-height:1" class="c">
{_e(m.get("avant"))}<span id="v">0</span>{_e(m.get("apres"))}</div>'''
    script = f"""var o={{v:0}},V={float(m.get("valeur") or 0)};tl.from(".titre",{{y:-60,opacity:0,duration:.45}},.1);
tl.from("#n",{{scale:.4,opacity:0,duration:.5,ease:"back.out(2.5)"}},.2);
tl.to(o,{{v:V,duration:Math.min(2,D*.6),ease:"power2.out",onUpdate:function(){{document.getElementById("v").textContent=(V%1?o.v.toFixed(1):Math.round(o.v).toLocaleString("fr-FR"))}}}},.25);
tl.to("#n",{{x:8,yoyo:true,repeat:5,duration:.04}},Math.min(2,D*.6)+.25);"""
    return corps, script, ("gsap.min.js",)


def titre(m, duree, couleur):
    mots = "".join(f'<span class="m">{_e(w)}</span> ' for w in str(m.get("texte") or "").split())
    corps = f'''<style>#tx{{position:absolute;left:50px;right:50px;top:640px;font-size:150px;line-height:.98;text-align:center;text-transform:uppercase}}
.m{{display:inline-block}} .m:nth-child(even){{color:{couleur}}} #s{{position:absolute;top:1240px;width:100%;text-align:center;font-size:62px;opacity:.85}}</style>
<div id="tx">{mots}</div><div id="s">{_e(m.get("sous"))}</div>'''
    script = """tl.from(".m",{scale:3,opacity:0,rotation:function(i){return i%2?-8:8},duration:.32,ease:"power4.out",stagger:.14},.05);
tl.from("#s",{y:60,opacity:0,duration:.4},.5);tl.to("#tx",{x:10,yoyo:true,repeat:3,duration:.035},.35);"""
    return corps, script, ("gsap.min.js",)


def versus(m, duree, couleur):
    corps = f'''<style>.cote{{position:absolute;top:0;bottom:0;width:50%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:40px}}
#g{{left:0;background:var(--encre,#13233f)}} #d{{right:0;background:{couleur};color:var(--suraccent,#0b1020)}} .eq{{font-size:96px;text-transform:uppercase}} .sc{{font-size:300px;line-height:1}}
#vs{{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:200px;height:200px;border-radius:50%;background:var(--clair,#fff);color:var(--encre,#0b1020);font-size:90px;display:flex;align-items:center;justify-content:center}}</style>
<div class="cote" id="g"><div class="eq">{_e(m.get("gauche"))}</div><div class="sc">{_e(m.get("g", ""))}</div></div>
<div class="cote" id="d"><div class="eq">{_e(m.get("droite"))}</div><div class="sc">{_e(m.get("d", ""))}</div></div><div id="vs">VS</div>
<div class="titre" style="top:120px">{_e(m.get("titre"))}</div>'''
    script = """tl.from("#g",{x:-600,duration:.45,ease:"power4.out"},0);tl.from("#d",{x:600,duration:.45,ease:"power4.out"},0);
tl.from("#vs",{scale:0,rotation:-180,duration:.4,ease:"back.out(3)"},.4);tl.from(".sc",{scale:2.5,opacity:0,duration:.35,stagger:.15},.7);"""
    return corps, script, ("gsap.min.js",)


def manque(m):
    """10/12 : ce qui manque à un plan motion pour être montrable ('' si complet). Une IA d'écriture qui se trompe de nom
    de paramètre donnait un plan vide (« A 1 », un VS sans équipes) : ce plan n'est plus rendu, il retombe sur son clip."""
    m = m or {}; nom = m.get("modele")
    def nombre(x):
        try: float(x); return True
        except (TypeError, ValueError): return False
    if nom == "barres":
        v = m.get("valeurs")
        ok = isinstance(v, list) and len(v) >= 2 and all(isinstance(x, (list, tuple)) and len(x) == 2 and str(x[0]).strip() and nombre(x[1]) for x in v)
        return "" if ok else "barres sans « valeurs » [[nom, nombre], …] (2 au moins)"
    if nom == "compteur": return "" if nombre(m.get("valeur")) else "compteur sans « valeur » chiffrée"
    if nom == "titre": return "" if str(m.get("texte") or "").strip() else "titre sans « texte »"
    if nom == "versus": return "" if str(m.get("gauche") or "").strip() and str(m.get("droite") or "").strip() else "versus sans « gauche » et « droite »"
    if nom == "globe": return "" if str(m.get("pays") or "").strip() else "globe sans « pays »"
    from . import motion3d
    if nom in motion3d.MODELES: return motion3d.manque(m)
    if nom and nom not in MODELES:          # effet appris (habillage/effets/<nom>.json) : chacun de ses textes est écrit
        from . import atelier_effets as ae
        f = ae.EFFETS / f"{nom}.json"
        try: g = json.loads(f.read_text()) if f.exists() else None
        except Exception: g = None
        if g and g.get("calque") and (erreur := ae.manque_calque(nom, m)): return erreur
        vides = [k for k in ae.textes(g) if not str(m.get(k) or "").strip()] if g else []
        if vides: return f"effet « {nom} » sans " + ", ".join(f"« {k} »" for k in vides)
    return ""


def presque_noir(mp4, seuil=0.9):
    """Même mesure que le contrôle (pixels gris < 22) sur 3 images : vrai si l'une d'elles est noire à plus de `seuil`."""
    import numpy as np
    try: d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                                  capture_output=True, text=True).stdout.strip() or 0)
    except Exception: d = 0
    for t in (0.3, max(0.3, d / 2), max(0.3, d - 0.3)):
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1", "-vf", "scale=108:192",
                            "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
        if len(r.stdout) == 108 * 192 and float((np.frombuffer(r.stdout, np.uint8) < 22).mean()) > seuil: return True
    return False


def _pas_noir(mo, nom):
    """13/12 (leçon motion-jamais-sur-noir : la chaîne foot « missile de Matić » jeté pour « écran noir » — titre néon de Gemini
    rendu seul sur fond #050505 pendant 3,5 s d'accroche) : un plan animé presque noir n'est jamais monté ; le plan retombe
    sur son clip."""
    if mo and presque_noir(mo):
        print(f"  plan motion « {nom} » presque noir : non monté, le plan garde son clip", flush=True)
        Path(mo).unlink(missing_ok=True); return None
    return mo


def rendre(m, duree, sortie, couleur="#ffd60a", fond="#0b1020", image=None, sujet="", theme="", sport_defaut="", polices=None, *, charte=None):
    """Rend le plan motion en mp4 vertical. → chemin, ou None si l'outil manque (le plan retombe sur son clip/image)."""
    nom = (m or {}).get("modele")
    if str(nom or "").startswith("caption-"):
        # leçon motion-jamais-sur-noir : un effet « caption-* » est un style de sous-titre ; rendu seul il fait un écran noir
        # et répète en double les mots que nos sous-titres affichent déjà (texte sur texte) → le plan garde son clip
        print(f"  effet de sous-titre « {nom} » : pas de plan à part, le plan garde son clip", flush=True); return None
    from .habillage_html import outil, ICI
    outils = outil()
    if outils is None: return None
    if manque(m):
        print("  plan motion incomplet, non rendu :", manque(m), flush=True); return None
    if charte:
        couleur, fond = charte["accent"], charte["encre"]
        polices = {"texte":charte["police_texte"], "titre":charte["police_titre"]}
    # 10/12 : la version en volume d'abord (verre, chrome, relief) ; si elle ne sort pas, la version à plat prend le relais
    from . import motion3d
    m3 = motion3d.vers_3d(m, Path(sortie).stem)
    if m3 and not motion3d.manque(m3):
        mo = _pas_noir(motion3d.rendre(m3, duree, sortie, couleur, fond if fond != "#0b1020" else "#0b0b10", image, sujet=sujet,
                                       theme=theme, sport_defaut=sport_defaut, **({"charte":charte} if charte else {})), m3.get("modele"))
        if mo: return mo
        if nom in motion3d.MODELES: return None
    if nom not in MODELES:                  # effet appris par l'atelier (habillage/effets/<nom>.json)
        from . import atelier_effets as ae
        f = ae.EFFETS / f"{nom}.json"
        if not f.exists(): return None
        params = {k: v for k, v in m.items() if k != "modele"}
        return _pas_noir(ae.rendre(json.loads(f.read_text()), params, duree, sortie, couleur,
                                   image=image, fond=fond, polices=polices), nom)
    projet = Path(sortie).resolve().parent / f"motion_{Path(sortie).stem}"; shutil.rmtree(projet, ignore_errors=True); projet.mkdir(parents=True)
    corps, script, libs = globals()[nom](m, duree, couleur)
    nm = outils / "node_modules"
    for l, src in (("gsap.min.js", nm / "gsap/dist/gsap.min.js"), ("d3.min.js", nm / "d3/dist/d3.min.js"),
                   ("topojson-client.min.js", nm / "topojson-client/dist/topojson-client.min.js")):
        if l in libs: shutil.copy(src, projet / l)
    if "atlas.js" in libs: (projet / "atlas.js").write_text("var ATLAS=" + (nm / "world-atlas/countries-110m.json").read_text() + ";")
    police = next(iter(sorted((ICI / "polices").glob("InterDisplay-Black.otf"))), None) or next(iter(sorted((ICI / "polices").glob("*.ttf"))))
    if charte:
        police = ICI / "polices" / charte["police_titre"]
        shutil.copy(ICI / "polices" / charte["police_texte"], projet / "police-texte.otf")
    shutil.copy(police, projet / "police.otf")
    (projet / "index.html").write_text(_page(corps, script, duree, fond, couleur, libs, charte=charte))
    r = subprocess.run([str(nm / ".bin/hyperframes"), "render", str(projet), "-o", str(Path(sortie).resolve()), "-f", "30", "--quiet"],
                       capture_output=True, text=True, cwd=outils)
    if r.returncode != 0 or not Path(sortie).exists():
        print("  motion non rendu :", ((r.stdout or "") + (r.stderr or ""))[-300:], flush=True); return None
    return _pas_noir(Path(sortie), nom)
