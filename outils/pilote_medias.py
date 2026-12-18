"""Médias d'un pilote (15/12, PILOTE-1 v2 de Dot) : rassemble, sans compte ni cookie, ce qu'un montage hors fabrique
demande, et le rend en artefact de l'atelier (rien n'est publié, rien n'est écrit dans les dépôts).

  - posts TikTok / Instagram publics (veille sans compte : x.telecharger, page publique seulement) ;
  - clips Twitch officiels et passages de VOD Twitch ({"url", "de", "a"}, 240 s au plus ; 18/12) ;
  - recherches TikTok gratuites par mots (monid.tiktok_chercher) : la liste des résultats, et les N premières vidéos ;
  - voix de la chaîne, une prise par réplique (voix._synthese avec le réglage du compte : Gemini, secours seulement si
    SQUABOT_VOIX_SECOURS=1).

Entrées (variables d'environnement, JSON) : POSTS (liste d'URL), RECHERCHES (liste de mots), VOIX (liste {id, texte}),
COMPTE (fiche du compte pour la voix), N_PAR_RECHERCHE. Sortie : dossier pilote-sortie/ (+ bilan.json)."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import json, os, re, shutil, subprocess, tempfile
from pathlib import Path

SORTIE = Path(os.environ.get("PILOTE_SORTIE", "pilote-sortie"))
DUREE_MAX = 90.0          # un clip plus long n'est pas gardé (on n'en prend que 15 s au montage)


def _liste(nom):
    try: v = json.loads(os.environ.get(nom) or "[]")
    except json.JSONDecodeError: v = [s for s in (os.environ.get(nom) or "").split() if s]
    return v if isinstance(v, list) else []


def _duree(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True, timeout=60)
    try: return float(r.stdout.strip() or 0)
    except ValueError: return 0.0


TWITCH = re.compile(r"^https://(www\.|m\.|clips\.)?twitch\.tv/(videos/\d+|[\w-]+/clip/[\w-]+|[\w-]+)(\?.*)?$")


def _hms(t):
    """« 3:35:21 », « 215:21 » ou des secondes → secondes."""
    s = 0.0
    for part in str(t).split(":"): s = s * 60 + float(part)
    return s


def twitch(item, bilan):
    """18/12 (PILOTE-SA) : clip Twitch officiel, ou passage d'une VOD ({"url", "de", "a"} : jamais la VOD entière).
    Twitch n'est pas YouTube : yt-dlp est permis ici ; la vidéo vient de la chaîne du streamer lui-même."""
    url = item if isinstance(item, str) else str(item.get("url") or "")
    if not TWITCH.match(url): bilan.append({"url": url, "refus": "lien Twitch invalide"}); return
    vod = "/videos/" in url
    de, a = (_hms(item.get("de", 0)), _hms(item.get("a", 0))) if isinstance(item, dict) else (0.0, 0.0)
    if vod and not 0 < a - de <= 240:
        bilan.append({"url": url, "refus": "passage de VOD sans début/fin (240 s au plus)"}); return
    pid = re.sub(r"\W", "", url.split("?")[0].rstrip("/").split("/")[-1])[:60] + (f"-{int(de)}" if vod else "")
    d = Path(tempfile.mkdtemp())
    cmd = ["yt-dlp", "-q", "--no-warnings", "-f", "best[height<=1080]/best", "--merge-output-format", "mp4", "-o", str(d / "v.%(ext)s")]
    if vod: cmd += ["--download-sections", f"*{de:.0f}-{a:.0f}", "--force-keyframes-at-cuts"]
    r = subprocess.run(cmd + [url.split("?")[0]], capture_output=True, text=True, timeout=1200)
    mp4 = max(d.glob("v.*"), key=lambda f: f.stat().st_size, default=None)
    if mp4 is None:
        bilan.append({"url": url, "erreur": (r.stderr or "aucune vidéo").strip()[-200:]}); return
    duree = _duree(mp4)
    if duree > (260 if vod else DUREE_MAX):
        bilan.append({"url": url, "refus": f"trop long ({duree:.0f} s)"}); return
    cible = SORTIE / "clips" / f"{pid}.mp4"; cible.parent.mkdir(parents=True, exist_ok=True)
    if mp4.suffix == ".mp4": shutil.copy(mp4, cible)
    else: subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(mp4), "-c", "copy", str(cible)], check=True, timeout=600)
    bilan.append({"url": url, "fichier": str(cible.relative_to(SORTIE)), "duree": round(duree, 2), **({"de": de, "a": a} if vod else {})})
    print(f"  clip Twitch {pid} : {duree:.1f} s", flush=True)


