"""07/12 (créateur : « reste à l'affût des nouveautés qui concernent les outils qu'on utilise pour qu'on soit pas à la
ramasse ») : chaque jour,
1. nouveaux modèles ouverts à nos clés Google (comparaison avec data/analyse/modeles_google.json) ;
2. posts des comptes d'astuces et d'annonces IA (sources/x.yaml → veille_outils), triés par Gemini : ne reste que ce qui
   touche NOS outils (Gemini, Lyria, Veo, TTS, NotebookLM, Kaggle, GitHub Actions, YouTube, TikTok, gallery-dl, yt-dlp,
   ffmpeg, HyperFrames…) ou nos quotas gratuits.
→ data/analyse/veille_outils.md (le plus récent en haut) ; Claude le lit à chaque reprise de travail."""
import datetime, json, os, urllib.request

from . import config

OUTILS = ("Gemini (API, modèles 4 Carbon/Neon/Hydrogen, TTS, Live), Lyria, Veo, Imagen/Nano Banana, NotebookLM, AI Studio, "
          "Google AI Pro (crédits, Colab, Drive), Kaggle (GPU/TPU gratuits), GitHub Actions, YouTube API / Shorts, TikTok, "
          "gallery-dl, yt-dlp, ffmpeg, HyperFrames, Remotion, OpenRouter / Groq / Cerebras / Mistral / NVIDIA (offres "
          "gratuites), Cloudflare Workers AI, modèles de voix (VoxCPM, Kokoro), génération d'images/vidéos gratuites")


def modeles(cle):
    noms, page = [], ""
    while True:
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000&pageToken={page}",
                                     headers={"x-goog-api-key": cle})
        d = json.load(urllib.request.urlopen(req, timeout=60))
        noms += [m["name"][7:] for m in d.get("models", [])]; page = d.get("nextPageToken")
        if not page: return sorted(noms)


def nouveaux_modeles():
    f = config.RACINE / "data" / "analyse" / "modeles_google.json"
    avant = json.loads(f.read_text()) if f.exists() else {}
    neufs = {}
    for nom in ("GEMINI_API_KEY", "GEMINI_CLE_PRO"):
        cle = (os.environ.get(nom) or "").strip()
        if not cle: continue
        try: l = modeles(cle)
        except Exception as e: print(f"  modèles {nom} : {e}"); continue
        if nom in avant: neufs[nom] = sorted(set(l) - set(avant[nom])), sorted(set(avant[nom]) - set(l))
        avant[nom] = l
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(avant, indent=1))
    return neufs


def posts_du_jour(jours=2):
    seuil = (datetime.date.today() - datetime.timedelta(days=jours)).isoformat()
    vus = {}
    for f in sorted((config.RACINE / "data" / "x").glob("20*.json"))[-jours - 1:]:
        try: l = json.loads(f.read_text())
        except Exception: continue
        for p in l:
            if p.get("theme") == "veille_outils" and str(p.get("date", ""))[:10] >= seuil: vus[p["id"]] = p
    return sorted(vus.values(), key=lambda p: -(p.get("likes") or 0))[:60]


def trier(posts):
    if not posts: return []
    from . import llm
    lot = "\n".join(f"[{i}] @{p.get('compte')} ({p.get('likes')} j'aime) : {(p.get('texte') or '')[:500]}" for i, p in enumerate(posts))
    q = ("Tu fais la veille technique d'une usine à Shorts YouTube automatique et GRATUITE (seules dépenses : abonnements "
         f"Claude et Google AI Pro). Nos outils : {OUTILS}.\nParmi ces posts, garde UNIQUEMENT ceux qui annoncent une "
         "nouveauté concrète utilisable par nos outils (nouveau modèle, quota gratuit, prix, fonction d'API, outil libre "
         "qui remplace un service payant, astuce de montage/rétention vérifiable). Ignore le marketing et les généralités.\n"
         'JSON : {"utiles": [{"i": n, "quoi": "la nouveauté en une phrase en français", "pour_nous": "ce qu\'on en ferait", '
         '"urgence": "haute|moyenne|basse"}]}\n\n' + lot)
    try:
        texte, _ = llm.demander([{"role": "user", "content": q}], json_attendu=True, temperature=0.2, leger=False)
        d = llm.extraire_json(texte)
        return [dict(x, url=posts[int(x["i"])]["url"]) for x in d.get("utiles", []) if 0 <= int(x.get("i", -1)) < len(posts)]
    except Exception as e:
        print("  tri impossible :", e); return []


def tourner():
    jour = datetime.date.today().isoformat()
    neufs = nouveaux_modeles()
    utiles = trier(posts_du_jour())
    lignes = [f"## {jour}"]
    for nom, (plus, moins) in neufs.items():
        if plus: lignes.append(f"- **Nouveaux modèles Google ({nom})** : {', '.join(plus)}")
        if moins: lignes.append(f"- Modèles retirés ({nom}) : {', '.join(moins)}")
    for x in sorted(utiles, key=lambda x: ("haute", "moyenne", "basse").index(x.get("urgence", "basse")) if x.get("urgence") in ("haute", "moyenne", "basse") else 3):
        lignes.append(f"- [{x.get('urgence')}] {x.get('quoi')} → {x.get('pour_nous')} ({x['url']})")
    if len(lignes) == 1: lignes.append("- rien de nouveau")
    f = config.RACINE / "data" / "analyse" / "veille_outils.md"
    ancien = f.read_text() if f.exists() else "# Veille des outils (le plus récent en haut)\n"
    tete, _, reste = ancien.partition("\n")
    f.write_text(tete + "\n\n" + "\n".join(lignes) + "\n" + reste)
    for l in lignes[1:]: print("::notice title=Veille outils::" + l[:900])
