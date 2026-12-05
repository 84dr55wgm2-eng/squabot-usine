"""Rédacteur automatique sans Claude : remplit les créneaux vides de chaque chaîne (3 vidéos/jour/chaîne) avec des IA
gratuites (voir llm.py). Tourne toutes les heures dans GitHub Actions.

    python -m squabot rediger [--jours 3] [--max 3]     # max = vidéos écrites par chaîne et par passage

Trois façons d'écrire, choisies selon le thème de la chaîne :
- « clip »  : un post vidéo (𝕏 ou Reddit) déjà regardé (planche + paroles), raconté plan par plan (Glitch2fou) ;
- « compil » : 3 à 5 clips viraux commentés par notre voix (WTF Club : contenu viral transformé, règle du créateur) ;
- « actu »  : un sujet chaud vérifié dans 2 articles lus, illustré de vraies photos libres (Story2fou)."""
import base64, datetime as dt, html, json, re, urllib.parse, urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo
from . import config, qualite
from .llm import demander, extraire_json

PARIS = ZoneInfo("Europe/Paris")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}


# ---------------------------------------------------------------- calendrier

def videos():
    out = []
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json")):
        try: out.append(json.loads(f.read_text()))
        except Exception: pass
    return out


def creneaux_libres(cid, compte, vids, jours=3, delai_h=1.5):
    """Créneaux (heure de Paris) sans vidéo dans les `jours` prochains jours ; les plus proches d'abord."""
    maintenant = dt.datetime.now(PARIS)
    # 04/12 (créateur : « on ne s'arrête jamais sur un blocage ») : un créneau n'est pris que par une vidéo prête/envoyée,
    # ou par une vidéo encore en route s'il reste plus de 8 h ; sinon (bloquée « à fabriquer », « à vérifier »…) on écrit
    # une remplaçante.
    proche = (maintenant + dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")
    pris = {v.get("date_prevue") for v in vids if v.get("compte") == cid and (
            v.get("statut") in ("prete", "envoyee", "publie", "a_valider")
            or (v.get("statut") not in ("rejete", "perimee") and str(v.get("date_prevue", "")) > proche))}
    out = []
    for j in range(jours + 1):
        jour = (maintenant + dt.timedelta(days=j)).date()
        n = int((compte.get("rythme") or {}).get("tous_les_n_jours") or 1)
        if jour.toordinal() % n: continue          # chaîne au ralenti : un jour sur n
        for h in (compte.get("rythme") or {}).get("creneaux") or ["08:30", "12:30", "19:00"]:
            t = dt.datetime.combine(jour, dt.time.fromisoformat(h), PARIS)
            k = t.strftime("%Y-%m-%d %H:%M")
            if t > maintenant + dt.timedelta(hours=delai_h) and k not in pris: out.append(k)
    return out


def deja_utilises(vids):
    u = set()
    for v in vids:
        for s in v.get("sources") or []: u.add(_cle(s))
        for p in v.get("plans") or []:
            for w in p.get("visuels") or []:
                if w.get("x"): u.add(_cle(w["x"]))
    return u


def _cle(url):
    url = str(url).split("?")[0].rstrip("/")
    m = re.search(r"/status/(\d+)", url) or re.search(r"/comments/([a-z0-9]+)", url)
    return m.group(1) if m else url.lower()


# ---------------------------------------------------------------- matière

def _vu(url):
    tid = url.rstrip("/").split("/")[-1].split("?")[0]
    f = config.RACINE / "data" / "x" / "vus" / tid / "vu.json"
    return (json.loads(f.read_text()), f.parent) if f.exists() else (None, f.parent)


def clips_disponibles(cid, theme, utilises, regarder_reddit=4):
    """Posts vidéo déjà regardés pour cette chaîne (𝕏 puis Reddit), pas encore utilisés, du plus viral au moins viral."""
    out = []
    cand = sorted((config.RACINE / "data" / "x" / "candidats").glob("*.json"))
    vus_ids = set()
    for f in reversed(cand[-3:]):
        for p in json.loads(f.read_text()).get(cid, []):
            if p["id"] in vus_ids or _cle(p["url"]) in utilises: continue
            vu, d = _vu(p["url"])
            if not vu or not any(m.get("type") == "video" for m in vu.get("medias", [])): continue
            vus_ids.add(p["id"]); out.append({"url": p["url"], "vu": vu, "dossier": d, "vues": p.get("vues") or 0,
                                              "texte": p.get("texte") or "", "auteur": p.get("compte")})
    # Reddit : les posts vidéo de la veille du thème (on en regarde quelques-uns de plus à chaque passage)
    veille = sorted((config.RACINE / "data" / "veille").glob(f"*/{cid}.json"))
    if veille:
        from .x import regarder
        n = 0
        for c in json.loads(veille[-1].read_text()).get("candidats", []):
            lien = c.get("lien") or ""
            if "reddit.com" not in lien or _cle(lien) in utilises: continue
            vu, d = _vu(lien)
            if vu is None and n < regarder_reddit:
                n += 1
                try: vu = regarder(lien); d = _vu(lien)[1]
                except Exception as e: print("  reddit illisible :", lien[:80], e, flush=True); continue
            if vu and any(m.get("type") == "video" for m in vu.get("medias", [])):
                out.append({"url": lien, "vu": vu, "dossier": d, "vues": int(c.get("score") or 0) * 1000,
                            "texte": c.get("titre") or "", "auteur": "reddit"})
    exclus = theme.get("exclure") or []
    if exclus:
        rx = re.compile(r"\b(?:" + "|".join(map(re.escape, exclus)) + r")\b", re.I)
        out = [o for o in out if not rx.search(o["texte"])]
    return sans_ecran(sorted(out, key=lambda o: -o["vues"]))


def resume_clip(o, n=1):
    """Ce que l'IA doit savoir d'un clip : durée, coupes, textes à l'écran, paroles, post et meilleures réponses."""
    vu = o["vu"]; post = vu.get("post") or {}
    lignes = [f"CLIP {n} — lien : {o['url']}", f"Légende du post : {(post.get('texte') or o['texte'])[:300]}"]
    if post.get("vues") or post.get("likes"): lignes.append(f"Vues {post.get('vues')}, likes {post.get('likes')}")
    rep = [r["texte"] for r in (post.get("reponses") or [])[:6] if len(r.get("texte", "")) > 12]
    if rep: lignes.append("Réponses les plus aimées : " + " | ".join(x[:120] for x in rep))
    if post.get("note_communaute"): lignes.append(f"Note de la communauté : {str(post['note_communaute'])[:300]}")
    for m in vu.get("medias", []):
        if m.get("type") != "video": continue
        lignes.append(f"Vidéo : {m.get('duree')} s ; coupes (changements de plan) aux secondes : {m.get('coupes') or 'aucune'}")
        te = [f"{t.get('t', t.get('de', ''))}s « {t.get('texte', '')} »" + (f" (SCORE, centre {t['pos']})" if t.get("score") and t.get("pos") else "")
              for t in (m.get("textes_ecran") or [])[:14]]
        if te: lignes.append("Textes à l'écran : " + " ; ".join(te))
        pa = [f"{p.get('de')}-{p.get('a')}s « {p.get('texte')} »" for p in (m.get("paroles") or []) if p.get("texte")]
        if pa: lignes.append("Paroles : " + " ".join(pa)[:900])
        mo = (m.get("interet") or {}).get("moments") or []
        if mo: lignes.append("MEILLEURS PASSAGES (note d'intérêt par seconde : son, action, mots forts"
                             + (", moments les plus revus sur YouTube" if m["interet"].get("source_revus") else "") + ") : "
                             + " ; ".join(f"{x['de']}-{x['a']} s (pic {x['pic']} s, {x['pourquoi']})" for x in mo)
                             + ". Montre ces passages en priorité.")
        break
    return "\n".join(lignes)


def clips_actu(sujet, arts, utilises, n=5, quand=None):
    """Actu : les vraies images de l'événement (action du match, but, score, réaction) cherchées sur 𝕏, regardées
    (planche + paroles) pour que le texte colle aux images. Créateur, 02/12 : « je veux voir le match, le score, des
    choses qui bougent », plus jamais une actu racontée sur des photos qui défilent."""
    from . import x
    titres = "\n".join(f"- {a['titre']}" for a in arts[:3])
    requetes = []
    for _essai in range(3):
      try:
        rep, _ = demander([{"role": "user", "content":
            f"Sujet d'actu : {sujet}\nArticles :\n{titres}\n\nDonne 5 recherches 𝕏 courtes (3 à 5 mots, sans guillemets "
            "ni hashtag) pour trouver des VIDÉOS de cet événement précis (l'action, le moment clé, le score, la réaction) : "
            "une en français, une en anglais, une avec le nom du joueur ou de l'artiste principal ; pour un match, "
            "l'une contient « résumé » ou « highlights » (images télé avec le score incrusté) ; "
            "05/12 : les autres visent CHACUN un moment clé différent (le but, le penalty, la blessure, la sortie, la "
            "réaction…), pour avoir une image de CHAQUE action racontée. "
            'Réponds en JSON : {"recherches": ["…", "…", "…"]}'}], json_attendu=True, temperature=0.3, max_tokens=1500, leger=True)
        requetes = [str(q) for q in extraire_json(rep).get("recherches", [])][:5]
        if requetes: break
      except Exception as e:
        print("  recherches 𝕏 : réponse illisible, nouvel essai :", str(e)[:100], flush=True)
    if not requetes:                          # repli : les mots du titre
        requetes = [" ".join(re.findall(r"[A-ZÉ][\w'-]+|\d+", sujet)[:5]) or sujet[:40]]
    quand = quand or dt.datetime.utcnow()
    limite = quand - dt.timedelta(days=5)     # « since: » : sinon 𝕏 renvoie surtout de vieux posts populaires
    trouves = {}
    # 1) la veille 𝕏 du bot (médias suivis : RMC, L'Équipe, beIN, Cerfia…) : les meilleurs clips y sont déjà
    _norm = _norm_slug
    vides = {"rugby", "match", "franc", "footb", "foot", "video", "dans", "avec", "pour", "apres", "selon", "cette", "their", "with", "from"}
    mots = {m[:5] for q in requetes + [sujet] + [a["titre"] for a in arts[:3]] for m in re.findall(r"\w{4,}", _norm(q))} - vides
    for fx in sorted((config.RACINE / "data" / "x").glob("20*.json"))[-8:]:
        for p in json.loads(fx.read_text()):
            if not any(m["type"] == "video" for m in p.get("medias", [])) or _cle(p["url"]) in utilises: continue
            try:
                if not (limite <= dt.datetime.fromisoformat(str(p["date"])[:19]) <= quand + dt.timedelta(days=1)): continue
            except ValueError: continue
            communs = mots & {m[:5] for m in re.findall(r"\w{4,}", _norm(p.get("texte") or ""))}
            if len(communs) >= 2 and (p.get("likes") or 0) >= 20:
                tele = 3 if re.search(r"r[ée]sum[ée]|highlights|temps forts|extended|the try|l'essai|le but|goal", p.get("texte") or "", re.I) else 1
                trouves[p["id"]] = {**p, "likes": (p.get("likes") or 0) * len(communs) * tele}
    print(f"  veille 𝕏 : {len(trouves)} clip(s) du sujet (mots : {sorted(mots)[:12]})", flush=True)
    for q in requetes:
        try: posts = x.chercher(q, 30, depuis=f"{limite:%Y-%m-%d}")
        except SystemExit as e: print(" ", e, flush=True); return []
        except Exception as e: print(f"  recherche « {q} » : {str(e)[:120]}", flush=True); continue
        print(f"  𝕏 « {q} » : {len(posts)} post(s) vidéo", flush=True)
        raisons = {}
        for p in posts:
            if _cle(p["url"]) in utilises or p["id"] in trouves: raisons["déjà"] = raisons.get("déjà", 0) + 1; continue
            try:
                if dt.datetime.fromisoformat(str(p["date"])[:19]) < limite:
                    raisons["trop vieux"] = raisons.get("trop vieux", 0) + 1; continue
            except ValueError: pass
            d = max((m.get("duree") or 0) for m in p["medias"])
            if d and (d < 3 or d > 240): raisons["durée"] = raisons.get("durée", 0) + 1; continue
            if (p.get("likes") or 0) < 10: raisons["peu aimé"] = raisons.get("peu aimé", 0) + 1; continue
            trouves[p["id"]] = p
        if raisons: print(f"    écartés : {raisons}", flush=True)
    out = []
    for p in sorted(trouves.values(), key=lambda p: -(p.get("likes") or 0))[:n + 3]:
        vu, d = _vu(p["url"])
        vieux = vu and not any(t.get("pos") for m in vu.get("medias", []) for t in m.get("textes_ecran") or [])
        if vu is None or vieux:              # regardé avant la lecture de la position du score : on regarde à nouveau
            try: vu = x.regarder(p["url"]); d = _vu(p["url"])[1]
            except Exception as e: print("  clip illisible :", p["url"], str(e)[:100], flush=True); continue
        if vu and any(m.get("type") == "video" for m in vu.get("medias", [])):
            out.append({"url": p["url"], "vu": vu, "dossier": d, "vues": p.get("vues") or 0, "texte": p.get("texte") or "",
                        "auteur": p.get("compte")})
    # 02/12 (créateur) : « on veut voir le vrai score dans le clip » → les clips où l'OCR lit un score incrusté passent devant
    def score_visible(o):
        return any(t.get("score") for m in o["vu"].get("medias", []) for t in m.get("textes_ecran") or [])
    out.sort(key=lambda o: not score_visible(o))
    out = sans_ecran(out, n + 3)[:n]
    print(f"  {len(out)} clip(s) de l'événement retenu(s), dont {sum(map(score_visible, out))} avec le score à l'écran", flush=True)
    return out


def ecran_filme(o):
    """05/12 (Glitch2fou, Justice) : un clip filmé sur une télé est passé malgré la consigne. Question DÉDIÉE (oui/non)
    à une IA qui voit la planche, une fois par clip (réponse gardée dans vu.json). True = à jeter."""
    vu = o.setdefault("vu", {}) if isinstance(o.get("vu"), dict) else {}
    if "ecran" in vu: return bool(vu["ecran"])
    b = planche_b64(o)
    if not b: return False
    try:
        rep, _ = demander([{"role": "user", "content": [
            {"type": "text", "text": "Planche d'un clip vidéo (une vignette par seconde). Ce clip est-il FILMÉ SUR UN ÉCRAN : une "
                                     "télé, un ordinateur ou un téléphone filmés par une autre caméra (moiré, trames ou lignes, "
                                     "reflets, bords ou cadre d'écran, image penchée, couleurs délavées) ? Un vrai enregistrement "
                                     "direct (capture du jeu, retransmission) = non. JSON : {\"ecran\": true|false, \"pourquoi\": \"…\"}"},
            {"type": "image_url", "image_url": {"url": b, "detail": "high"}}]}], json_attendu=True, vision=True, leger=True,
            temperature=0.1, max_tokens=300)
        r = extraire_json(rep)
        e = bool(r.get("ecran"))
    except Exception as ex:
        print("  écran filmé ? question impossible :", str(ex)[:100], flush=True); return False
    vu["ecran"] = e; vu["ecran_pourquoi"] = str(r.get("pourquoi", ""))[:200]
    try: (o["dossier"] / "vu.json").write_text(json.dumps(vu, ensure_ascii=False, indent=1))
    except Exception: pass
    if e: print(f"  clip filmé sur un écran, écarté : {o['url']} ({vu['ecran_pourquoi'][:80]})", flush=True)
    return e


def sans_ecran(clips, n=8):
    """Retire les clips filmés sur un écran parmi les n premiers (leçon source-filmee-ecran)."""
    return [o for k, o in enumerate(clips) if k >= n or not ecran_filme(o)]


MOTS_DE_TITRE = {"le", "la", "les", "ce", "cette", "ces", "quand", "il", "elle", "ils", "un", "une", "des", "pourquoi", "comment",
                 "voici", "sans", "avec", "on", "et", "en", "son", "sa", "ses", "mon", "ma", "tu", "je", "ça", "qui", "que", "dans"}


def sujet_varie(cid, theme, vids, derniers=4):
    """05/12 (créateur : « encore GTA, toujours GTA ») : un nom propre présent dans 2 des 4 dernières vidéos de la chaîne
    (GTA, Rockstar…) est exclu des prochains sujets. Renvoie le thème avec « exclure » complété."""
    recents = sorted((v for v in vids if v.get("compte") == cid and v.get("statut") in ("envoyee", "publiee", "prete", "a_fabriquer", "a_verifier")),
                     key=lambda v: v.get("date_prevue", ""))[-derniers:]
    compte = {}
    for v in recents:
        for m in {m for m in re.findall(r"\b[A-Z][A-Za-z0-9]{1,}\b", v.get("titre", "")) if m.lower() not in MOTS_DE_TITRE}:
            compte[m] = compte.get(m, 0) + 1
    trop = sorted(m for m, n in compte.items() if n >= 2)
    if not trop: return theme
    print(f"{cid} : sujets trop répétés, exclus pour cette fois : {', '.join(trop)}", flush=True)
    return {**theme, "exclure": list(theme.get("exclure") or []) + trop}


def planche_b64(o):
    f = o["dossier"] / "planche_1.jpg"
    if not f.exists(): return None
    try:
        from PIL import Image
        import io
        im = Image.open(f).convert("RGB"); im.thumbnail((1536, 1536))
        b = io.BytesIO(); im.save(b, "JPEG", quality=72)
        return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
    except Exception:
        return None


def _texte_page(url, n=3500):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
            h = r.read(800_000).decode("utf-8", "replace")
    except Exception:
        return ""
    ps = re.findall(r"<p[^>]*>(.*?)</p>", h, re.S | re.I)
    t = " ".join(html.unescape(re.sub(r"<[^>]+>", "", p)).strip() for p in ps)
    return re.sub(r"\s+", " ", t)[:n]


def articles(sujet, n=3):
    """Articles lisibles sur un sujet (Bing Actualités RSS : de vrais liens, pas des redirections)."""
    url = "https://www.bing.com/news/search?" + urllib.parse.urlencode({"q": sujet, "format": "rss", "setlang": "fr", "cc": "FR"})
    try:
        import xml.etree.ElementTree as ET
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
            items = list(ET.fromstring(r.read()).iter("item"))
    except Exception as e:
        print("  bing :", e, flush=True); return []
    out = []
    for it in items[:8]:
        lien = it.findtext("link") or ""
        m = re.search(r"[?&]url=([^&]+)", lien)
        if m: lien = urllib.parse.unquote(m.group(1))
        t = _texte_page(lien)
        if len(t) > 600: out.append({"lien": lien, "titre": it.findtext("title"), "texte": t})
        if len(out) >= n: break
    return out


def dementi(sujet):
    """Google Fact Check : une vérification publiée qui juge ce sujet faux ou trompeur ? Renvoie la note, ou None."""
    import os
    cle = (os.environ.get("YOUTUBE_API_KEY") or "").strip()
    if not cle: return None
    url = "https://factchecktools.googleapis.com/v1alpha1/claims:search?" + urllib.parse.urlencode(
        {"query": sujet[:120], "languageCode": "fr", "pageSize": 5, "key": cle})
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            claims = json.load(r).get("claims", [])
    except Exception:
        return None
    faux = re.compile(r"faux|false|trompeur|misleading|infond|fake|inexact|incorrect", re.I)
    for c in claims:
        for rv in c.get("claimReview", []):
            if faux.search(rv.get("textualRating", "")): return f"{rv.get('textualRating')} ({rv.get('publisher', {}).get('name')})"
    return None


def sujets_actu(cid, theme, utilises, vids):
    """Sujets chauds de la veille du thème (Reddit, Google Actus, tendances), sans politique, pas déjà traités."""
    deja = set(re.findall(r"\w{4,}", _norm_slug(" ".join(v.get("titre") or "" for v in vids if v.get("compte") == cid))))
    deja -= {"plus", "dans", "avec", "pour", "sans", "apres", "avant", "comme", "tout", "cette", "their", "with", "from", "that", "this"}
    exclus = theme.get("exclure") or []
    rx = re.compile(r"\b(?:" + "|".join(map(re.escape, exclus)) + r")\b", re.I) if exclus else None
    out = []
    veille = sorted((config.RACINE / "data" / "veille").glob(f"*/{cid}.json"))
    if veille:
        for c in sorted(json.loads(veille[-1].read_text()).get("candidats", []), key=lambda c: -(c.get("score") or 0)):
            t = (c.get("titre") or "").split(" - ")[0].strip()
            if not t or (rx and rx.search(t)) or _cle(c.get("lien", "")) in utilises: continue
            mots = set(re.findall(r"\w{4,}", _norm_slug(t)))
            if len(mots & deja) >= 2: continue
            out.append(t)
    vus, uniq = set(), []
    for t in out:
        k = " ".join(sorted(re.findall(r"\w{5,}", t.lower()))[:3])
        if k not in vus: vus.add(k); uniq.append(t)
    return uniq


# ---------------------------------------------------------------- écriture

SYSTEME = """Tu écris des Shorts YouTube en français pour la chaîne « {nom} » ({description}).
Ton : {ton}
Règles du thème : {regles}
Public 18-30 ans, tutoiement, phrases très courtes, une phrase par ligne. Écris comme on parle (« du coup », « sauf que »,
« franchement » une fois max), jamais de tics d'IA (« Et le pire ? », « Accrochez-vous », « Plot twist », « Imaginez »).
Première ligne = accroche choc de 12 mots max, sans salutation : un enjeu fort (danger, perte, surprise).
Récit en 4 actes : l'idée/la situation → l'échec ou le problème → la solution ou le retournement → la preuve, satisfaisante.
Boucle ouverte : la 1re ligne pose une question (ou un mystère) dont la réponse n'arrive qu'à la toute fin.
Relance toutes les 5 à 7 secondes (≈ 15 mots) : un détail précis (chiffre, nom, lieu, heure) ou un nouveau rebondissement,
jamais deux phrases d'explication à la suite. La dernière phrase répond à la 1re et peut s'enchaîner avec elle (la vidéo boucle).
Une expression imagée et drôle qu'on retient. Zéro phrase de remplissage. Plans courts : 1 à 2 s (4 à 6 mots par plan).
Script de {mots_min} à {mots_max} mots. Nombres en lettres sauf les années.
{appel}
Si la matière montre du sang, une mort, une blessure grave, un mineur en danger, de la nudité, ou parle de politique
(élus, partis, ministres, députés, gouvernement, élections — même une personnalité politique dans un sujet people),
réponds seulement {{"refus": "raison"}}. Sinon, écris la vidéo : « en anglais », « court », « d'un autre créateur » ne sont
pas des raisons de refuser (on transforme le contenu viral avec notre voix, c'est la règle du créateur).
Réponds UNIQUEMENT par un objet JSON valide."""

SCHEMA = """Format JSON attendu :
{{"titre": "≤ 60 caractères, accrocheur, sans guillemets", "titres_possibles": ["5 titres", "…"], "formule_accroche": "nom de la formule",
 "forme": "une de : recit, liste, question, actu, avant_apres, comparaison, portrait",
 "script": "le texte dit, une phrase par ligne (\\n)",
 "description": "1 phrase qui donne envie + 3 hashtags dont #shorts{source_desc}",
 "tags": ["5 à 10 mots-clés de recherche"], "epingle": "la question à épingler en commentaire",
 "mots_cles": ["3 à 6 mots forts du script à colorer"],
 "prononciation": {{"nom étranger tel qu'écrit dans le script": "comment un commentateur français le DIT, en syllabes françaises (ex. Al-Nassr → Al-Nasser, Haaland → Holand)"}} (seulement les noms non français qu'une voix française lirait mal ; {{}} sinon),
 "miniature": {{"titre": "3-5 mots", "tampon": "1-2 mots"}},
 "plans": [{plan_exemple}]}}
Règles des plans : un plan par phrase ou idée (1,5 à 4 s, ~4 à 10 mots), le champ "a" = les 2 à 4 PREMIERS MOTS EXACTS
de la phrase où le plan commence, recopiés du script, dans l'ordre. Le premier plan commence au premier mot.
{regles_plans}"""

PLAN_CLIP = '{"a": "premiers mots exacts", "type": "illustration", "visuels": [{"x": "lien du clip", "debut": 0}], "texte": "1-3 MOTS (facultatif)", "tampon": {"texte": "WTF", "a": "mot du script"}, "fleche": {"x": 0.5, "y": 0.45, "cible": "le gars en noir"} (facultatif : pointe CE QUE LA VOIX NOMME, x/y de 0 à 1 dans l’image ENTIÈRE du clip telle que sur la planche)}'
PLAN_ACTU = '{"a": "premiers mots exacts", "type": "illustration", "visuels": [{"x": "lien exact d\'un CLIP fourni", "debut": 12.5, "zoom": 1.5, "centre": [0.2, 0.15]}], "texte": "1-3 MOTS (facultatif)"} ou {"a": "…", "type": "photo", "visuels": [{"recherche": "Prénom Nom de la personne", "decrit": "portrait of …"}]} ou {"a": "…", "type": "score", "equipes": ["FRANCE", "AFRIQUE DU SUD"], "score": [40, 34], "legende": "FINALE"}'

REGLES_CLIP = """- "vitesse" (facultatif, 2 à 4) dans un visuel : pour un geste LONG (fabrication, chantier, trajet, cuisson), le clip est
  ACCÉLÉRÉ pour montrer le début ET le résultat pendant la phrase (ex. un objet taillé dans une bûche : "vitesse": 3).
- "visuels": [{{"x": lien exact du clip, "debut": seconde du clip où commence ce qu'on dit}}] ; "debut" sur une coupe ou au
  début de l'action dite ; l'ordre est libre (l'accroche peut prendre le moment fort de la fin) mais un même passage
  n'est jamais montré deux fois (le moteur décale sinon), SAUF deux cas où on remontre exprès un passage déjà vu : un RAPPEL (la voix reparle de quelqu'un ou quelque chose déjà montré : « l'ours, c'est juste un pote » →
  on remontre l'ours) et la FIN (on reprend le moment fort) : ces deux visuels portent "rappel": true (sinon le
  moteur les repousse après ce qui a déjà été montré). Si l'instant rappelé est court (l'ours n'est visible que 0,5 s),
  ajoute "ralenti": 2 à 5 pour qu'il tienne toute la phrase.
- 05/12 (créateur, manège WTF + robot) : CHAQUE ACTION dite (« ils sautent de leur siège », « l'employé vient bloquer son
  harnais », « la nacelle monte ») a SON passage à l'image PENDANT qu'on la dit : lis la seconde exacte sur la planche.
  Action au bord de l'image ou à plusieurs : "cadre": "large". Une action qu'aucune planche ne montre ne se dit pas.
- La FIN montre le moment fort (le gars qui s'envole, le but, la chute), jamais un plan vide ou un clip qui s'arrête :
  choisis un "debut" qui laisse assez de clip pour toute la dernière phrase (le contrôle le calcule et refuse sinon).
- Le texte raconte CE QU'ON VOIT dans l'image (planche jointe : une vignette minutée toutes les {pas} s) et ce que disent
  le post et les réponses. Rien d'inventé.
- Le son d'origine du clip est gardé sous la voix. Sur le plan du résultat, ajoute "pause": secondes (1 à 8) : la voix
  se tait à la fin de la phrase et le clip continue avec son son jusqu'à la fin de l'action (calcule-la avec la planche :
  le spectateur doit VOIR le résultat en entier, jamais coupé). Puis une réaction courte.
- Chaque clip est montré du début de l'action jusqu'au résultat ; pas d'action coupée avant la fin.
- Quand la voix DÉSIGNE quelqu'un ou quelque chose à l'image (« le gars en noir », « celui de gauche », « regarde sa
  main »), il doit être VISIBLE à ce moment : mets une "fleche" SUR LUI (pas sur un autre), avec "cible" = ce que la voix
  nomme et x/y lus sur la planche (image entière) ; la caméra GLISSE alors vers lui (plein écran) et la flèche arrive
  dessus. Pour montrer ENSEMBLE deux choses éloignées (le gars ET le robot), ajoute "cadre": "large" dans le visuel
  (image entière, dézoomée un instant). Choisis un "debut" où il est bien dans l'image.
- "texte" (gros titre) et "tampon" sur 2 ou 3 plans seulement. {compil}
- Un clip FILMÉ SUR UN ÉCRAN (télé, ordinateur, téléphone : reflets, moiré, bords ou cadre d'écran visibles, image penchée) ou pixelisé : ne JAMAIS l'utiliser, sur aucune chaîne."""
REGLES_ACTU = """- ON MONTRE L'ÉVÉNEMENT, on ne le raconte pas sur des images fixes. Des CLIPS de l'événement sont fournis (planches
  minutées jointes) : la majorité des plans sont ces clips, au bon moment ({"x": lien, "debut": seconde}) : l'action
  dite (l'essai, le but, le geste, la réaction) doit être VISIBLE à l'image pendant qu'on la dit. "debut" croissant dans
  un même clip ; 15 s maximum montrées par clip.
  05/12 (créateur, Yamal : « on dit penalty, on ne voit pas le penalty ; on parle d'une autre action, on le voit
  danser ») : CHAQUE action racontée (but, penalty, dribble, blessure, sortie, geste) a SON passage dans un clip, vu
  sur la planche à la seconde choisie. Une action qu'AUCUNE planche ne montre ne se raconte pas comme si on la voyait :
  une phrase courte sur un plan "score" ou "compteur" (avec "visuels" : un autre passage de clip qui BOUGE derrière, foule ou joueurs, jamais une image figée), ou on la retire. Jamais une action dite posée sur une autre. Un clip flou, hors sujet ou d'un autre match : ne pas l'utiliser.
  Un clip FILMÉ SUR UN ÉCRAN (télé, ordinateur, téléphone : reflets, moiré, bords ou cadre d'écran visibles, image penchée) ou pixelisé : ne JAMAIS l'utiliser, sur aucune chaîne.
- Le score se montre DANS le clip (l'incrustation de la télé) : sur la phrase qui donne le score, prends un passage
  où le score est visible et ajoute au visuel "zoom": 1.3 à 1.8 et "centre": [x, y] (0 à 1 dans l'image d'origine) pour
  cadrer serré le score ET l'action. Le plan "score" (tableau dessiné) seulement si AUCUN clip ne montre le score.
- Une image fixe n'est permise que pour montrer UNE personne nommée (type "photo", "recherche": son nom exact), juste
  zoomée. Jamais de photo de décor, de ballon, de stade vide, de foule ou d'objet : sans clip, utilise "score",
  "compteur" (avec "de", "a_valeur", "unite", "legende") ou un autre passage d'un clip.
- Pas de "titre" plein écran sur fond fixe : un mot fort se met dans "texte" d'un plan clip.
- UNIQUEMENT les faits présents dans les articles fournis. Pas de rumeur présentée comme un fait.
- Le TITRE doit être exact mot pour mot : nom exact de la compétition (une finale de tournoi n'est pas un titre de
  champion du monde), pas d'exagération qui change le fait.
- Si le sujet n'est pas une vraie actu grand public (simple avis d'internaute, tuto, vidéo sans fait), réponds {{"refus": "pas une actu"}}."""


def contexte_du_jour():
    """Date du jour + data/contexte.md (ce qui est déjà sorti, arrivé, démenti) : l'IA ne raconte jamais du périmé."""
    f = config.RACINE / "data" / "contexte.md"
    txt = f.read_text()[:2500] if f.exists() else ""
    return f"Nous sommes le {dt.datetime.now(PARIS):%d/%m/%Y}.\n{txt}"


def ecrire(cid, compte, theme, mode, matiere, creneau, vids, essais=2):
    registre = compte.get("registre", "jeune")
    autres = [v for v in vids if v.get("compte") == cid]
    titres_recents = [v.get("titre") for v in autres[-15:] if v.get("titre")]
    try:
        from .experiences import consigne
        exp_txt, exp = consigne(cid, vids)
    except Exception as e: exp_txt, exp = "", None; print("  expériences :", e, flush=True)
    court = exp == {"variable": "duree", "valeur": "court"}
    from . import appel as ap
    tirage = ap.tirer()                      # 04/12 (créateur) : UNE action au hasard, milieu ou fin, dite ou seulement affichée
    sysmsg = SYSTEME.format(appel=ap.consigne(tirage), nom=compte.get("nom", cid), description=theme.get("description", ""), ton=theme.get("ton", ""),
                            regles=" ; ".join(r if isinstance(r, str) else " : ".join(f"{k} {w}" for k, w in r.items()) for r in theme.get("regles") or []),
                            mots_min=(theme.get("mots") or [None])[0] or (45 if court else 65 if mode == "actu" else 45),
                            mots_max=(theme.get("mots") or [None, None])[1] or (60 if court else 100 if mode == "actu" else 90))
    if mode == "actu":
        schema = SCHEMA.format(plan_exemple=PLAN_ACTU, regles_plans=REGLES_ACTU, source_desc=", puis une ligne « Source : médias »")
        corps = [{"type": "text", "text": f"Sujet du moment : {matiere['sujet']}\n\nARTICLES LUS :\n" + "\n\n".join(
            f"[{i + 1}] {a['titre']} ({a['lien']})\n{a['texte']}" for i, a in enumerate(matiere["articles"]))}]
        if matiere.get("clips"):
            corps[0]["text"] += "\n\nCLIPS DE L'ÉVÉNEMENT (à montrer ; planches jointes dans cet ordre) :\n\n" + "\n\n".join(
                resume_clip(o, i + 1) for i, o in enumerate(matiere["clips"]))
            for o in matiere["clips"][:3]:
                b = planche_b64(o)
                if b: corps.append({"type": "image_url", "image_url": {"url": b, "detail": "high"}})
        else:
            corps[0]["text"] += "\n\nAUCUN CLIP trouvé : plans \"score\", \"compteur\" et photos de personnes uniquement."
    else:
        pas = (matiere["clips"][0]["vu"].get("medias") or [{}])[0].get("pas", 0.5)
        compil = ("COMPILATION de 2 ou 3 clips : pour chacun, une phrase de mise en place pendant que l'action se prépare, "
                  "une pause sur le résultat (on le voit et l'entend en entier), une réaction courte ou une vanne légère. "
                  "Garde les clips dans l'ordre donné.") if mode == "compil" else ""
        schema = SCHEMA.format(plan_exemple=PLAN_CLIP, regles_plans=REGLES_CLIP.format(pas=pas, compil=compil), source_desc="")
        corps = [{"type": "text", "text": "\n\n".join(resume_clip(o, i + 1) for i, o in enumerate(matiere["clips"]))}]
        for o in matiere["clips"][:3]:
            b = planche_b64(o)
            if b: corps.append({"type": "image_url", "image_url": {"url": b, "detail": "high"}})
    # 04/12 : boîte à outils d'illustration (règle 8) — à utiliser seulement quand ça aide à COMPRENDRE
    try:
        from . import lecons
        rl = lecons.regles("ecriture")
        if rl: corps[0]["text"] += "\n\nLEÇONS DÉJÀ APPRISES (erreurs passées, à ne jamais refaire) :\n" + rl
    except Exception as e: print("  leçons :", e, flush=True)
    corps[0]["text"] += ("\n\nLES 2 PREMIÈRES SECONDES (les plus importantes) : le 1er plan montre tout de suite l'image la plus "
                         "forte et NETTE du clip (pas de mise au point, pas de flou de bougé, pas de fondu) ; un début flou est "
                         "rejeté par le contrôle. Le texte se place tout seul là où il ne cache ni visage ni sujet.")
    corps[0]["text"] += ("\n\nOUTILS VISUELS (facultatifs, par-dessus le clip, 1 ou 2 par vidéo au plus) :\n"
        '- "badge": {"logo": "Ubisoft"} (marque dont on parle), {"drapeau": "France"} (pays dont on parle), ou {"emoji": "🔥"}\n'
        '- "graphique": {"titre": "Joueurs en ligne", "barres": [["2013", 12], ["2026", 45]], "unite": " k"} : quand le script '
        "COMPARE des chiffres (uniquement des chiffres VRAIS, cités dans le script)\n"
        '- "archive": true dans un visuel {"recherche": …} : photo d\'époque libre de droits (histoires d\'avant 1950)')
    if "jeu" in str(compte.get("theme", "")):        # Glitch2fou : le vrai chiffre Steam du moment, si le jeu y est
        try:
            from . import outils
            st = outils.steam(str(matiere.get("sujet") or (matiere.get("clips") or [{}])[0].get("texte", ""))[:60])
            if st and st.get("joueurs"):
                corps[0]["text"] += (f"\n\nCHIFFRE STEAM EN DIRECT (à n'utiliser que si c'est bien LE jeu du sujet) : "
                                     f"« {st['nom']} » : {st['joueurs']:,} joueurs connectés en ce moment ({st['url']})").replace(",", " ")
        except Exception as e: print("  Steam :", e, flush=True)
    try:
        from .palmares import pour_redacteur
        bilan = pour_redacteur(cid)
    except Exception as e: bilan = ""; print("  palmarès :", e, flush=True)
    if bilan: corps[0]["text"] += "\n\nAUDIENCE DE LA CHAÎNE (vues, likes, commentaires réels) :\n" + bilan
    try:
        from .affinage import courante
        cons_txt, cons_v = courante(cid)
    except Exception as e: cons_txt, cons_v = "", 0; print("  consigne apprise :", e, flush=True)
    if cons_txt: corps[0]["text"] += "\n\n" + cons_txt
    from . import emballage                     # formules d'accroche + titre et miniature jugés ensemble
    corps[0]["text"] += "\n\n" + emballage.consigne()
    if exp_txt: corps[0]["text"] += "\n\n" + exp_txt
    corps[0]["text"] += (f"\n\nTitres déjà publiés par la chaîne (ne pas répéter l'angle) : {titres_recents}\n\n{schema}")
    sysmsg += ("\n\nCE QUI EST VRAI AUJOURD'HUI (prioritaire sur ta mémoire) :\n" + contexte_du_jour() +
               "\nNe présente jamais comme à venir, rumeur ou fuite ce qui est déjà sorti ou arrivé. Si la matière est périmée, "
               "réponds {\"refus\": \"périmé\"}.")
    messages = [{"role": "system", "content": sysmsg}, {"role": "user", "content": corps}]
    for essai in range(essais + 1):
        try:
            rep, qui = demander(messages, json_attendu=True, vision=(mode != "actu" or bool(matiere.get("clips"))))
            v = extraire_json(rep)
        except ValueError as e:                  # JSON mal formé (IA de repli) : on redemande
            print(f"  JSON illisible, nouvel essai ({e})"[:200], flush=True); continue
        except Exception as e:
            print(f"  écriture impossible ({e})"[:300], flush=True); return None
        if v.get("refus"):
            print(f"  refusé par {qui} : {str(v['refus'])[:150]}", flush=True); return None
        v = completer(v, cid, theme, mode, matiere, creneau)
        v["appel"] = tirage
        if exp: v["experience"] = exp
        if cons_v: v["consigne_version"] = cons_v
        bloq, cons = qualite.controler(v, autres)
        print(f"  {qui} : « {v.get('titre')} » {len(v['script'].split())} mots, {len(v['plans'])} plans"
              + (f" — à corriger : {bloq}" if bloq else " — OK"), flush=True)
        if not bloq:
            v["redige_par"] = qui
            emballage.tournoi(v, compte, emballage.titres_gagnants(cid))   # écrire cinq titres, garder le meilleur
            return v
        messages += [{"role": "assistant", "content": json.dumps({k: v[k] for k in ("titre", "script", "plans") if k in v}, ensure_ascii=False)[:6000]},
                     {"role": "user", "content": "Corrige ces problèmes et renvoie le JSON complet : " + " ; ".join(bloq)}]
    return None


# Garde-fou « action-dite-montree » (05/12, Yamal : « penalty » dit sur le dribble, la frappe dite sur la fête d'après-match).
# Une action de match dite sur un clip dont le post, les paroles et les textes à l'écran n'en parlent pas devient un
# carton animé : on ne la pose jamais sur une autre image.
ACTIONS_VUES = {
    "PENALTY": (("penalty", "penalti", "pénalty", "tir au but"), ("penalty", "penalti", "pénalty", "penal")),
    "LE BUT": (("enroule", "frappe", "reprise", "lucarne", "tête plongeante", "ciseau"), ("but", "goal", "gol", "golazo", "⚽", "frappe", "enroul")),
    "BLESSÉ": (("cuisse", "ischio", "se tient", "blessé", "blessure", "civière", "sort sur"), ("bless", "injur", "lesi", "lésion", "cuisse", "🤕", "civière")),
    "CARTON ROUGE": (("carton rouge", "expulsé", "exclu"), ("rouge", "red card", "roja", "expuls", "🟥")),
}


def clip_montre(phrase, vu):
    """None si la phrase ne dit aucune action de match ; sinon l'action dite que le clip ne montre pas (ou "")."""
    _norm = _norm_slug                                   # minuscules sans accents, espaces gardés
    ph = _norm(phrase)
    m0 = (vu.get("medias") or [{}])[0]
    preuve = _norm(" ".join([str((vu.get("post") or {}).get("texte", ""))] + [x.get("texte", "") for x in m0.get("paroles") or []]
                            + [x.get("texte", "") for x in m0.get("textes_ecran") or []]))
    dite = None
    for nom, (dits, preuves) in ACTIONS_VUES.items():
        if any(_norm(d) in ph for d in dits):
            dite = ""
            if not any(re.search(r"(?<![a-z])" + re.escape(_norm(x)), preuve) for x in preuves if _norm(x)): return nom
    return dite


def actions_sans_image(v, vus):
    """Remplace par un carton les plans où une action dite n'est pas dans le clip choisi. vus : {url: vu.json}."""
    lignes = [l for l in str(v.get("script") or "").split("\n") if l.strip()]
    from .voix import _norm
    for p in v.get("plans") or []:
        w = next((w for w in p.get("visuels") or [] if w.get("x")), None)
        if not w or w["x"] not in vus: continue
        debut = _norm(p.get("a", ""))
        phrase = next((l for l in lignes if debut and _norm(l).startswith(debut[:20])), p.get("a", ""))
        manque = clip_montre(phrase, vus[w["x"]])
        if manque:
            print(f"  action « {manque} » dite sur un clip qui ne la montre pas → carton ({phrase[:50]})")
            p.clear(); p.update({"a": " ".join(phrase.split()[:3]), "type": "titre", "grand": manque,
                                 "petit": " ".join(phrase.split()[:7])})
    return v


def completer(v, cid, theme, mode, matiere, creneau):
    """Champs fixes, nettoyage des plans (mots « a » retrouvés dans le script, débuts des clips dans la durée)."""
    from .voix import _norm
    script = "\n".join(l.strip() for l in str(v.get("script") or "").split("\n") if l.strip())
    v["script"] = script
    mots = [_norm(m) for m in script.split()]
    plans, pos = [], 0
    durees = {o["url"]: (o["vu"].get("medias") or [{}])[0].get("duree") or 60 for o in matiere.get("clips", [])}
    for k, p in enumerate(v.get("plans") or []):
        if not isinstance(p, dict): continue
        cible = [_norm(x) for x in str(p.get("a", "")).split() if _norm(x)][:4]
        j = next((i for i in range(pos, len(mots)) if cible and mots[i:i + len(cible)] == cible), None)
        if k == 0 and j is None: j = 0; p["a"] = " ".join(script.split()[:3])
        if j is None: continue
        if plans and j == pos and k: continue
        pos = j
        for w in p.get("visuels") or []:
            if w.get("x"):
                if w["x"] not in durees and durees: w["x"] = list(durees)[0]
                d = durees.get(w["x"], 60)
                w["debut"] = round(max(0.0, min(float(w.get("debut") or 0), max(0.0, d - 2.5))), 1)
        t = p.get("tampon")
        if t and not isinstance(t, dict): p.pop("tampon")
        plans.append(p)
    if plans and plans[0].get("type") == "titre" and (plans[0].get("visuels") or plans[0].get("visuel")):
        p0 = plans[0]; p0["type"] = "photo"            # accroche : l'image d'abord, le titre devient un texte posé dessus
        if p0.get("grand") and not p0.get("texte"): p0["texte"] = p0["grand"]
    mini = str((v.get("miniature") or {}).get("titre") or "").strip()
    if plans and mini and not plans[0].get("texte") and len(mini.split()) <= 4 and not v.get("dialogue"):
        plans[0]["texte"] = mini.upper()        # 1re image = vraie miniature d'un Short dans le fil : 2-3 mots énormes
    v["plans"] = plans
    if matiere.get("clips"): actions_sans_image(v, {o["url"]: o["vu"] for o in matiere["clips"]})
    v.update({"compte": cid, "date_prevue": creneau, "statut": "a_fabriquer", "format": "short",
              "niveau": theme.get("niveau", "tout-public"),
              "verite": theme.get("verite", "virale-non-verifiee") if mode == "actu" else "virale-non-verifiee"})
    if mode == "actu": v["sources"] = [a["lien"] for a in matiere["articles"]] + [o["url"] for o in matiere.get("clips", [])]
    else:
        v["sources"] = [o["url"] for o in matiere["clips"]]
        if mode == "clip" and len(script.split()) < 65 and max(durees.values() or [60]) < 25: v["court"] = True
    if v.get("forme") not in qualite.STRATEGIE["formats"]: v["forme"] = "actu" if mode == "actu" else "recit"
    if isinstance(v.get("miniature"), dict): v["miniature"].setdefault("plans", [0, 1])
    jour = creneau[:10]
    slug = re.sub(r"[^a-z0-9]+", "-", _norm_slug(v.get("titre") or "video"))[:40].strip("-")
    v["id"] = f"{jour}-{slug}"
    return v


def _norm_slug(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def mode_de(cid, theme):
    """`redaction:` du thème (clip, compil, actu) ; sinon : clips réels si le thème refuse l'IA, actu sinon."""
    return theme.get("redaction") or ("clip" if theme.get("images_ia") is False else "actu")


def rediger(jours=3, max_par_chaine=3):
    try:                                  # le bot apprend de ses rejets avant d'écrire (leçons, régressions)
        from . import lecons
        e = lecons.apprendre()
        if e["regressions"] or e["nouvelles"]: print("leçons :", e, flush=True)
    except Exception as e: print("leçons :", e, flush=True)
    vids = videos()
    utilises = deja_utilises(vids)
    ecrites = []
    for cid, compte in config.comptes().items():
        if not compte.get("actif", True): continue
        if compte.get("theme") == "drama-objets": continue      # séries drama : écrites par drama.py (pilote, 04/12)
        theme = sujet_varie(cid, config.themes().get(compte.get("theme"), {}), vids)
        libres = creneaux_libres(cid, compte, vids, jours)
        print(f"{cid} : {len(libres)} créneau(x) libre(s) sur {jours} jours", flush=True)
        if not libres: continue
        mode = mode_de(cid, theme)
        sujets = sujets_actu(cid, theme, utilises, vids) if mode == "actu" else []
        if sujets:
            try:
                from .palmares import palmares, favoris_en_tete
                palmares(); sujets = favoris_en_tete(cid, sujets)
            except Exception as e: print("  palmarès :", e, flush=True)
        clips = clips_disponibles(cid, theme, utilises) if mode != "actu" else []
        print(f"  mode {mode} : {len(clips)} clip(s), {len(sujets)} sujet(s) d'actu", flush=True)
        n = 0
        for creneau in libres:
            if n >= max_par_chaine: break
            matiere = None
            if mode == "actu":
                while sujets and not matiere:
                    s = sujets.pop(0)
                    d = dementi(s)
                    if d: print(f"  « {s[:60]} » écarté : démenti par les fact-checkeurs — {d}", flush=True); continue
                    arts = articles(s)
                    if len(arts) >= 2: matiere = {"sujet": s, "articles": arts, "clips": clips_actu(s, arts, utilises)}
                    else: print(f"  « {s[:60]} » : pas assez d'articles lisibles", flush=True)
            elif mode == "compil" and len(clips) >= 2:
                matiere = {"clips": [clips.pop(0) for _ in range(min(3, len(clips)))]}
            elif clips:
                matiere = {"clips": [clips.pop(0)]}
            if not matiere: print("  plus de matière pour", cid, flush=True); break
            v = ecrire(cid, compte, theme, mode, matiere, creneau, vids)
            if not v: continue
            d = config.RACINE / "data" / "videos" / v["id"]
            if d.exists(): v["id"] += "-" + creneau[11:13]; d = config.RACINE / "data" / "videos" / v["id"]
            d.mkdir(parents=True, exist_ok=True)
            (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))
            vids.append(v); utilises |= {_cle(s) for s in v.get("sources", [])}
            ecrites.append(v["id"]); n += 1
            print(f"  écrite : {v['id']} pour {creneau}", flush=True)
    j = config.RACINE / "data" / "journal" / f"{dt.date.today()}.md"
    j.parent.mkdir(parents=True, exist_ok=True)
    with j.open("a") as f:
        f.write(f"\nRédacteur {dt.datetime.now(PARIS):%H:%M} — {len(ecrites)} vidéo(s) écrite(s) : {', '.join(ecrites) or 'aucune'}.\n")
    return ecrites


def refaire(vid, suffixe="v2"):
    """Réécrit une vidéo d'actu déjà faite avec la méthode actuelle (clips de l'événement, score), sans la publier :
    même sujet, mêmes articles. → data/videos/<id>-<suffixe>/ en « à vérifier » (alerte)."""
    src = config.RACINE / "data" / "videos" / vid / "video.json"
    old = json.loads(src.read_text())
    cid = old["compte"]; compte = config.comptes()[cid]
    theme = config.themes().get(compte.get("theme"), {})
    arts = []
    for lien in old.get("sources") or []:
        if "x.com/" in lien: continue
        t = _texte_page(lien)
        if len(t) > 400: arts.append({"titre": old["titre"], "lien": lien, "texte": t})
    if len(arts) < 2: arts += [a for a in articles(old["titre"]) if a["lien"] not in {b["lien"] for b in arts}]
    vids = videos()
    matiere = {"sujet": old["titre"], "articles": arts[:3], "clips": clips_actu(old["titre"], arts, set(),
                                                                                  quand=dt.datetime.fromisoformat(old.get("fabriquee_le", old["date_prevue"])[:16]))}
    if not matiere["clips"]: raise SystemExit("aucun clip de l'événement trouvé : rien de réécrit (on ne refait pas une vidéo de photos)")
    v = ecrire(cid, compte, theme, "actu", matiere, old["date_prevue"], [w for w in vids if w.get("id") != vid])
    if not v: raise SystemExit("réécriture impossible")
    v["id"] = f"{vid}-{suffixe}"
    v["alerte"] = "ESSAI : version refaite (clips du match, score), ne pas publier sans accord du créateur"
    d = config.RACINE / "data" / "videos" / v["id"]; d.mkdir(parents=True, exist_ok=True)
    (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))
    print("réécrite :", v["id"], "—", sum(1 for p in v["plans"] for w in p.get("visuels") or [] if w.get("x")), "plan(s) clip", flush=True)
    return v["id"]