def telecharger(url, bilan):
    from squabot import x
    if isinstance(url, dict) or "twitch.tv/" in str(url): return twitch(url, bilan)
    if not re.search(r"//(www\.|m\.|vm\.|mobile\.)?(tiktok|instagram|x|twitter)\.com/", url):
        bilan.append({"url": url, "refus": "seuls TikTok, Instagram et 𝕏 (veille sans compte)"}); return
    pid = url.rstrip("/").split("/")[-1].split("?")[0]
    d = Path(tempfile.mkdtemp())
    try: x.telecharger(url, d)
    except Exception as e:
        bilan.append({"url": url, "erreur": str(e)[:200]}); return
    mp4 = max(d.glob("*.mp4"), key=lambda f: f.stat().st_size, default=None)
    if mp4 is None:
        bilan.append({"url": url, "erreur": "aucune vidéo"}); return
    duree = _duree(mp4)
    if duree > DUREE_MAX:
        bilan.append({"url": url, "refus": f"trop long ({duree:.0f} s)"}); return
    cible = SORTIE / "clips" / f"{pid}.mp4"; cible.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(mp4, cible)
    bilan.append({"url": url, "fichier": str(cible.relative_to(SORTIE)), "duree": round(duree, 2)})
    print(f"  clip {pid} : {duree:.1f} s", flush=True)


def voix_plausible(texte, duree):
    """15/12 (Hull v03 : 5 mots → 19,9 s) : une voix de plus de 0,75 s par mot + 2 s est cassée (silence, bégaiement)."""
    mots = max(1, len(re.findall(r"[\w'’-]+", texte)))
    return 0.15 * mots < float(duree) <= 0.75 * mots + 2.0


def voix(lignes, compte, bilan):
    import yaml
    from squabot import config, voix as v
    fiche = yaml.safe_load((config.RACINE / "comptes" / f"{compte}.yaml").read_text()) or {}
    reglage = fiche.get("voix") or {}
    v.MODELE_PRO["nom"] = reglage.get("modele_gemini")   # 15/12 (Dot, VOIX-HULL) : même modèle de chaîne que la fabrique
    d = SORTIE / "voix"; d.mkdir(parents=True, exist_ok=True)
    for l in lignes:
        i, texte = str(l.get("id", "")), str(l.get("texte", "")).strip()
        if not re.fullmatch(r"[a-z0-9-]+", i) or not texte: continue
        f = d / f"{i}.wav"
        try:
            for essai in range(3):
                os.environ["SQUABOT_VOX_GRAINE"] = str(100 * essai)
                duree, moteur = v._synthese(texte, f, reglage)
                if voix_plausible(texte, duree): break
            else:
                raise RuntimeError(f"voix cassée : {float(duree):.1f} s pour {len(texte.split())} mots")
            bilan.append({"id": i, "texte": texte, "moteur": moteur, "duree": round(float(duree), 2)})
            print(f"  voix {i} ({moteur}) : {float(duree):.2f} s", flush=True)
        except Exception as e:
            bilan.append({"id": i, "erreur": str(e)[:200]})


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    bilan = {"posts": [], "recherches": [], "voix": []}
    for url in _liste("POSTS"): telecharger(url if isinstance(url, dict) else str(url), bilan["posts"])
    n = int(os.environ.get("N_PAR_RECHERCHE") or 3)
    if os.environ.get("MONID_API_KEY"):
        from squabot import monid
        for q in _liste("RECHERCHES"):
            try: trouves = monid.tiktok_chercher(str(q), 10)
            except Exception as e:
                bilan["recherches"].append({"q": q, "erreur": str(e)[:200]}); continue
            bilan["recherches"].append({"q": q, "resultats": [{k: p.get(k) for k in ("url", "compte", "date", "texte", "vues")}
                                                              for p in trouves]})
            for p in trouves[:n]: telecharger(p["url"], bilan["posts"])
    lignes = _liste("VOIX")
    if lignes: voix(lignes, os.environ.get("COMPTE") or "story2fou", bilan["voix"])
    (SORTIE / "bilan.json").write_text(json.dumps(bilan, ensure_ascii=False, indent=1))
    print(json.dumps({k: len(v) for k, v in bilan.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
