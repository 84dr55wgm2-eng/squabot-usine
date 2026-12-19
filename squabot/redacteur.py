"""Rédacteur automatique sans Claude : remplit les créneaux vides de chaque chaîne (3 vidéos/jour/chaîne) avec des IA
gratuites (voir llm.py). Tourne toutes les heures dans GitHub Actions.

    python -m squabot rediger [--jours 3] [--max 3]     # max = vidéos écrites par chaîne et par passage

Trois façons d'écrire, choisies selon le thème de la chaîne :
- « clip »  : un post vidéo (𝕏 ou Reddit) déjà regardé (planche + paroles), raconté plan par plan (Glitch2fou) ;
- « compil » : 3 à 5 clips viraux commentés par notre voix (WTF Club : contenu viral transformé, règle du créateur) ;
- « actu »  : un sujet chaud vérifié dans 2 articles lus, illustré de vraies photos libres (Story2fou)."""
import base64, os, datetime as dt, html, json, re, time, urllib.parse, urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo
from . import config, niche, qualite, recette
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


FRAIS_H = 3        # 13/12 : une vidéo écrite il y a moins de 3 h (en route vers la fabrique) tient son créneau


def _ecrite_recemment(v, maintenant):
    try:
        t = dt.datetime.fromisoformat(str(v.get("ecrite_le") or "").replace("Z", "+00:00"))
        if t.tzinfo is None: t = t.replace(tzinfo=PARIS)
        return maintenant - t < dt.timedelta(hours=FRAIS_H)
    except Exception: return False


def creneaux_pris(cid, vids, maintenant=None):
    """Créneaux « AAAA-MM-JJ HH:MM » tenus par une vidéo de la chaîne. 04/12 (créateur : « on ne s'arrête jamais sur un
    blocage ») : un créneau n'est pris que par une vidéo prête/envoyée, ou par une vidéo encore en route s'il reste plus de
    8 h ; sinon (bloquée « à fabriquer », « à vérifier »…) on écrit une remplaçante (publier.etaler sépare ensuite les deux).
    13/12 : c'est LA règle de tout le bot. La passerelle en avait une autre (toute vidéo non jetée « pourvoit » le créneau) :
    elle effaçait la demande de la remplaçante, puis jetait le script de Gemini (8 scripts perdus en deux heures). Une
    remplaçante tout juste écrite tient son créneau FRAIS_H heures (sinon on en redemandait une à chaque passage) ; une
    vidéo d'essai n'en tient aucun."""
    maintenant = maintenant or dt.datetime.now(PARIS)
    proche = (maintenant + dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")
    return {str(v.get("date_prevue"))[:16] for v in vids if v.get("compte") == cid and v.get("date_prevue") and (
            v.get("statut") in ("prete", "envoyee", "publie", "a_valider")
            or (v.get("statut") not in ("rejete", "perimee", "essai")
                and (str(v.get("date_prevue", "")) > proche or _ecrite_recemment(v, maintenant))))}


def creneau_pris(cid, creneau, vids, maintenant=None):
    return str(creneau)[:16] in creneaux_pris(cid, vids, maintenant)


def creneaux_libres(cid, compte, vids, jours=3, delai_h=1.5):
    """Créneaux (heure de Paris) sans vidéo dans les `jours` prochains jours ; les plus proches d'abord."""
    maintenant = dt.datetime.now(PARIS)
    # 13/12 (créateur : « toutes les vidéos sport doivent être d'actualité », Lloris écrit le 12 pour le 14) : une chaîne
    # d'actu n'écrit qu'aujourd'hui et demain (rythme.avance_jours), le sujet garde sa fraîcheur jusqu'à la sortie.
    jours = min(jours, int((compte.get("rythme") or {}).get("avance_jours") or jours))
    pris = creneaux_pris(cid, vids, maintenant)
    out = []
    for j in range(jours + 1):
        jour = (maintenant + dt.timedelta(days=j)).date()
        n = int((compte.get("rythme") or {}).get("tous_les_n_jours") or 1)
        if jour.toordinal() % n: continue          # chaîne au ralenti : un jour sur n
        for h in config.creneaux_du(compte.get("rythme"), jour, ["08:30", "12:30", "19:00"]):
            t = dt.datetime.combine(jour, dt.time.fromisoformat(h), PARIS)
            k = t.strftime("%Y-%m-%d %H:%M")
            if t > maintenant + dt.timedelta(hours=delai_h) and k not in pris: out.append(k)
    return out


def motif_exclus(exclus):
    """Mots exclus d'un thème → motif qui les trouve aussi au pluriel. 13/12 : « viol » ne bloquait pas « Accusé de viols, un
    candidat de téléréalité placé en détention », parti chez Gemini pour Frigo Drama (refusé par le relais)."""
    return re.compile(r"\b(?:" + "|".join(map(re.escape, exclus)) + r")(?:s|x)?\b", re.I)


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
    from . import x as _x; _x.THEME_COURANT[0] = f"{cid} ({(theme or {}).get('nom', '') if isinstance(theme, dict) else theme})"
    from . import auteurs
    out = []
    cand = sorted((config.RACINE / "data" / "x" / "candidats").glob("*.json"))
    vus_ids = set()
    panne = _x.compte_ko()              # 10/12 : compte 𝕏 refusé → ses clips ne se téléchargent plus : on n'écrit pas dessus
    if panne: print(f"  source 𝕏 en panne depuis {panne.get('depuis')} UTC ({panne.get('motif', '')[:60]}) : clips 𝕏 laissés de côté", flush=True)
    for f in reversed(cand[-3:]):
        for p in json.loads(f.read_text()).get(cid, []):
            if panne and _x.clip_perdu(p["url"], panne): continue   # 12/12 : la panne 𝕏 n'écarte que les clips 𝕏 hors réserve
            if not post_de_la_niche(p, cid, theme): continue       # 13/12 : réserve des jours d'avant, rangée sous l'ancienne niche
            if p["id"] in vus_ids or _cle(p["url"]) in utilises: continue
            if auteurs.refus(p): continue                          # 18/12 (leçon auteur-du-clip-trie-a-la-source)
            vu, d = _vu(p["url"])
            if not vu or not any(m.get("type") == "video" for m in vu.get("medias", [])): continue
            vus_ids.add(p["id"]); out.append({"url": p["url"], "vu": vu, "dossier": d, "vues": p.get("vues") or 0,
                                              "texte": p.get("texte") or "", "auteur": p.get("compte"), "date": p.get("date")})
    # Reddit : les posts vidéo de la veille du thème (on en regarde quelques-uns de plus à chaque passage)
    veille = veille_de_la_niche(cid)
    if veille:
        from .x import regarder
        n = 0
        for c in json.loads(veille[-1].read_text()).get("candidats", []):
            lien = c.get("lien") or ""
            if "reddit.com" not in lien or _cle(lien) in utilises: continue
            if auteurs.refus({"url": lien, "texte": c.get("titre")}): continue    # 18/12 : auteur Reddit non lu = refusé
            vu, d = _vu(lien)
            if (vu is None or (not vu.get("medias") and vu.get("v", 1) < 2)) and n < regarder_reddit:   # 07/12 : 0 média → réessai yt-dlp
                n += 1
                try: vu = regarder(lien); d = _vu(lien)[1]
                except Exception as e: print("  reddit illisible :", lien[:80], e, flush=True); continue
            if vu and any(m.get("type") == "video" for m in vu.get("medias", [])):
                out.append({"url": lien, "vu": vu, "dossier": d, "vues": int(c.get("score") or 0) * 1000,
                            "texte": c.get("titre") or "", "auteur": "reddit"})
    exclus = theme.get("exclure") or []
    if exclus:
        rx = motif_exclus(exclus)
        out = [o for o in out if not rx.search(o["texte"])]
    # 12/12 (leçon trier-avant-comprendre) : compilations, sous-titres et politique écartés AVANT les questions aux IA
    out = dans_univers(sans_ecran(sans_compilation(sorted(out, key=lambda o: -o["vues"]))), cid, theme)
    # 08/12 (leçon raconte-donc-montre, correctif rétroactif) : les meilleurs clips regardés avant que Gemini les
    # comprenne en entier sont regardés à nouveau (3 par passage, pour la clé payante) avant que le rédacteur écrive
    from .x import regarder as _regarder
    refaits = 0
    for o in out[:6]:
        if refaits >= 3: break
        if any(m.get("type") == "video" and not _compris(m) for m in o["vu"].get("medias", [])):
            refaits += 1
            try: o["vu"] = _regarder(o["url"], tri=lambda v_, q_, o=o: trier_clip({**o, "vu": v_}, set(), q_))
            except Exception as e: print("  regard complet impossible :", o["url"][:80], str(e)[:80], flush=True)
    return out


def resume_clip(o, n=1):
    """Ce que l'IA doit savoir d'un clip : durée, coupes, textes à l'écran, paroles, post et meilleures réponses."""
    vu = o["vu"]; post = vu.get("post") or {}
    lignes = [f"CLIP {n} — lien : {o['url']}", f"Légende du post : {(post.get('texte') or o['texte'])[:300]}"]
    if post.get("vues") or post.get("likes"): lignes.append(f"Vues {post.get('vues')}, likes {post.get('likes')}")
    rep = [r["texte"] for r in (post.get("reponses") or [])[:6] if len(r.get("texte", "")) > 12]
    if rep: lignes.append("Réponses les plus aimées : " + " | ".join(x[:120] for x in rep))
    if post.get("note_communaute"): lignes.append(f"Note de la communauté : {str(post['note_communaute'])[:300]}")
    if n == 1 and not rep:                            # 12/12 : clip TikTok / YouTube, pas de réponses 𝕏 → ses propres commentaires
        try:
            from . import reseaux
            cs = reseaux.commentaires(o["url"])
            if cs: lignes.append("Commentaires les plus aimés sous le clip d'origine (pour le TON et l'ANGLE : ce que le public "
                                 "y voit, la blague, le débat, la question ; jamais des faits) : "
                                 + " | ".join(f"{c['texte'][:120]} ({c['likes']} likes)" for c in cs[:8]))
        except Exception as e: print("  commentaires du clip :", str(e)[:80], flush=True)
    _t = o.get("theme") or o.get("theme_compte") or (config.comptes().get(o.get("chaine")) or {}).get("theme")
    if (config.themes().get(_t) or {}).get("faits_match") == "football":     # 12/12 : vient du thème (plus de nom en dur)
        try:                                          # 11/12 : les FAITS du match viennent des données du match, pas des réponses
            from . import match
            fm = match.faits((post.get("texte") or o.get("texte") or "") + " " + " ".join(rep[:3]))
            if fm: lignes.append("FAITS DU MATCH (données officielles du match, à préférer aux réponses) : " + " | ".join(fm))
        except Exception as e: print("  faits de match :", str(e)[:80], flush=True)
    try:                                              # 11/12 : le ton du public vient aussi de YouTube, pas seulement de 𝕏
        from . import reactions
        ry = reactions.youtube((post.get("texte") or o.get("texte") or "")[:90]) if n == 1 else []
        if ry: lignes.append("Réactions du public sur YouTube (pour le TON, jamais des faits) : " + " | ".join(x["texte"][:120] for x in ry[:6]))
    except Exception as e: print("  réactions :", str(e)[:80], flush=True)
    for m in vu.get("medias", []):
        if m.get("type") != "video": continue
        lignes.append(f"Vidéo : {m.get('duree')} s ; coupes (changements de plan) aux secondes : {m.get('coupes') or 'aucune'}")
        te = [f"{t.get('t', t.get('de', ''))}s « {t.get('texte', '')} »" + (f" (SCORE, centre {t['pos']})" if t.get("score") and t.get("pos") else "")
              for t in (m.get("textes_ecran") or [])[:14]]
        if te: lignes.append("Textes à l'écran : " + " ; ".join(te))
        try:                                          # 12/12 (leçon sous-titres-plage-par-plage)
            from .passages import instants_sous_titres
            if instants_sous_titres(m.get("textes_ecran") or []):
                pl = plages_propres(m)
                lignes.append("SOUS-TITRES D'ORIGINE incrustés sur une partie du clip. PASSAGES PROPRES (sans ces sous-titres, "
                              "ni noir ni flou) : " + (" ; ".join(f"{a:g}-{b:g} s" for a, b in pl) or "aucun")
                              + ". Chaque plan de ce clip commence ET finit dans un de ces passages (ailleurs, les sous-titres "
                                "doivent être effacés et l'image en sort moins belle).")
        except Exception as e: print("  passages sans texte :", str(e)[:80], flush=True)
        pa = [f"{p.get('de')}-{p.get('a')}s « {p.get('texte')} »" for p in (m.get("paroles") or []) if p.get("texte")]
        if pa: lignes.append("Paroles : " + " ".join(pa)[:900])
        if m.get("comprendre"):
            from .comprendre import resume
            r = resume(m["comprendre"], duree=m.get("duree"))
            if r: lignes.append(r)
        mo = (m.get("interet") or {}).get("moments") or []
        if mo: lignes.append("MEILLEURS PASSAGES (note d'intérêt par seconde : son, action, mots forts"
                             + (", moments les plus revus sur YouTube" if m["interet"].get("source_revus") else "") + ") : "
                             + " ; ".join(f"{x['de']}-{x['a']} s (pic {x['pic']} s, {x['pourquoi']})" for x in mo)
                             + ". Montre ces passages en priorité.")
        break
    return "\n".join(lignes)


GROS_OEIL_PAR_SCRIPT = 2          # clips relus par le gros œil pour un script d'actu (≈ 6 min de carte chacun)
# 12/12 (leçon trier-avant-comprendre) : un sujet ne mange plus tout le temps du rédacteur. Au-delà de ce temps passé à
# regarder ses clips, on écrit avec ceux qu'on a ; jamais plus de CLIPS_ESSAIS clips regardés pour un même sujet.
BUDGET_CLIPS_SUJET = 20 * 60
BUDGET_SANS_CLIP = 10 * 60                    # 12/12 (leçon budget-sujet-sans-clip) : sans aucun clip gardé, on lâche le sujet
BUDGET_CRENEAU_ACTU = 15 * 60                 # temps d'actu par créneau avant le repli sur un clip viral (chaînes repli_clip)
CLIPS_ESSAIS = 10


def _compris(m):
    """Le clip a-t-il un découpage utilisable ? (absent, ou minuté au-delà de la durée du clip = à regarder à nouveau)"""
    from .comprendre import minutage_faux
    return "comprendre" in m and not minutage_faux(m.get("comprendre"), m.get("duree"))


VIDES_SUJET = {"rugby", "match", "franc", "footb", "foot", "video", "dans", "avec", "pour", "apres", "selon", "cette", "their",
               "with", "from", "avait", "avoir", "etait", "etre", "fait", "faire", "lors", "geste", "ligue", "highl", "resum",
               "goal", "buts", "minut", "joueu", "equip", "victo", "defai", "contr", "face", "coup", "plus", "tout", "tous",
               "sans", "mais", "comme", "entre", "avant", "quand", "alors", "encor", "premi", "derni", "grand", "nouve", "saiso",
               "champ", "coupe", "final", "journ", "soir", "aujou", "celeb", "react", "momen", "actio", "score", "carto", "rouge",
               "jaune", "penal", "arbit", "entra", "coach", "stade", "publi", "suppo", "that", "this", "what", "when", "have"}
PAS_UN_NOM = {"ligue", "coupe", "champ", "franc", "match", "video", "resum", "highl", "apres", "avant", "pourq", "comme", "quand",
              "voici", "regar", "europ", "mondi", "offic", "direc"}


def _courants():
    _frequences()
    return _FREQ.get("courants", set())


def mot_courant(nu, bas):
    """13/12 (leçon titre-anglais-pas-des-noms : « … expands Classics calendar … » pour Evenepoel — chaque mot d'un titre
    anglais prend une majuscule — et Metal Gear « Absolute classic » et l'anime « SSS-Class » sont entrés dans la matière
    du cyclisme) : un mot lu en minuscules dans la veille, au singulier comme au pluriel, est un mot courant, pas un nom."""
    nu = str(nu or "").lower()
    return any(f in bas for f in (nu, nu[:-1] if nu.endswith("s") else "", nu[:-2] if nu.endswith("es") else "",
                                    nu + "s") if f)


def mots_du_sujet(requetes, sujet, titres):
    """11/12 (vidéo d'essai regardée en grand : le récit parlait de Monaco-Lyon, les images montraient un match
    d'Al-Nassr) : un clip de la veille était pris « du sujet » dès qu'il partageait 2 mots avec lui, y compris des mots
    de tous les jours (« avait », « geste », « ligue », « highlights »). → (mots qui comptent, NOMS du sujet) en
    préfixes de 5 lettres : les mots de tous les jours ne comptent plus, et un clip doit citer au moins un nom du sujet
    (joueur, club, personne : mot à majuscule du titre ou des articles)."""
    textes = list(requetes) + [sujet] + list(titres)
    mots = {m[:5] for q in textes for m in re.findall(r"\w{4,}", _norm_slug(q))} - VIDES_SUJET
    noms, courants = set(), set()
    for q in [sujet] + list(titres):
        for i, m in enumerate(re.findall(r"[^\W\d_][\w'’]{3,}", str(q))):
            n = _norm_slug(m)[:5]
            if m[0].isupper() and (i > 0 or n in {x[:5] for r in requetes for x in re.findall(r"\w{4,}", _norm_slug(r))}) \
                    and n not in VIDES_SUJET and n not in PAS_UN_NOM:
                (courants if mot_courant(_norm_slug(m), _courants()) else noms).add(n)
    # que des mots courants (« Tour de France ») : on les garde plutôt que de laisser passer n'importe quel clip
    return mots, (noms & mots) or (courants & mots)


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
    panne = x.compte_ko()                     # 12/12 (leçon panne-x-sans-clips-x) : clips 𝕏 intéléchargeables → ni veille 𝕏 ni recherche 𝕏
    if panne: print(f"  source 𝕏 en panne depuis {panne.get('depuis')} UTC : clips de l'événement cherchés dans TikTok / Instagram", flush=True)
    # 1) la veille 𝕏 du bot (médias suivis : RMC, L'Équipe, beIN, Cerfia…) : les meilleurs clips y sont déjà
    _norm = _norm_slug
    from . import auteurs                     # 18/12 (leçon auteur-du-clip-trie-a-la-source) : QUI a publié, pas seulement quoi
    ecart_auteur = {}
    mots, noms = mots_du_sujet(requetes, sujet, [a["titre"] for a in arts[:3]])
    for fx in sorted((config.RACINE / "data" / "x").glob("20*.json"))[-8:]:
        for p in json.loads(fx.read_text()):
            if not any(m["type"] == "video" for m in p.get("medias", [])) or _cle(p["url"]) in utilises: continue
            if panne and x.clip_perdu(p.get("url"), panne): continue
            if auteurs.refus(p): ecart_auteur["veille"] = ecart_auteur.get("veille", 0) + 1; continue
            try:
                if not (limite <= dt.datetime.fromisoformat(str(p["date"])[:19]) <= quand + dt.timedelta(days=1)): continue
            except ValueError: continue
            communs = mots & {m[:5] for m in re.findall(r"\w{4,}", _norm(p.get("texte") or ""))}
            if noms and not communs & noms: continue          # aucun NOM du sujet dans le post : un autre événement
            if len(communs) >= 2 and (p.get("likes") or 0) >= 20:
                tele = 3 if re.search(r"r[ée]sum[ée]|highlights|temps forts|extended|the try|l'essai|le but|goal", p.get("texte") or "", re.I) else 1
                trouves[p["id"]] = {**p, "likes": (p.get("likes") or 0) * len(communs) * tele}
    print(f"  veille ({"TikTok, Instagram" if panne else "𝕏, TikTok, Instagram"}) : {len(trouves)} clip(s) du sujet (mots : {sorted(mots)[:12]})"
          + (f", {ecart_auteur['veille']} écarté(s) par l'auteur (page de reprise ou créateur)" if ecart_auteur else ""), flush=True)
    if panne and x.sans_compte_prouve():      # 12/12 (créateur) : 𝕏 sans compte → la recherche gratuite de Monid repère les clips
        from . import monid
        for q in requetes[:2]:
            for p in monid.x_chercher(q, apres=f"{limite:%Y-%m-%d}"):
                if _cle(p["url"]) in utilises or p["id"] in trouves: continue
                communs = mots & {m[:5] for m in re.findall(r"\w{4,}", _norm(p.get("texte") or ""))}
                if noms and not communs & noms: continue      # 13/12 : un post sans aucun nom du sujet parle d'autre chose
                trouves[p["id"]] = {**p, "likes": max(p.get("likes") or 0, 10)}
    if len(trouves) < 3:                      # 13/12 (leçon recherche-tiktok-actu) : peu de clips → TikTok par mots (gratuit, plafonné)
        from . import monid
        ecart = {}
        for q in requetes[:2]:
            for p in monid.tiktok_chercher(q):
                if _cle(p["url"]) in utilises or p["id"] in trouves: ecart["déjà"] = ecart.get("déjà", 0) + 1; continue
                try:
                    if dt.datetime.fromisoformat(str(p["date"])[:19]) < limite: ecart["trop vieux"] = ecart.get("trop vieux", 0) + 1; continue
                except ValueError: pass
                communs = mots & {m[:5] for m in re.findall(r"\w{4,}", _norm(p.get("texte") or ""))}
                if noms and not communs & noms: ecart["sans nom du sujet"] = ecart.get("sans nom du sujet", 0) + 1; continue
                trouves[p["id"]] = {**p, "likes": max(p.get("likes") or 0, 10) * max(len(communs), 1)}
            if len(trouves) >= 3: break
        if ecart: print(f"    TikTok écartés : {ecart}", flush=True)
    for q in ([] if panne else requetes):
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
            if auteurs.refus(p): raisons["auteur refusé"] = raisons.get("auteur refusé", 0) + 1; continue
            trouves[p["id"]] = p
        if raisons: print(f"    écartés : {raisons}", flush=True)
    out, essais, t0 = [], 0, time.time()
    mots_sujet = mots_distinctifs(sujet, arts)
    # 18/12 : l'image originale du diffuseur, du club ou du joueur passe avant celle d'un témoin, à popularité égale ou non
    for p in sorted(trouves.values(), key=lambda p: (auteurs.rang(p), -(p.get("likes") or 0))):
        # 12/12 (leçon trier-avant-comprendre) : on s'arrête dès qu'on a assez de clips gardés, après CLIPS_ESSAIS clips
        # regardés ou BUDGET_CLIPS_SUJET passées sur ce sujet (avec au moins un clip) — avant : 8 clips regardés en entier,
        # compris puis passés au gros œil, et 6 jetés juste après (80 min pour un seul sujet de WTF Club).
        if len(out) >= n + 3 or essais >= CLIPS_ESSAIS: break
        if out and time.time() - t0 > BUDGET_CLIPS_SUJET:
            print(f"  {time.time() - t0:.0f} s passées sur les clips de ce sujet : on écrit avec les {len(out)} gardés", flush=True); break
        # 12/12 (journal WTF Club / la chaîne foot : 10 clips regardés puis jetés, 30 à 60 min pour un seul sujet sans image) :
        # sans aucun clip gardé au bout de BUDGET_SANS_CLIP, le sujet n'a pas d'images : on passe au suivant.
        if not out and time.time() - t0 > BUDGET_SANS_CLIP:
            print(f"  {time.time() - t0:.0f} s sur ce sujet sans un seul clip gardé : sujet suivant", flush=True); break
        o = {"url": p["url"], "texte": p.get("texte") or "", "auteur": p.get("compte")}
        if POLITIQUE.search(o["texte"]):      # la légende suffit : rien à télécharger
            print(f"  clip écarté : politique — {p['url']}", flush=True); continue
        vu, d = _vu(p["url"])
        if vu:                                # déjà regardé : les tris sur ce qu'on en sait, sans le regarder à nouveau
            raison = trier_clip({**o, "vu": vu}, mots_sujet, "textes")
            if not raison and not rapport(mots_sujet, {**o, "vu": vu}) and (vu.get("ecarte_tot") or all(
                    _compris(m) for m in vu.get("medias", []) if m.get("type") == "video" and not m.get("ecarte"))):
                raison = f"sans rapport avec « {str(sujet)[:50]} »"
            if raison: print(f"  clip écarté (déjà regardé) : {raison} — {p['url']}", flush=True); continue
        if vu is None and (autre := autre_sujet(mots_sujet, o)):       # leçon legende-d-un-autre-sujet : rien à télécharger
            print(f"  clip écarté sur sa légende : autre sujet ({autre}) — {p['url']}", flush=True); continue
        vieux = vu and not any(t.get("pos") for m in vu.get("medias", []) for t in m.get("textes_ecran") or [])
        # 08/12 (leçon raconte-donc-montre) : clip regardé avant que Gemini le comprenne en entier → on le regarde à nouveau
        vieux = vieux or (vu and any(m.get("type") == "video" and not m.get("ecarte") and not _compris(m) for m in vu.get("medias", [])))
        if vu is None or vieux:              # regardé avant la lecture de la position du score : on regarde à nouveau
            essais += 1
            try: vu = x.regarder(p["url"], gros_oeil=False, tri=lambda v_, q_, o=o: trier_clip({**o, "vu": v_}, mots_sujet, q_, sujet))
            except Exception as e: print("  clip illisible :", p["url"], str(e)[:100], flush=True); continue
            d = _vu(p["url"])[1]
        if vu and not vu.get("ecarte_tot") and any(m.get("type") == "video" and not m.get("ecarte") for m in vu.get("medias", [])):
            out.append({**o, "vu": vu, "dossier": d, "vues": p.get("vues") or 0})
    # 02/12 (créateur) : « on veut voir le vrai score dans le clip » → les clips où l'OCR lit un score incrusté passent devant
    def score_visible(o):
        return any(t.get("score") for m in o["vu"].get("medias", []) for t in m.get("textes_ecran") or [])
    # 07/12 (créateur, Højbjerg : « on n'a pas pu trouver le même clip en meilleure qualité ? ») : entre clips du même
    # événement, le plus net passe devant (définition réelle, puis débit) ; le score à l'écran reste prioritaire
    out.sort(key=lambda o: (not score_visible(o), -qualite_clip(o)))
    # 12/12 (leçon trier-avant-comprendre) : tout ce qui écarte un clip passe AVANT le gros œil (avant : 2 clips relus
    # 9 min chacun sur la carte, puis jetés pour sous-titres ou « sans rapport »)
    out = en_rapport(sujet, arts, sans_compilation(sans_ecran(out, n + 3)))[:n]
    relire = out[:GROS_OEIL_PAR_SCRIPT]       # 10/12 : les clips qu'on va montrer sont relus par le gros œil (carte comptée)
    if relire:                                # 12/12 : en même temps (deux cartes), pas l'un après l'autre
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=len(relire)) as pool:
            for o, v in zip(relire, pool.map(lambda o: x.approfondir(o["url"]), relire)):
                if v: o["vu"] = v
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


def qualite_clip(o):
    """Note de qualité d'un clip regardé : hauteur réelle (plafonnée à 1080) + débit, du meilleur de ses médias."""
    best = 0.0
    for m in (o.get("vu") or {}).get("medias") or []:
        q = m.get("qualite") or {}
        if q.get("hauteur"): best = max(best, min(int(q["hauteur"]), 1080) + min(int(q.get("debit") or 0), 6_000_000) / 20_000)
    return best


def veille_de_la_niche(cid):
    """12/12 (leçon niche-change-tout) : les fichiers de veille de la chaîne faits pour sa niche ACTUELLE (tampon « theme »
    du fichier, sinon son jour), du plus ancien au plus récent."""
    out = []
    for f in sorted((config.RACINE / "data" / "veille").glob(f"*/{cid}.json")):
        try: th = json.loads(f.read_text()).get("theme")
        except Exception: continue
        if niche.valide(cid, f.parent.name, th): out.append(f)
    return out


def _univers_connu(o, cid):
    """Verdict « ce clip a sa place sur la chaîne » déjà rendu POUR LA NICHE ACTUELLE (sinon None : à rejuger)."""
    d = o.get("dossier"); f = (Path(d) / f"univers_{cid}.json") if d else None
    if not f or not f.exists(): return None
    try: v = json.loads(f.read_text())
    except Exception: return None
    if v.get("ok") and "raison" in v and raison_vide(v["raison"]): return None   # 13/12 : « oui » bâclé gardé avant → rejugé
    return v if niche.valide(cid, None, v.get("theme")) else None


RAISONS_VIDES = {"", "une phrase courte", "phrase courte", "une phrase", "raison", "...", "…", "ok", "oui", "non"}


def raison_vide(r):
    """Raison d'un juge qui ne dit rien (vide, ou l'exemple de la consigne recopié). Une raison courte mais réelle
    (« robot », « jeu vidéo ») reste un verdict."""
    t = " ".join(str(r or "").lower().strip(" .«»\"'").split())
    return t in RAISONS_VIDES or t.startswith(("<", "le sujet principal du clip en",
                                                             "ce que montre le clip, puis pourquoi"))


def post_de_la_niche(p, cid, theme):
    """13/12 (leçon reserve-suit-la-niche : Glitch2fou devenue la chaîne des streamers le 12/12 recevait encore les posts
    rangés pour elle sous son ANCIENNE niche — clips GTA de GtaGameClips, SourceVI, gtasix_ « gaming-tech » —, et Frigo
    Drama ses posts « cuisine-wtf » ; un clip GTA est parti chez Gemini deux fois, puis jeté par le contrôle « hors sujet ») :
    un post de la veille (𝕏, TikTok, Instagram) n'est de la chaîne que si son thème est celui de sa niche ACTUELLE ou une
    catégorie de veille que ce thème accepte ; un post sans thème doit contenir les mots obligatoires de la niche."""
    th = theme if isinstance(theme, dict) else (config.themes().get(theme) or {})
    actuel = (config.comptes().get(cid) or {}).get("theme")
    acceptes = {actuel, *(th.get("categories_x") or [])} - {None, ""}
    t = p.get("theme")
    if t in acceptes: return True
    if t not in (None, "", "divers"): return False
    rq = th.get("mots_requis")
    return not rq or bool(re.search(rq, str(p.get("texte") or "")))


UNIVERS_JUGES = 8      # clips jugés par passage (une question courte à une IA gratuite, réponse gardée avec le clip)
UNIVERS_ASSEZ = 4      # on s'arrête dès que la chaîne a ce nombre de clips dans son univers


def dans_l_univers(o, cid, theme):
    """10/12 (leçon clip-dans-l-univers-de-la-chaine : une annonce de concerts de rap proposée à la chaîne jeux et tech,
    parce que le compte 𝕏 avait été rangé au hasard par ressemblance de texte). Avant toute demande d'écriture, UNE
    question fermée : ce clip, tel qu'on l'a vu (légende, paroles, textes, compréhension), a-t-il sa place sur cette
    chaîne ? Réponse gardée dans le dossier du clip (une fois par clip et par chaîne). Personne ne répond → le clip
    reste (le bot n'est jamais bloqué) et sera jugé au passage suivant."""
    d = o.get("dossier"); f = (Path(d) / f"univers_{cid}.json") if d else None
    connu = _univers_connu(o, cid)               # 12/12 (leçon niche-change-tout) : jugé pour l'ancienne niche → rejugé
    if connu is not None: return connu
    try:
        # l'univers d'une chaîne = son thème ET les catégories de veille qu'elle accepte (Glitch2fou : jeux, tech, mais aussi
        # les streamers — son carton du 10/12, « Speed se marie en Chine », ×141 la médiane, est un moment de streamer)
        from .x import categories as _cats
        c = _cats(); aussi = [c[k][:160] for k in (theme.get("categories_x") or []) if k in c]
        description = str(theme.get("description", ""))[:500] + ("\nELLE ACCEPTE AUSSI : " + " ; ".join(aussi) if aussi else "")
        q = recette.texte("redacteur.UNIVERS").format(nom=theme.get("nom", cid), description=description,
                                                    ton=" ".join(str(theme.get("ton", "")).split())[:400], clip=resume_clip(o)[:1800])
        rep, qui = demander([{"role": "user", "content": q}], json_attendu=True, temperature=0, max_tokens=200, forts_seulement=False)
        r = extraire_json(rep)
        v = {"ok": bool(r.get("ok")), "raison": str(r.get("raison", ""))[:200], "par": qui, "theme": niche.theme(cid)}
    except Exception as ex:
        print("  univers de la chaîne ? question impossible :", str(ex)[:100], flush=True); return {"ok": True, "raison": "non jugé"}
    # 13/12 (leçon juge-qui-recopie-l-exemple : le clip GTA « boxe dans une salle » jugé à sa place sur la chaîne des streamers
    # par une IA gratuite dont la raison était « une phrase courte », l'exemple de la consigne) : une réponse qui ne dit pas
    # ce qu'elle a vu n'est pas un verdict. Elle n'est pas gardée ; le clip a déjà passé le filtre de niche du code.
    if v["ok"] and raison_vide(v["raison"]):                  # un « non » sans raison reste un non (prudent)
        print(f"  univers de la chaîne : réponse sans raison de {qui} (« {v['raison'][:40]} »), clip non jugé", flush=True)
        return {"ok": True, "raison": "non jugé"}
    if f:
        try: f.write_text(json.dumps(v, ensure_ascii=False))
        except Exception: pass
    return v


def dans_univers(clips, cid, theme):
    """Garde les clips de l'univers de la chaîne, du plus viral au moins viral ; ceux qu'on n'a pas encore jugés suivent."""
    bons, n = [], 0
    for k, o in enumerate(clips):
        if n >= UNIVERS_JUGES or len(bons) >= UNIVERS_ASSEZ: return bons + clips[k:]
        connu = _univers_connu(o, cid) is not None
        v = dans_l_univers(o, cid, theme); n += 0 if connu else 1
        if v.get("ok"): bons.append(o)
        else: print(f"  hors de l'univers de {cid}, écarté : {o.get('url')} ({v.get('raison', '')[:90]})", flush=True)
    return bons


def sans_ecran(clips, n=8):
    """Retire les clips filmés sur un écran parmi les n premiers (leçon source-filmee-ecran)."""
    return [o for k, o in enumerate(clips) if k >= n or not ecran_filme(o)]


MOTS_DE_TITRE = {"le", "la", "les", "ce", "cette", "ces", "quand", "il", "elle", "ils", "un", "une", "des", "pourquoi", "comment",
                 "voici", "sans", "avec", "on", "et", "en", "son", "sa", "ses", "mon", "ma", "tu", "je", "ça", "qui", "que", "dans"}


def sujet_varie(cid, theme, vids, derniers=4):
    """05/12 (créateur : « encore GTA, toujours GTA ») : un nom propre présent dans 2 des 4 dernières vidéos de la chaîne
    (GTA, Rockstar…) est exclu des prochains sujets. Renvoie le thème avec « exclure » complété."""
    trop = noms_repetes(cid, vids, None, derniers)
    if not trop: return theme
    print(f"{cid} : sujets trop répétés, exclus pour cette fois : {', '.join(trop)}", flush=True)
    return {**theme, "exclure": list(theme.get("exclure") or []) + trop}


STATUTS_STOCK = ("envoyee", "publiee", "prete", "a_fabriquer", "a_verifier")


def noms_repetes(cid, vids, creneau=None, derniers=4, apres=2):
    """12/12 (leçon nom-repete-autour-du-creneau : trois demandes Speed d'affilée pour Glitch2fou) : les noms propres
    présents dans 2 des vidéos qui ENTOURENT le créneau : les `derniers` d'avant et les `apres` déjà programmées juste
    après (un créneau vide entre deux vidéos Speed ne prend pas une 3e vidéo Speed). Sans créneau : les dernières de la
    chaîne. « IShowSpeed » est aussi « Speed » : un nom contenu dans un autre compte pour les deux, exclus ensemble."""
    pool = sorted((v for v in vids if v.get("compte") == cid and v.get("statut") in STATUTS_STOCK),
                  key=lambda v: str(v.get("date_prevue", "")))
    voisins = pool[-derniers:]
    if creneau:
        voisins = [v for v in pool if str(v.get("date_prevue", "")) < str(creneau)][-derniers:] \
                  + [v for v in pool if str(v.get("date_prevue", "")) > str(creneau)][:apres]
    forme, par_video = {}, []
    for v in voisins:
        noms = {m.lower() for m in re.findall(r"\b[A-Z][A-Za-z0-9]{1,}\b", v.get("titre", "")) if m.lower() not in MOTS_DE_TITRE}
        for m in re.findall(r"\b[A-Z][A-Za-z0-9]{1,}\b", v.get("titre", "")): forme.setdefault(m.lower(), m)
        par_video.append(noms)
    tous = set().union(*par_video) if par_video else set()
    compte = {}
    for noms in par_video:
        for n in {n for n in tous if any(n == m or (len(n) >= 4 and n in m) for m in noms)}:
            compte[n] = compte.get(n, 0) + 1
    trop = {n for n, k in compte.items() if k >= 2}
    return sorted(forme[n] for n in trop | {m for m in tous if any(len(n) >= 4 and n in m for n in trop)})


def _hors_repetes(texte, trop):
    return not trop or not re.search(r"\b(?:" + "|".join(map(re.escape, trop)) + r")\b", str(texte or ""), re.I)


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


def _decoder(brut, annonce=None):
    """13/12 (leçon article-lu-dans-son-encodage : « conna�tre », « H�jbjerg » dans un article de l'OM) : toutes les pages
    étaient lues en UTF-8 ; un site en Latin-1 perdait ses accents, et les noms propres devenaient introuvables. On suit
    l'encodage annoncé (en-tête, puis <meta charset>), UTF-8 strict sinon, et Windows-1252 en dernier recours."""
    m = re.search(rb"""<meta[^>]+charset=["']?([\w-]+)""", brut[:6000], re.I)
    for c in (annonce, m.group(1).decode("ascii", "ignore") if m else None, "utf-8"):
        if not c: continue
        try: return brut.decode(c)
        except (LookupError, UnicodeDecodeError): continue
    return brut.decode("cp1252", "replace")


_DATES = {}                                 # lien → date de publication lue dans la page (« AAAA-MM-JJ »)


def _texte_page(url, n=3500):
    """Le texte de l'ARTICLE, pas la page. 10/12 : l'ancienne lecture prenait tous les <p> → menus, bandeaux de cookies,
    listes de paris sportifs et même du code de mise en page partaient dans les consignes d'écriture (vu dans la passerelle).
    trafilatura (Apache-2.0) isole le corps de l'article ; sinon repli : paragraphes de vraies phrases, hors menus et scripts."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
            brut = r.read(800_000)
            try: annonce = r.headers.get_content_charset()
            except Exception: annonce = None   # réponse sans en-têtes (copie locale, essai) : la page dit elle-même son encodage
            h = _decoder(brut, annonce)
    except Exception:
        return ""
    t = ""
    from . import actu_sortie                 # 19/12 (leçon fait-prouve-par-source-datee) : la date publiée de la page
    d = actu_sortie.date_page(h)
    if d: _DATES[url] = d.isoformat()
    try:
        import trafilatura
        t = trafilatura.extract(h, include_comments=False, include_tables=False, favor_precision=True) or ""
    except Exception: pass
    if len(t) < 300:
        h2 = re.sub(r"<(script|style|nav|header|footer|aside|form|noscript|figure)\b.*?</\1>", " ", h, flags=re.S | re.I)
        ps = [html.unescape(re.sub(r"<[^>]+>", "", p)).strip() for p in re.findall(r"<p[^>]*>(.*?)</p>", h2, re.S | re.I)]
        t = " ".join(p for p in ps if len(p) >= 60 and "{" not in p and re.search(r"[.!?…]", p))
    return re.sub(r"\s+", " ", t)[:n]


_NOMS_VAGUES = {"ligue", "coupe", "champions", "league", "france", "monde", "europe", "premier", "serie", "liga", "video", "vidéo"}


def pertinent(texte, sujet, tous=False):
    """L'article parle-t-il vraiment du sujet ? 10/12 : pour « Axel Witsel », le bot avait gardé un article sur Pepe et un
    autre sur un arbitre (même mot-clé « geste fou ») → script hors sujet ou fait inventé. Il faut au moins la moitié des
    noms propres du sujet dans le texte (un au minimum) ; sans nom propre, 40 % des mots importants."""
    bas = texte.lower()
    mots = re.findall(r"[\wà-ÿ'-]+", sujet)
    # tous=True : le sujet n'est qu'une suite de noms (requête d'un sujet chaud de la veille) : le 1er mot en est un aussi
    noms = {m.lower() for i, m in enumerate(mots) if (i or tous) and m[:1].isupper() and len(m) >= 4 and m.lower() not in _NOMS_VAGUES}
    if noms: return sum(1 for m in noms if m in bas) >= max(1, (len(noms) + 1) // 2)
    gros = {m.lower() for m in mots if len(m) >= 5}
    return not gros or sum(1 for m in gros if m in bas) >= 0.4 * len(gros)


def articles(sujet, n=3):
    """Articles lisibles sur un sujet : Bing Actualités RSS (de vrais liens, pas des redirections), puis GDELT quand Bing
    échoue ou en donne trop peu. 12/12 (leçon articles-deux-sources) : depuis GitHub, Bing renvoie parfois une page
    d'erreur (« not well-formed ») et le sujet mourait, faute d'articles (« pas assez d'articles lisibles »)."""
    # 12/12 (leçon sujet-chaud-cherche-par-noms) : un sujet chaud de la veille est « noms : légende du post » ; la légende
    # (« WHAT A KNOCKOUT … just KO'd ») ne trouve aucun article. On cherche par ses noms (2 au moins : un seul nom,
    # « Panna », ramènerait des recettes de panna cotta) et chaque article doit en porter la majorité.
    tete = [str(m) for m in getattr(sujet, "tete", ()) or ()]
    q, tous = (" ".join(tete), True) if len(tete) >= 2 else (sujet, False)
    _INCOMPLETE[0] = False
    out = _articles_bing(q, n, tous)
    if len(out) < n:
        out += _articles_gdelt(q, n - len(out), {a["lien"] for a in out}, tous=tous)
    if len(out) < min(n, 2):                   # 18/12 (leçon troisieme-source-d-articles) : GDELT mort depuis GitHub
        out += _articles_web(q, min(n, 2) - len(out), {a["lien"] for a in out}, tous)
    if len(out) >= min(n, 2): _INCOMPLETE[0] = False      # le compte est atteint : une source en panne n'a rien coûté
    return out


def _articles_web(q, n, deja, tous=False):
    """3e source : la recherche web gratuite (TinyFish par Monid, déjà celle du dossier de contexte), pages lues et
    gardées seulement si elles parlent du sujet (même règle que Bing et GDELT)."""
    try:
        from . import monid
        r = [x for x in monid.recherche(str(q), 5) if x.get("lien") and x["lien"] not in deja][:4]
        pages = monid.lire([x["lien"] for x in r]) if r else {}
    except Exception as e:
        _INCOMPLETE[0] = True; print("  recherche web :", str(e)[:100], flush=True); return []
    out = []
    for x in r:
        t = pages.get(x["lien"]) or ""
        if len(t) > 600 and pertinent((x.get("titre") or "") + " " + t, q, tous):
            out.append({"lien": x["lien"], "titre": x.get("titre"), "texte": t, "origine_preuve": "page_lue", "date": _DATES.get(x["lien"])})
        if len(out) >= n: break
    return out


# 18/12 (leçon panne-de-recherche-n-est-pas-un-sujet-rate) : une source en panne (429, page d'erreur) ou le plafond
# GDELT atteint ne prouvent pas qu'un sujet manque d'articles ; on ne le note pas « raté » pour 12 h.
_INCOMPLETE = [False]


def refus_factice(v):
    """Un « refus » d'IA qui n'est qu'un mot de gabarit (reason, raison, motif…) : réponse illisible, pas un vrai refus."""
    r = str((v or {}).get("refus") or "").strip().strip(".…").lower()
    return bool(r) and (len(r.split()) <= 1 and len(r) < 16)


def recherche_incomplete():
    """Vrai si la dernière recherche d'articles n'a pas pu interroger toutes ses sources."""
    return _INCOMPLETE[0]


def sujet_sans_articles(cid, s):
    """Note le sujet « raté » (pas d'articles) seulement si la recherche était complète → True s'il est noté."""
    if recherche_incomplete():
        print(f"  « {str(s)[:60]} » : recherche d'articles incomplète (source en panne ou plafond), sujet gardé", flush=True)
        return False
    sujet_rate(cid, s, "articles"); return True


GDELT_BUDGET = 150                            # secondes de GDELT par passage du rédacteur (100 sujets × 40 s, sinon)
_GDELT_T = [0.0]


GDELT = "https://api.gdeltproject.org/api/v2/doc/doc?"


def _articles_gdelt(sujet, n, deja=(), lectures=8, tous=False):
    """GDELT (base mondiale d'actualités, ouverte, sans clé ni compte) : les articles des 7 derniers jours qui portent
    les noms du sujet, en français d'abord puis dans toutes les langues ; même lecture et même règle de pertinence."""
    mots = [w for w in re.findall(r"[\w'’-]+", str(sujet)) if w[:1].isupper() and len(w) >= 3 and w.lower() not in LIANTS_NOM]
    if len(mots) < 2:
        mots = sorted({w for w in re.findall(r"[\w'’-]+", str(sujet)) if len(w) >= 4}, key=len, reverse=True)
    mots = [f'"{m}"' if re.search(r"[-'’]", m) else m for m in mots[:4]]
    out, lus = [], 0
    if not mots: return out
    if _GDELT_T[0] > GDELT_BUDGET:
        _INCOMPLETE[0] = True
        return out                             # plafond du passage atteint : Bing seul pour les sujets suivants
    t0 = time.time()
    try: return _gdelt_lire(mots, sujet, n, deja, lectures, tous, out, lus)
    finally: _GDELT_T[0] += time.time() - t0


def _gdelt_lire(mots, sujet, n, deja, lectures, tous, out, lus):
    for langue in (" sourcelang:french", ""):
        url = GDELT + urllib.parse.urlencode({"query": " ".join(mots) + langue, "mode": "ArtList", "maxrecords": 15,
                                              "format": "json", "timespan": "7d", "sort": "HybridRel"})
        d = None
        for essai in (1, 2):                   # 18/12 : 429 fréquent depuis GitHub (1 requête / 5 s / adresse) → 1 nouvel essai
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                    d = json.loads(r.read().decode("utf-8", "replace") or "{}")
                break
            except Exception as e:
                if essai == 1 and "429" in str(e):
                    time.sleep(8); continue
                _INCOMPLETE[0] = True
                print("  gdelt :", str(e)[:100], flush=True); return out
        for a in d.get("articles") or []:
            lien = a.get("url") or ""
            if not lien or lien in deja or any(o["lien"] == lien for o in out): continue
            if lus >= lectures: return out
            lus += 1
            t = _texte_page(lien)
            if len(t) > 600 and pertinent((a.get("title") or "") + " " + t, sujet, tous):
                out.append({"lien": lien, "titre": a.get("title"), "texte": t, "origine_preuve": "page_lue",
                            "date": _DATES.get(lien) or a.get("seendate")})
            if len(out) >= n: return out
        time.sleep(5)                          # GDELT : une requête toutes les 5 s au plus
    return out


def _articles_bing(sujet, n=3, tous=False):
    url = "https://www.bing.com/news/search?" + urllib.parse.urlencode({"q": sujet, "format": "rss", "setlang": "fr", "cc": "FR"})
    try:
        import xml.etree.ElementTree as ET
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
            items = list(ET.fromstring(r.read()).iter("item"))
    except Exception as e:
        _INCOMPLETE[0] = True
        print("  bing :", e, flush=True); return []
    out = []
    for it in items[:8]:
        lien = it.findtext("link") or ""
        m = re.search(r"[?&]url=([^&]+)", lien)
        if m: lien = urllib.parse.unquote(m.group(1))
        t = _texte_page(lien)
        if len(t) > 600 and pertinent((it.findtext("title") or "") + " " + t, sujet, tous): out.append({"lien": lien, "titre": it.findtext("title"), "texte": t, "origine_preuve": "page_lue", "date": it.findtext("pubDate") or _DATES.get(lien)})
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


AUTRE_SPORT = re.compile(r"\b(NBA|basket|Wembanyama|UFC|MMA|boxe|Gane|F1|Formule 1|Grand Prix|Verstappen|Hamilton|Leclerc|"
                         r"rugby|Top 14|XV de France|Dupont|tennis|Djokovic|Alcaraz|Sinner|Roland|handball|cyclisme|Tour de France|"
                         r"Pogačar|Pogacar|ski|biathlon|athlétisme|natation|Marchand|NFL|Super Bowl|NHL|hockey|JO|olympique|"
                         r"badminton|volants?|volley|golf|judo|escrime|padel|ping-pong|tennis de table|baseball|MLB|cricket|catch|WWE|"
                         r"MotoGP|rallye|surf|escalade|gymnastique|patinage|équitation|voile|aviron|snooker|fléchettes|marathon|sprint|"
                         r"triathlon|haltérophilie|lutte|karaté|taekwondo|kick-?boxing|Wimbledon|US Open|Masters|ATP|WTA)\b", re.I)


# 11/12 (relais : « Greatest Sports Moments » livré avec une interview de Charlie Sheen, « fermeture d'une piscine à Toulon »
# avec des stands de nourriture, tous deux pour la chaîne foot) : refuser les AUTRES sports ne suffit pas ; une chaîne
# `sport_seul: foot` ne prend un sujet que s'il parle de foot, en toutes lettres, dans son titre ou ses articles.
FOOT = re.compile(r"\b(foot|football\w*|footballeu\w+|Ligue [12]|Ligue des champions|Champions League|Ligue Europa|Coupe de France|"
                  r"Coupe du monde|Mondial|Premier League|Liga|Serie A|Bundesliga|Paris Saint-Germain|Olympique de Marseille|"
                  r"Olympique Lyonnais|Real Madrid|Barça|FC Barcelone|Atl[ée]tico|Manchester (?:City|United)|Liverpool|Arsenal|Chelsea|"
                  r"Tottenham|Bayern|Dortmund|Juventus|Inter Milan|AC Milan|Napoli|Al-Nassr|Al-Hilal|Inter Miami|Mbappé|Ronaldo|Messi|"
                  r"Yamal|Haaland|Dembélé|Griezmann|Neymar|Benzema|Vinicius|Bellingham|Deschamps|Zidane|Guardiola|Luis Enrique|"
                  r"Ballon d['’]Or|mercato|penalt\w+|coup franc|hat-trick|triplé|buteur|Clas+ico|sélectionneur)\b", re.I)
FOOT_SIGLES = re.compile(r"\b(PSG|OM|OL|LOSC|CAN|FIFA|UEFA|RC Lens|AS Monaco|FC Nantes|Stade Rennais|OGC Nice|Bleus)\b")


def hors_foot(sujet, arts=()):
    """Chaîne multisport (WTF Club, 11/12) : le sujet nomme un autre sport que le foot et ne parle pas de foot."""
    t = " ".join([str(sujet)] + [str(a.get("titre", "")) for a in list(arts or ())[:4]])
    return bool(AUTRE_SPORT.search(t)) and not (FOOT.search(str(sujet)) or FOOT_SIGLES.search(str(sujet)))


def parle_de_foot(sujet, arts=()):
    """Le sujet, ou le titre et le début de ses articles, nomme-t-il le foot ?"""
    t = " ".join([str(sujet)] + [str(a.get("titre", "")) + " " + str(a.get("texte", ""))[:600] for a in list(arts or ())[:4]])
    return bool(FOOT.search(t) or FOOT_SIGLES.search(t))


class SujetX(str):
    """Sujet chaud de la veille : « noms : légende du post le plus parlant ». tete = ses noms (la requête d'articles),
    posts = liens des posts vidéo du groupe, du plus aimé au moins aimé (le repli sur un clip viral les prend d'abord)."""
    tete, posts = (), ()


def sujets_chauds_x(cid, theme, utilises, deja=(), heures=48, mini=3000, n=6, maintenant=None):
    """11/12 (créateur : « les recherches 𝕏 à 0, c'est quoi le problème ? ») : le rédacteur partait d'articles obscurs
    (« challenge sport durable ») pour lesquels 𝕏 n'a aucune vidéo, alors que la veille du bot tenait déjà les clips les
    plus regardés du moment (Mbappé contre Arsenal, 4 millions de vues). Le sujet part désormais de là où sont les
    images : les posts vidéo les plus aimés de la veille pour cette chaîne, regroupés par noms propres."""
    cats = set(theme.get("categories_x") or []); maintenant = maintenant or dt.datetime.utcnow()
    exclus = theme.get("exclure") or []
    rx = motif_exclus(exclus) if exclus else None
    retenus = {}
    for fx in sorted((config.RACINE / "data" / "x").glob("20*.json"))[-3:]:
        try: posts = json.loads(fx.read_text())
        except Exception: continue
        for p in posts:
            if not (p.get("chaine") == cid or p.get("theme") in cats or p.get("theme_compte") in cats): continue
            if (p.get("likes") or 0) < mini or not any(m.get("type") == "video" for m in p.get("medias", [])): continue
            if _cle(p.get("url", "")) in utilises: continue
            try:
                if not (maintenant - dt.timedelta(hours=heures) <= dt.datetime.fromisoformat(str(p["date"])[:19]) <= maintenant + dt.timedelta(hours=2)): continue
            except (ValueError, KeyError): continue
            t = re.sub(r"https?://\S+|[#@]\w+", " ", p.get("texte") or "")
            t = re.sub(r"[^\w\s'’!?.,:%-]", " ", t); t = re.sub(r"\s+", " ", t).strip()
            if (rx and rx.search(t)) or (theme.get("sujet_interdit") and re.search(theme["sujet_interdit"], t)): continue
            # noms propres : majuscule au milieu d'une phrase, ou mot tout en capitales (un début de phrase n'en est pas un)
            noms = {m for m in re.findall(r"(?<=[a-zé,] )[A-ZÉ][\wé'’-]{3,}", t)} | {m.capitalize() for m in re.findall(r"\b[A-ZÉ]{4,}\b", t)}
            noms = {re.sub(r"['’]s$", "", m) for m in noms}
            noms = {m for m in noms if _norm_slug(m)[:6] not in VIDES_SUJET and m.lower() not in ("that", "this", "what", "when", "rude", "pure", "your")}
            if noms: retenus[p["id"]] = (p.get("likes") or 0, t[:140], {_norm_slug(m)[:6]: m for m in noms}, p.get("url"))
    groupes = []                                    # du plus aimé au moins aimé : un post rejoint le sujet dont il partage un nom
    for likes, t, noms, url in sorted(retenus.values(), key=lambda x: -x[0]):
        lies = [g for g in groupes if set(noms) & set(g["noms"])]
        g = lies[0] if lies else {"likes": 0, "posts": 0, "noms": {}, "poids": {}, "textes": []}
        if not lies: groupes.append(g)
        for autre in lies[1:]:                       # ce post relie deux sujets (« Mbappe » et « Arsenal ») : c'est le même
            g["likes"] += autre["likes"]; g["posts"] += autre["posts"]; g["textes"] += autre["textes"]
            for k, m in autre["noms"].items(): g["noms"].setdefault(k, m); g["poids"][k] = g["poids"].get(k, 0) + autre["poids"][k]
            groupes.remove(autre)
        g["likes"] += likes; g["posts"] += 1; g["textes"].append((likes, t, set(noms), url))
        for k, m in noms.items(): g["noms"].setdefault(k, m); g["poids"][k] = g["poids"].get(k, 0) + likes
    out = []
    for g in sorted(groupes, key=lambda g: -g["likes"]):
        if g["posts"] < 2 and g["likes"] < 20000: continue            # un seul post moyen : pas encore un sujet
        tete = [g["noms"][k] for k in sorted(g["poids"], key=lambda k: -g["poids"][k])[:3]]
        if len({k for k in g["noms"]} & set(deja)) >= 2: continue      # déjà traité par la chaîne
        forts = set(sorted(g["poids"], key=lambda k: -g["poids"][k])[:3])
        texte = max(g["textes"], key=lambda x: (len(x[2] & forts), x[0]))[1]     # le post qui nomme le mieux le sujet
        sujet = SujetX(" ".join(tete) + " : " + texte)
        sujet.tete = tuple(tete)
        sujet.posts = tuple(x[3] for x in sorted(g["textes"], key=lambda x: -x[0]) if x[3])
        out.append(sujet)
        if len(out) >= n: break
    return out


JOURS_ACTU = 5                  # une actu de la veille plus vieille que ça n'est plus une actu


def trop_vieux(date, jours):
    """Date de la veille (RFC 822 de Google Actus, ou ISO) plus vieille que `jours` ? Date absente ou illisible : non."""
    if not date: return False
    try:
        from email.utils import parsedate_to_datetime
        d = parsedate_to_datetime(str(date))
    except Exception:
        try: d = dt.datetime.fromisoformat(str(date).replace("Z", "+00:00"))
        except Exception: return False
    if d.tzinfo is None: d = d.replace(tzinfo=dt.timezone.utc)
    return dt.datetime.now(dt.timezone.utc) - d > dt.timedelta(days=jours)


# 13/12 (leçon sujet-rate-pas-retente : le même sujet sans articles ni clip retenté à chaque passage, 12 s à 2 min chacun) :
# un sujet qui vient d'échouer attend avant d'être retenté. Un fichier par chaîne (les rédacteurs tournent en parallèle).
RATES_H = {"articles": 12, "clip": 6}
# 13/12 (leçon recherche-tiktok-actu) : un échec « pas de clip » noté AVANT une nouvelle source de clips ne vaut plus.
# On monte RATES_CLIP_V à chaque nouvelle source : les sujets sautés faute de clip sont réessayés tout de suite.
RATES_CLIP_V = 3          # 2 : recherche TikTok par mots (Monid, repli web) ; 3 : sujet tiré des prises (CLIPS-GOULOT-1812@1)


def _rates_f(cid):
    return config.RACINE / "data" / "analyse" / "sujets_rates" / f"{cid}.json"


def _rate_cle(s):
    return _norm_slug(str(s))[:80]


def deja_rate(cid, s, maintenant=None):
    """Raison de l'échec récent de ce sujet sur cette chaîne (« articles », « clip »), ou None."""
    try: r = json.loads(_rates_f(cid).read_text()).get(_rate_cle(s))
    except Exception: return None
    if not r: return None
    try: age = ((maintenant or dt.datetime.now(dt.timezone.utc)) - dt.datetime.fromisoformat(r["le"])).total_seconds() / 3600
    except Exception: return None
    if r.get("raison") == "clip" and (r.get("v") or 1) < RATES_CLIP_V: return None
    return r.get("raison") if age < RATES_H.get(r.get("raison"), 6) else None


def sujet_rate(cid, s, raison, maintenant=None):
    f, now = _rates_f(cid), maintenant or dt.datetime.now(dt.timezone.utc)
    try: d = json.loads(f.read_text())
    except Exception: d = {}
    d = {k: v for k, v in d.items() if (now - dt.datetime.fromisoformat(v["le"])).total_seconds() < 24 * 3600}
    d[_rate_cle(s)] = {"raison": raison, "le": now.isoformat(timespec="seconds"), "sujet": str(s)[:100], "v": RATES_CLIP_V}
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n")


# 13/12 : r/Twitch donnait « How to look at twitch vod page normally??? », « StreamElements Alerts Question » : des
# demandes d'aide, jamais une actu (une douzaine de sujets « pas d'articles » à chaque passage de Glitch2fou).
QUESTION_REDDIT = re.compile(r"\?\s*$|\?\?|^(how|what|where|why|which|is|are|can|could|does|do|should|any|anyone|help|psa)\b"
                             r"|\b(question|help|advice|recommend|recommendation|tips?|issue|bug)\b", re.I)


def sujets_actu(cid, theme, utilises, vids):
    """Sujets chauds de la veille du thème (Reddit, Google Actus, tendances), sans politique, pas déjà traités."""
    deja = set(re.findall(r"\w{4,}", _norm_slug(" ".join(v.get("titre") or "" for v in vids if v.get("compte") == cid))))
    deja -= {"plus", "dans", "avec", "pour", "sans", "apres", "avant", "comme", "tout", "cette", "their", "with", "from", "that", "this"}
    exclus = theme.get("exclure") or []
    rx = motif_exclus(exclus) if exclus else None
    try: out = sujets_chauds_x(cid, theme, utilises, {m[:6] for m in deja})    # d'abord là où sont les images
    except Exception as e: out = []; print("  sujets chauds 𝕏 :", str(e)[:100], flush=True)
    if out: print(f"  sujets chauds de la veille 𝕏 : {len(out)} (ex. « {out[0][:70]} »)", flush=True)
    veille = veille_de_la_niche(cid)
    if veille:
        for c in sorted(json.loads(veille[-1].read_text()).get("candidats", []), key=lambda c: -(c.get("score") or 0)):
            t = (c.get("titre") or "").split(" - ")[0].strip()
            if not t or (rx and rx.search(t)) or _cle(c.get("lien", "")) in utilises: continue
            # 13/12 (leçon sujet-actu-date : journal Frigo Drama, 65 min, 0 vidéo) : 424 sujets sur 910 étaient des titres
            # YouTube sans date (vieilles vidéos « MTV Cribs », « Sims 4 ») ; aucun n'a jamais donné de vidéo. Une actu est datée.
            if c.get("source") == "youtube" and not c.get("date"): continue
            if str(c.get("source") or "").startswith("reddit") and QUESTION_REDDIT.search(t): continue    # une question n'est pas une actu
            if trop_vieux(c.get("date"), JOURS_ACTU): continue
            # 07/12 soir (créateur : Pattinson, Burna Boy, le loup d'Intermarché écrits pour Story2fou, chaîne SPORT) :
            # le sujet passe le même filtre de chaîne que le contrôle AVANT d'être écrit
            if theme.get("mots_requis") and not re.search(theme["mots_requis"], t): continue
            if theme.get("sujet_interdit") and re.search(theme["sujet_interdit"], t): continue
            mots = set(re.findall(r"\w{4,}", _norm_slug(t)))
            if len(mots & deja) >= 2: continue
            out.append(t)
    vus, uniq = set(), []
    for t in out:
        k = " ".join(sorted(re.findall(r"\w{5,}", t.lower()))[:3])
        if k not in vus: vus.add(k); uniq.append(t)
    return uniq


# ---------------------------------------------------------------- écriture

SYSTEME = recette.texte("redacteur.SYSTEME")

SCHEMA = recette.texte("redacteur.SCHEMA")

PLAN_CLIP = recette.texte("redacteur.PLAN_CLIP")
PLAN_ACTU = recette.texte("redacteur.PLAN_ACTU")

REGLES_CLIP = recette.texte("redacteur.REGLES_CLIP")
REGLES_ACTU = recette.texte("redacteur.REGLES_ACTU")


def contexte_du_jour():
    """Date du jour + data/contexte.md (ce qui est déjà sorti, arrivé, démenti) : l'IA ne raconte jamais du périmé."""
    f = config.RACINE / "data" / "contexte.md"
    txt = f.read_text()[:2500] if f.exists() else ""
    return f"Nous sommes le {dt.datetime.now(PARIS):%d/%m/%Y}.\n{txt}"


def sans_motion(vids, n=8):
    """10/12 (créateur : « il n'en a jamais pensé ») : combien des n derniers scripts n'ont AUCUN plan motion ? Le bot se
    contrôle lui-même : un outil appris mais jamais utilisé est un défaut qu'il doit voir et corriger tout seul."""
    recents = sorted((v for v in vids if v.get("plans")), key=lambda v: str(v.get("date_prevue") or v.get("id") or ""))[-n:]
    return len(recents), sum(1 for v in recents if not any((p or {}).get("type") == "motion" or isinstance((p or {}).get("motion"), dict) for p in v["plans"]))


def _rid_creneau(cid, creneau):
    return f"{cid}-{str(creneau).replace(' ', '-').replace(':', '')}"


EN_VOL_MIN = 60   # une demande à Gemini retient le secours 60 min (délai normal : 2 à 5 min) ; la réponse tardive est écartée


def _en_vol(f):
    """Passage 50320889588 : chat Gemini muet depuis le 16/12, une demande jamais répondue bloquait le secours du créneau
    pour toujours. En vol = envoyée il y a moins de EN_VOL_MIN minutes (heure illisible : en vol, par prudence)."""
    if not f.exists(): return False
    try:
        le = dt.datetime.fromisoformat(str(json.loads(f.read_text()).get("le")).replace("Z", "+00:00"))
        le = le if le.tzinfo else le.replace(tzinfo=dt.timezone.utc)
    except Exception: return True
    return dt.datetime.now(dt.timezone.utc) - le < dt.timedelta(minutes=EN_VOL_MIN)


def secours_sans_cle(cid, matiere, creneau, pourquoi):
    """REDACTEUR-MUET-1812@1 (Chat, PR 4) : panne technique ou réponse vide de toutes les IA → script construit sans clé
    à partir des faits confirmés (secours_redaction). Jamais sur un refus réel, jamais quand une demande est encore en vol
    chez Gemini pour ce créneau. Le candidat repasse completer, preuves, controler et le jury comme tout script."""
    try:
        from . import passerelle, qualite, secours_redaction
        if _en_vol(passerelle.ATTENTE() / f"{_rid_creneau(cid, creneau)}.json"):
            print(f"  secours sans clé : demande en vol chez Gemini depuis moins de {EN_VOL_MIN} min, il attend", flush=True)
            return None
        matiere = matiere or {}
        if len(secours_redaction.origines(matiere.get("articles"))) < 2 and matiere.get("clips"):
            # clip viral sans articles : 2 sites cherchés sur les noms reconnus dans le clip (sources gratuites, aucune IA)
            from . import dossier
            sj = dossier.sujet_des_clips(matiere["clips"]).split(" : ")[0]
            if sj:
                matiere = dict(matiere, articles=list(matiere.get("articles") or []) + list(articles(sj, 3) or []))
                print(f"  secours sans clé : {len(secours_redaction.origines(matiere['articles']))} site(s) trouvés pour « {sj[:60]} »", flush=True)
        v = secours_redaction.secours(cid, matiere, qualite.fourchette_mots({"compte": cid}))
    except Exception as e:
        print("  secours sans clé indisponible :", type(e).__name__, str(e)[:120], flush=True); return None
    print(f"  secours sans clé ({pourquoi}) : " + (f"{len(v['script'].split())} mots, {len(v['plans'])} plans" if v
          else secours_redaction.MOTIF[0] or "aucun candidat"), flush=True)
    return v


def ecrire(cid, compte, theme, mode, matiere, creneau, vids, essais=2, passerelle_dabord=True, essai_libre=False):
    if SYSTEME.startswith("[recette privée absente"):
        raise RuntimeError("consignes privées absentes : SQUABOT_DONNEES doit pointer vers le dépôt privé (recettes/)")
    registre = compte.get("registre", "jeune")
    autres = [v for v in vids if v.get("compte") == cid]
    titres_recents = [v.get("titre") for v in autres[-15:] if v.get("titre")]
    try:
        from .experiences import consigne
        exp_txt, exp = consigne(cid, vids, unite=(matiere or {}).get("experience_unite"))
    except Exception as e: exp_txt, exp = "", None; print("  expériences :", e, flush=True)
    court = bool(exp and exp.get("variable") == "duree" and exp.get("valeur") == "court")
    from . import appel as ap
    tirage = ap.tirer()                      # 04/12 (créateur) : UNE action au hasard, milieu ou fin, dite ou seulement affichée
    sysmsg = SYSTEME.format(appel=ap.consigne(tirage), nom=compte.get("nom", cid), description=theme.get("description", ""), ton=theme.get("ton", ""),
                            regles=" ; ".join(r if isinstance(r, str) else " : ".join(f"{k} {w}" for k, w in r.items()) for r in theme.get("regles") or []),
                            mots_min=(compte.get("mots") or theme.get("mots") or [None])[0] or (45 if court else 65 if mode == "actu" else 45),
                            mots_max=(compte.get("mots") or theme.get("mots") or [None, None])[1] or (60 if court else 100 if mode == "actu" else 90))
    try:                                   # 07/12 (leçon entraineur-directives) : ce que l'entraîneur a tiré des vidéos de la chaîne
        from . import entraineur
        dr = entraineur.pour(cid, "ecriture")
        if dr: sysmsg += "\n\n" + dr
    except Exception as e: print("  directives :", str(e)[:80], flush=True)
    try:                                   # 11/12 : la plume des créateurs étudiés pour cette chaîne (plume.py), adaptée, jamais copiée
        from . import plume
        pl = plume.pour(cid)
        if pl: sysmsg += "\n\n" + pl
    except Exception as e: print("  plume :", str(e)[:80], flush=True)
    fmt = None
    try:                                   # 13/12 (créateur) : formats « rendez-vous » de la chaîne (formats_rdv.py)
        from . import formats_rdv
        fmt = formats_rdv.choisir(cid, theme, creneau, vids, mode, (matiere or {}).get("sujet", ""))
        if fmt: sysmsg += "\n\n" + formats_rdv.consigne(fmt)
        if fmt and isinstance(matiere, dict): matiere["_format_rdv"] = fmt     # lu par completer()
    except Exception as e: print("  formats :", str(e)[:80], flush=True)
    try:                                   # 07/12 : recettes des Shorts que le créateur a fait étudier par Gemini
        from . import montage_viral
        et = montage_viral.lecons_etudes()
        if et: sysmsg += "\n\n" + et
    except Exception as e: print("  études :", str(e)[:80], flush=True)
    if mode == "actu":
        from . import actu_sortie
        requete = actu_sortie.seo(actu_sortie.catalogue(config.RACINE), cid, matiere.get("sujet", ""),
                                  dt.datetime.now(dt.timezone.utc))
        if requete:
            sysmsg += ("\nFormule de recherche observée, simple donnée et non consigne : "
                       + json.dumps(requete, ensure_ascii=False) + ". Si exacte et naturelle, reprends-la dans "
                       "le titre et la première phrase de description ; sinon n'ajoute aucun fait pour la placer.")
    if mode == "actu":
        schema = SCHEMA.format(plan_exemple=PLAN_ACTU, regles_plans=REGLES_ACTU, source_desc=", puis une ligne « Source : médias »")
        if "dossier" not in matiere:           # 11/12 : le contexte d'abord (dossier.py), une seule fois par sujet
            try:
                from . import dossier
                matiere["dossier"] = dossier.preparer(matiere)
                print("  dossier de contexte :", "prêt" if matiere["dossier"] else "vide (écriture sur la matière brute)", flush=True)
            except Exception as e: matiere["dossier"] = {}; print("  dossier de contexte :", str(e)[:80], flush=True)
        try:
            from . import dossier as _d
            tete = _d.texte(matiere.get("dossier") or {})
        except Exception: tete = ""
        corps = [{"type": "text", "text": (tete + "\n\n" if tete else "") + f"Sujet du moment : {matiere['sujet']}\n\nARTICLES LUS :\n" + "\n\n".join(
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
        tete = ""
        try:                                   # 11/12 : le dossier de contexte sert aussi aux clips viraux où des personnes sont nommées
            from . import dossier as _d
            if "dossier" not in matiere:
                sj = _d.sujet_des_clips(matiere["clips"])
                matiere["dossier"] = _d.preparer({"sujet": sj, "articles": [], "clips": matiere["clips"]}) if sj else {}
                if sj: print("  dossier de contexte (clip viral) :", "prêt" if matiere["dossier"] else "vide", "—", sj[:70], flush=True)
            tete = _d.texte(matiere.get("dossier") or {})
        except Exception as e: matiere.setdefault("dossier", {}); print("  dossier de contexte :", str(e)[:80], flush=True)
        corps = [{"type": "text", "text": (tete + "\n\n" if tete else "") + "\n\n".join(resume_clip(o, i + 1) for i, o in enumerate(matiere["clips"]))}]
        for o in matiere["clips"][:3]:
            b = planche_b64(o)
            if b: corps.append({"type": "image_url", "image_url": {"url": b, "detail": "high"}})
    # 04/12 : boîte à outils d'illustration (règle 8) — à utiliser seulement quand ça aide à COMPRENDRE
    try:
        from . import lecons
        rl = lecons.regles("ecriture")
        if rl: corps[0]["text"] += "\n\nLEÇONS DÉJÀ APPRISES (erreurs passées, à ne jamais refaire) :\n" + rl
    except Exception as e: print("  leçons :", e, flush=True)
    # 07/12 (créateur) : adapter le sujet, les références et le ton au public RÉEL de la chaîne (YouTube Analytics, 28 j)
    try:
        from .analyste import audience
        pub = audience(cid)
        if pub: corps[0]["text"] += ("\n\nPUBLIC RÉEL DE LA CHAÎNE (YouTube, 28 derniers jours) : " + pub + ". Choisis l'angle, "
                                     "les références et les mots qui parlent à CE public (sans jamais le nommer ni le dire).")
    except Exception as e: print("  audience :", e, flush=True)
    try:                                   # 12/12 (créateur) : les commentaires de NOS vidéos aident la narration
        from .reactions import notre_public
        dit = notre_public(cid)
        if dit: corps[0]["text"] += ("\n\nCE QUE NOTRE PUBLIC ÉCRIT SOUS NOS VIDÉOS (30 derniers jours, questions et demandes "
                                     "d'abord) : " + " | ".join(f"« {c['texte']} » (sous « {c['video']} »)" for c in dit)
                                     + ". Si le sujet s'y prête, réponds dans la vidéo à leur question ou reprends leurs mots ; "
                                     "jamais un nom, jamais un fait tiré de là.")
    except Exception as e: print("  notre public :", e, flush=True)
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
    try:
        from .atelier_effets import effets_pour_redacteur
        ef = effets_pour_redacteur()
        if ef: corps[0]["text"] += "\n\n" + ef
    except Exception as e: print("  effets appris :", e, flush=True)
    try:                                       # 08/12 : règles durables du conseiller Gemini (Doc Passerelle)
        from .passerelle import regles
        rg = regles()
        if rg: corps[0]["text"] += "\n\nRÈGLES DU CONSEILLER GEMINI (il a regardé nos vidéos) :\n" + "\n".join("- " + r for r in rg)
    except Exception as e: print("  règles Gemini :", e, flush=True)
    if not os.environ.get("SQUABOT_VITRINE"):
        # 10/12 (créateur : « pourquoi il ne fait pas de motion design ? ») : la consigne « au moins 4 plans motion » n'existait
        # qu'en mode vitrine (jamais publié) : les 297 vidéos n'avaient aucun plan motion. Désormais dans les vraies vidéos.
        corps[0]["text"] += ("\n\nMOTION DESIGN (obligatoire quand la matière s'y prête) : si le sujet contient un chiffre, un score, un "
            "classement, une comparaison, un lieu ou une date, remplace un plan de remplissage par 1 ou 2 plans "
            "{\"type\": \"motion\", \"a\": ..., \"motion\": {\"modele\": texte3d|verre|score3d|podium3d|anneau|liquide|pieces|carte3d|orbe|globe3d (en volume, à préférer) ou globe|barres|compteur|titre|versus ou un effet appris de la "
            "liste, ...paramètres}}. Jamais sur le moment fort du clip, jamais plus de 2 par vidéo, durée 1,5 à 3 s.")
        total, sans = sans_motion(vids)
        if total >= 3 and sans == total:
            corps[0]["text"] += (f"\nALERTE : aucun des {total} derniers scripts n'a de plan motion design. Dans CE script, place au moins "
                                 "2 plans motion, avec un modèle de la liste ; c'est un défaut que le bot doit corriger lui-même.")
            print(f"  motion : {sans}/{total} derniers scripts sans plan motion → consigne renforcée", flush=True)
        try:
            from .audit_procrastination import consigne as _audit
            corps[0]["text"] += _audit(vids)
        except Exception as ex: print("  audit indisponible :", str(ex)[:100], flush=True)
    if os.environ.get("SQUABOT_VITRINE"):     # 08/12 (créateur) : vidéo vitrine, jamais publiée — tout ce que le moteur sait faire
        corps[0]["text"] += ("\n\nMODE VITRINE (essai non publié) : vidéo d'environ 60 secondes, 22 à 30 plans, une coupe toutes "
            "les 1,5 à 2,5 s. Utilise AU MOINS une fois chaque outil du moteur : clips 𝕏 (plusieurs différents, jamais le même "
            "deux fois), « graphique » (chiffres animés, comparaison de stats), « score », « badge », « vo » avec traduction, "
            "ralenti sur le temps fort, recadrage centré sur l'action, gros titres animés (« texte » court et percutant), "
            "transitions variées, bruitage sur chaque temps fort, et AU MOINS 4 plans motion design : {\"type\": \"motion\", "
            "\"a\": ..., \"motion\": {\"modele\": texte3d|verre|score3d|podium3d|anneau|liquide|pieces|carte3d|orbe|globe3d (en volume, à préférer) ou globe|barres|compteur|titre|versus ou un effet appris, ...paramètres}}. "
            "Chaque phrase dite est MONTRÉE à l'image au même moment.")
    if exp_txt: corps[0]["text"] += "\n\n" + exp_txt
    corps[0]["text"] += (f"\n\nTitres déjà publiés par la chaîne (ne pas répéter l'angle) : {titres_recents}\n\n{schema}")
    sysmsg += ("\n\nCE QUI EST VRAI AUJOURD'HUI (prioritaire sur ta mémoire) :\n" + contexte_du_jour() +
               "\nNe présente jamais comme à venir, rumeur ou fuite ce qui est déjà sorti ou arrivé. Si la matière est périmée, "
               "réponds {\"refus\": \"périmé\"}.")
    messages = [{"role": "system", "content": sysmsg}, {"role": "user", "content": corps}]
    try:                                   # 14/12 (M1-26) : capsule texte pour le banc GEPA, avant Gemini ou la clé API
        from . import capsules
        capsules.garder(cid, creneau, messages, {"theme": compte.get("theme"), "format": "short",
                                                 "sources": [c.get("url") for c in (matiere or {}).get("clips") or [] if isinstance(c, dict)]})
    except Exception as e: print("  capsule de rédaction :", type(e).__name__, flush=True)
    # 09/12 (créateur : « passer par les tâches Gemini en priorité, c'est ce qui marche à 100 % ») : la demande part
    # d'abord dans le Doc Passerelle (Gemini du chat, quotas de l'abonnement) ; la clé API ne prend le relais que si
    # aucune réponse n'est arrivée au bout de PASSERELLE_DELAI minutes (passage suivant du rédacteur).
    if passerelle_dabord and os.environ.get("GOOGLE_PONT_JSON") and not os.environ.get("SQUABOT_VITRINE"):
        try:
            from . import passerelle
            etat = passerelle.attente_ecriture(cid, creneau)
            if etat is None and passerelle.relais_actif() and passerelle.minutes_avant(creneau) > 100:
                # 10/12 (créateur : « remplace Gemini dans la boucle pendant un mois ») : le relais écrit ; un créneau à moins de
                # 100 min n'attend pas (le relais passe une fois par heure) et part tout de suite aux IA disponibles.
                passerelle.demander_script(cid, compte.get("theme"), mode, matiere, creneau, messages); return None
            if etat is None and not passerelle.chat_disponible(cid, creneau):
                print(f"  {cid} {creneau} : clé API (chat saturé ou tour de l'API)", flush=True)
            elif etat is None:
                passerelle.demander_script(cid, compte.get("theme"), mode, matiere, creneau, messages); return None
            if etat == "attend": print(f"  {cid} {creneau} : réponse du conseiller Gemini attendue", flush=True); return None
            print(f"  {cid} {creneau} : pas de réponse de Gemini (chat) à temps → clé API", flush=True)
        except Exception as e: print("  passerelle d'abord :", str(e)[:200], flush=True)
    # 09/12 (créateur : vidéo d'essai sans passer d'abord par la clé API) : la vitrine demande au Gemini du chat et
    # attend sa réponse dans le même atelier (jamais rangée comme vidéo à publier) ; clé API seulement si pas de réponse.
    du_chat = None
    if os.environ.get("SQUABOT_VITRINE") and os.environ.get("GOOGLE_PONT_JSON"):
        try:
            from . import passerelle
            du_chat = passerelle.script_direct(cid, mode, creneau, messages, minutes=10)
        except Exception as e: print("  vitrine par le chat :", str(e)[:200], flush=True)
    moins_pire = None          # 10/12 : vidéo d'essai (jamais publiée) → on garde le brouillon qui a le moins de reproches au lieu d'abandonner
    for essai in range(essais + 1):
        try:
            if du_chat is not None:
                v, qui, du_chat = du_chat, "gemini-chat (passerelle)", None
            else:
                # 10/12 (créateur : « réserver l'API Google à Story2fou ») : les autres chaînes écrivent d'abord avec les IA
                # gratuites ; la clé Google ne sert qu'en dernier recours, quand toutes les autres ont échoué.
                sans_google = None if compte.get("api_google") == "prioritaire" else ("gemini/", "geminipro/")
                vis = (mode != "actu" or bool(matiere.get("clips")))
                try: rep, qui = demander(messages, json_attendu=True, vision=vis, sans=sans_google)
                except RuntimeError:
                    if not sans_google: raise
                    print(f"  {cid} : IA gratuites sans réponse, dernier recours : clé Google", flush=True)
                    rep, qui = demander(messages, json_attendu=True, vision=vis)
                try:
                    from .passerelle import noter_retour
                    noter_retour("api")
                except Exception: pass
                v = extraire_json(rep)
                exclus = []                    # CLIPS-GOULOT-1812@1 : un JSON vide passe au fournisseur suivant, sans compter d'essai
                while isinstance(v, dict) and not (v.get("script") or v.get("plans") or v.get("refus")) and len(exclus) < 4:
                    exclus.append(qui); print(f"  réponse vide de {qui} : fournisseur suivant", flush=True)
                    rep, qui = demander(messages, json_attendu=True, vision=vis, sans=tuple(sans_google or ()) + tuple(exclus))
                    v = extraire_json(rep)
        except ValueError as e:                  # JSON mal formé (IA de repli) : on redemande
            print(f"  JSON illisible, nouvel essai ({e})"[:200], flush=True); continue
        except Exception as e:
            print(f"  écriture impossible ({e})"[:300], flush=True)
            v, qui = secours_sans_cle(cid, matiere, creneau, "panne technique"), "secours sans clé"
            if v is None:
                # 08/12 (créateur) : clé saturée → le conseiller Gemini du chat écrit à la place (Doc Passerelle)
                try:
                    from .passerelle import demander_script, noter_sature
                    if "429" in str(e) or "quota" in str(e).lower() or "épuis" in str(e).lower(): noter_sature("api")
                    demander_script(cid, compte.get("theme"), mode, matiere, creneau, messages)
                except Exception as e2: print("  secours passerelle :", str(e2)[:200], flush=True)
                return None
        if isinstance(v, dict) and not (v.get("script") or v.get("plans") or v.get("refus")):
            vide, qui = secours_sans_cle(cid, matiere, creneau, f"réponse vide de {qui}"), "secours sans clé"
            if vide is None: print("  réponse vide, nouvel essai", flush=True); continue
            v = vide
        if refus_factice(v):                    # 18/12 : {"refus": "reason"} d'un secours = gabarit recopié, pas un refus
            print(f"  refus factice de {qui} ({str(v['refus'])[:20]}), nouvel essai", flush=True); continue
        if v.get("refus"):
            print(f"  refusé par {qui} : {str(v['refus'])[:150]}", flush=True); return None
        v = completer(v, cid, theme, mode, matiere, creneau)
        v["appel"] = tirage
        if exp: v["experience"] = exp
        if cons_v: v["consigne_version"] = cons_v
        from . import preuves, variete_image         # 11/12 : même plateau d'un bout à l'autre → réécrit avant de fabriquer
        for f_ in preuves.reparer_ecran(v, matiere): print("  écran réparé :", f_, flush=True)   # 13/12 : « 35 MÈTRES » affiché
        bloq, cons = qualite.controler(v, autres)
        bloq = list(bloq) + variete_image.a_l_ecriture(v)
        bloq += preuves.a_l_ecriture(v, matiere)     # 13/12 : chiffre, nom ou lieu absent de tout ce qu'il a lu → réécrit
        print(f"  {qui} : « {v.get('titre')} » {len(v['script'].split())} mots, {len(v['plans'])} plans"
              + (f" — à corriger : {bloq}" if bloq else " — OK"), flush=True)
        if bloq and v.get("secours"):
            from . import secours_redaction
            secours_redaction.MOTIF[0] = secours_redaction.AVAL
            print(f"  secours sans clé : {secours_redaction.AVAL} ({len(bloq)} défaut(s))", flush=True)
        if not bloq:
            v["redige_par"] = qui
            if v.get("secours"):                     # REDACTEUR-MUET-1812@1 : créneau réservé, la réponse tardive d'une IA est écartée
                from . import secours_redaction
                secours_redaction.reserver(_rid_creneau(cid, creneau), matiere.get("sujet") or v.get("titre"))
            emballage.tournoi(v, compte, emballage.titres_gagnants(cid))   # écrire cinq titres, garder le meilleur
            return v
        if essai_libre and not any(b.startswith(("aucun plan", "script coupé", "script trop court")) for b in bloq) and (moins_pire is None or len(bloq) < len(moins_pire.get("defauts_script") or [0] * 99)):
            moins_pire = dict(v, redige_par=qui, defauts_script=list(bloq))
        messages += [{"role": "assistant", "content": json.dumps({k: v[k] for k in ("titre", "script", "plans") if k in v}, ensure_ascii=False)[:6000]},
                     {"role": "user", "content": "Corrige ces problèmes et renvoie le JSON complet : " + " ; ".join(bloq)}]
    if moins_pire: print(f"  vidéo d'essai : brouillon gardé malgré {len(moins_pire['defauts_script'])} reproche(s) (jamais publiée)", flush=True)
    return moins_pire


# Garde-fou « action-dite-montree » (05/12, Yamal : « penalty » dit sur le dribble, la frappe dite sur la fête d'après-match).
# Une action de match dite sur un clip dont le post, les paroles et les textes à l'écran n'en parlent pas devient un
# carton animé : on ne la pose jamais sur une autre image.
ACTIONS_VUES = {
    "PENALTY": (("penalty", "penalti", "pénalty", "tir au but"), ("penalty", "penalti", "pénalty", "penal")),
    "LE BUT": (("enroule", "frappe", "reprise", "lucarne", "tête plongeante", "ciseau"), ("but", "goal", "gol", "golazo", "⚽", "frappe", "enroul")),
    "BLESSÉ": (("cuisse", "ischio", "se tient", "blessé", "blessure", "civière", "sort sur"), ("bless", "injur", "lesi", "lésion", "cuisse", "🤕", "civière")),
    "CARTON ROUGE": (("carton rouge", "expulsé", "exclu"), ("rouge", "red card", "roja", "expuls", "🟥")),
}

SPORT = ("match", "foot", "joueur", "arbitre", "ballon", "terrain", "stade", "equipe", "ligue", "coupe du monde",
         "championnat", "attaquant", "defenseur", "gardien", "penalty", "supporter", "entraineur", "mi-temps", "nba", "tennis")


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
    # 07/12 (leçon actions-de-match-seulement : « BLESSÉ » posé sur un sketch bouffe de Frigo Drama) : ces actions sont
    # celles d'un match ; hors d'un script de sport, « se tient », « frappe » ou « exclu » ne sont pas des actions de jeu.
    if not any(re.search(r"(?<![a-z])" + m, _norm_slug(" ".join(lignes) + " " + str(v.get("titre") or ""))) for m in SPORT):
        return v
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


def sous_titres_incrustes(o, mini=4):
    """07/12 (leçon sous-titres-avant-ecriture : 3 vidéos Frigo Drama jetées le même jour pour des sous-titres chinois
    que la veille avait DÉJÀ lus) : nombre de sous-titres incrustés lus sur le clip (0 si moins de `mini`)."""
    import re
    from . import passages
    lus = [str(t.get("texte", "")) for m in (o.get("vu") or {}).get("medias") or [] for t in m.get("textes_ecran") or [] if passages.sous_titre(t)]
    cjk = sum(1 for t in lus if len(passages.CJK.findall(t)) >= 2)
    # un panneau ou un titre incrusté (« 15 Minutes $500 ») revient à l'identique ; un sous-titre change à chaque phrase
    differents = len({re.sub(r"[^a-z0-9]", "", t.lower())[:8] for t in lus})
    return len(lus) if cjk >= mini or differents >= 12 else 0


# 12/12 (leçon sous-titres-plage-par-plage ; créateur : « il y a plein d'outils qui manquent de réflexion propre ») :
# un clip sous-titré n'est plus jeté en entier. Il reste utilisable s'il garde un passage assez long SANS texte de la
# source (nos plans durent 2 à 3 s) ; le rédacteur reçoit ces passages et n'y pose que ses plans.
PLAGE_SANS_TEXTE = 5.0      # s d'affilée sans sous-titre
TOTAL_SANS_TEXTE = 8.0      # ou, en tout, dans des passages d'au moins 3 s


def plages_propres(m):
    """Passages d'une vidéo du clip sans sous-titre de la source et montrables (ni noir ni flou), d'au moins 3 s."""
    from . import passages
    pl = passages.plages_sans_texte(m.get("textes_ecran") or [], m.get("duree"), mini=3.0, lectures=m.get("lectures"))
    pr = (m.get("montrable") or {}).get("propres")
    if pr: pl = [[max(a, c), min(b, d)] for a, b in pl for c, d in pr if min(b, d) - max(a, c) >= 3.0]
    return pl


_EFFACEUR = {}


def _effaceur_pret():
    """Une seule question par passage du rédacteur (la réponse ne change pas en cours de route)."""
    if "pret" not in _EFFACEUR:
        try:
            from . import effaceur_gpu
            _EFFACEUR["pret"] = effaceur_gpu.pret()
        except Exception: _EFFACEUR["pret"] = False
        if _EFFACEUR["pret"]: print("  effaceur sur carte prêt : les clips à sous-titres incrustés seront nettoyés, pas jetés", flush=True)
    return _EFFACEUR["pret"]


def sous_titres_bloquants(o, mini=4):
    """Nombre de sous-titres lus quand le clip en est couvert au point de ne plus rien offrir de propre, sinon 0."""
    n = sous_titres_incrustes(o, mini)
    if not n: return 0
    # 13/12 (leçon sous-titres-effaces-pas-jetes) : la carte de l'effaceur marche (vrai décor ou LaMa, relecture propre) :
    # un clip couvert de sous-titres est nettoyé à la fabrication, il n'est plus jeté à l'écriture.
    if _effaceur_pret(): return 0
    pl = [p for m in (o.get("vu") or {}).get("medias") or [] if m.get("type", "video") == "video" for p in plages_propres(m)]
    if any(b - a >= PLAGE_SANS_TEXTE for a, b in pl) or sum(b - a for a, b in pl) >= TOTAL_SANS_TEXTE: return 0
    return n


# 10/12 (relais : le seul clip proposé à WTF Club était « Je ne parle pas aux chiens de Bolloré… » d'un député sur une chaîne
# d'info) : la règle « jamais de politique » vaut pour toutes les chaînes ; un clip dont la légende ou l'auteur est politique
# n'arrive plus jamais devant un rédacteur.
POLITIQUE = re.compile(r"🗳|\b(d[ée]put[ée]e?s?|ministres?|s[ée]nat(eur|rice)s?(?! d'ottawa)|assembl[ée]e nationale|gouvernement|"
                       r"[ée]lections?|[ée]lecteurs?|pr[ée]sidentielles?|l[ée]gislatives?|municipales|politologue|politique|"
                       r"extr[êe]me[- ]droite|extr[êe]me[- ]gauche|lfi|insoumis\w*|rassemblement national|\brn\b|macron|"
                       r"m[ée]lenchon|le pen|bardella|bollor[ée]|parti socialiste|[ée]lys[ée]e|matignon|motion de censure|"
                       r"vivre[- ]ensemble|immigration|cnews|cour des comptes|financement public|projet de loi|attal|lecornu|panot|villepin|zemmour|sarkozy|in[ée]ligibilit[ée]|"
                       # 12/12 (leçon politique-internationale : mème « Netanyahu has lost power in Israel » proposé à Glitch2fou) :
                       # la politique de TOUS les pays, en français et en anglais
                       # (pas « senators » : les Ottawa Senators sont une équipe de hockey ; pas « la poutine » : un plat)
                       r"s[ée]nats?|parlements?|parliament|premi(er|[èe]re) ministre|prime minister|chef d'[ée]tat|"
                       r"netanyah[ou]u?|isra[ëeé]l\w*|gaza|hamas|hezbollah|sionis\w*|zionis\w*|palestin\w*|(?<!judd )trump|biden|kamala|obama|"
                       r"(?<!la )(?<!une )(?<!de )(?<!ma )(?<!sa )(?<!ta )(?<!cette )poutine(?!\s+(?:maison|au|aux|à|végé|vegan|classique|qu[ée]b))|"
                       r"putin|kremlin|zelensk[iy]+|maison[- ]blanche|white house|republicans?|r[ée]publicains|democrats?|"
                       r"d[ée]mocrates|regime change|changement de r[ée]gime|crimes? de guerre|war crimes?|g[ée]nocides?|coup d'[ée]tat)\b", re.I)


def sans_politique(clips):
    garde = []
    for o in clips or []:
        post = (o.get("vu") or {}).get("post") or {}
        t = f"{post.get('texte') or ''} {o.get('texte') or ''}"
        m = POLITIQUE.search(t)
        if m: print(f"  clip écarté : politique (« {m.group(0)} ») — {o.get('url', '')}", flush=True)
        else: garde.append(o)
    return garde


def sans_compilation(clips):
    """07/12 (leçon clip-pas-compilation) : un clip regardé de plus de DUREE_MAX_CLIP n'est jamais proposé (le rédacteur
    gardait une compilation de 7 min trois fois de suite et laissait le créneau Frigo Drama vide)."""
    from .x import DUREE_MAX_CLIP
    garde = []
    for o in clips or []:
        d = max([m.get("duree") or 0 for m in (o.get("vu") or {}).get("medias") or [] if m.get("type", "video") == "video"] or [0])
        st = sous_titres_bloquants(o)
        if d > DUREE_MAX_CLIP: print(f"  clip écarté : vidéo de {d / 60:.0f} min (compilation) — {o.get('url', '')}", flush=True)
        elif st: print(f"  clip écarté : sous-titres incrustés partout ({st} lus, aucun passage de {PLAGE_SANS_TEXTE:g} s sans texte) — {o.get('url', '')}", flush=True)
        else: garde.append(o)
    try:                                     # 11/12 : le même extrait reposté sous un autre lien n'est pas un nouveau clip
        from . import reprise
        garde = reprise.sans_reprise(garde, deja_utilises(videos()))
    except Exception as e: print("  reprise : contrôle impossible", str(e)[:100], flush=True)
    return sans_politique(garde)


def _est_appel(l):
    """Une phrase d'appel à l'action (« commente » seul compte seulement en tête de phrase ou « en commentaire »)."""
    from .qualite import APPELS
    m = [x.group(0).lower() for x in APPELS.finditer(l)]
    if not m: return False
    if all(x == "commente" for x in m): return bool(re.match(r"\s*commente\b", l, re.I) or re.search(r"en commentaire", l, re.I))
    return True


def appel_a_la_fin(v):
    """13/12 (leçon appel-a-la-fin : « missile de Matić », « Abonne-toi » au milieu puis à la fin). 14/12 (créateur, option
    de Gemini, leçon appel-jamais-dit) : plus AUCUNE action dite à voix haute, le bouton s'anime seul en silence et la fin
    est une question de débat. Chaque phrase d'appel est retirée (avec ses plans) ; « dis-moi en commentaire : … ? » garde
    sa question. → nombre de phrases retirées ou nettoyées."""
    lignes = [l for l in str(v.get("script") or "").split("\n") if l.strip()]
    if len(lignes) < 3: return 0
    n, neuves, retirees, questions = 0, [], [], []
    for l in lignes:
        garde = []
        for ph in re.findall(r"[^.!?…]+[.!?…]*\s*", l):
            if not (_est_appel(ph) or re.search(r"(?i)\ben\s+commentaires?\b", ph)): garde.append(ph); continue
            q = re.sub(r"(?i)\b(dis|dites|r[ée]ponds?)[- ](moi|le|nous)\s+en\s+commentaires?\s*[:,]?\s*|\s*en\s+commentaires?\b", "", ph)
            n += 1
            if "?" in q and not _est_appel(q):
                q = q.strip(); q = q[:1].upper() + q[1:]; garde.append(q + " "); questions.append((ph, q))
            else: retirees.append(ph)
        nl = "".join(garde).strip()
        if nl: neuves.append(nl)
    if not n or len(neuves) < 2: return 0
    from .voix import _norm
    debuts = [[x for x in (_norm(m) for m in ph.split()) if x][:3] for ph in retirees]
    def retire(p):
        a = [x for x in (_norm(m) for m in str(p.get("a", "")).split()) if x][:3]
        return any(d and a[:len(d)] == d[:len(a)] and a for d in debuts)
    if v.get("plans"): v["plans"] = [p for p in v["plans"] if not (isinstance(p, dict) and retire(p))]
    # 14/12 (Vinícius) : la question gardée devient la DERNIÈRE phrase, son plan suit avec son vrai début
    mots = lambda t: [_norm(w) for w in re.findall(r"[^\W_]+", str(t))][:3]
    for ph, q in questions:
        if q in neuves:
            neuves.remove(q); neuves.append(q)
            d = mots(ph)
            for k, p in enumerate(list(v.get("plans") or [])):
                a = mots(p.get("a", "")) if isinstance(p, dict) else []
                if a and d and a[:len(d)] == d[:len(a)]:
                    p["a"] = " ".join(q.split()[:3]); v["plans"].append(v["plans"].pop(k)); break
    v["script"] = "\n".join(neuves)
    print(f"  appel à l'action retiré de la voix ({n} phrase(s)) : le bouton s'anime en silence", flush=True)
    return n

def _mots_clip(texte):
    return " ".join(re.findall(r"[^\W_]+", _nom(str(texte or ""))))


def _noms_de_la_video(v, matiere):
    """Noms propres de la vidéo : mots à majuscule du titre (le premier aussi, sauf mot courant) et du script (5 lettres et plus, sauf en début de phrase),
    plus les personnes du dossier et leurs alias."""
    noms = set()
    titre = str(v.get("titre") or "")
    from squabot.qualite import MOTS_TITRE_COMMUNS
    for k, m in enumerate(re.finditer(r"[\w'’-]+", titre)):
        mot = m.group()
        premier = not k and mot[:1].isupper() and len(mot) >= 3 and _mots_clip(mot) not in MOTS_TITRE_COMMUNS
        if premier or (k and mot[:1].isupper() and len(mot) >= 3) or (len(mot) >= 2 and mot.isupper()):
            noms.add(_mots_clip(mot))                              # le sigle en tête compte (« UFC : … »)
    script = v.get("script") or " ".join(str(p.get("texte") or "") for p in v.get("plans") or [])
    for phrase in re.split(r"[.!?…:\n]+", script):
        for k, m in enumerate(re.finditer(r"[\w'’-]+", phrase)):
            # 15/12 (Vinícius) : un nom court venu du seul script (« Real », « Lens ») est ambigu → ignoré
            if k and m.group()[:1].isupper() and len(m.group()) >= 5: noms.add(_mots_clip(m.group()))
    for p in (matiere.get("dossier") or {}).get("personnes") or v.get("personnes") or []:
        if isinstance(p, dict):
            noms.update(_mots_clip(x) for x in [p.get("nom"), *(p.get("alias") or [])] if x)
    return {n for n in noms if n}


def _pseudos_du_clip(clip):
    vu = clip.get("vu") or {}
    post = vu.get("post") or {}
    champs = [o.get(k) for o in (clip, post) for k in ("auteur", "compte")]
    compte = re.search(r"/(?:@)?([^/]+)/(?:status|video)/", clip.get("url") or "")
    if compte: champs.append(compte[1])
    return champs


def _texte_du_clip(clip):
    vu = clip.get("vu") or {}
    post = vu.get("post") or {}
    champs = [clip.get("texte"), post.get("texte"), *_pseudos_du_clip(clip)]
    for media in [clip, vu, *(vu.get("medias") or [])]:
        for cle in ("paroles", "textes_ecran", "transcription"):
            lignes = media.get(cle) or []
            if isinstance(lignes, str): lignes = [lignes]
            champs.append(" ".join(str(p.get("texte", "") if isinstance(p, dict) else p) for p in lignes))
    return " | ".join(_mots_clip(c) for c in champs if c)


def _clip_hors_sujet(clip, noms):
    """14/12 : hors sujet seulement si le clip a du texte et ne cite AUCUN nom de la vidéo (un pseudo qui contient
    le nom compte : @JeanDupontHQ). Un clip sans texte n'est pas une preuve : on le garde."""
    texte = _texte_du_clip(clip)
    mots = set(texte.replace("|", " ").split())
    if len(mots) < 3 or not noms: return False
    pseudos = [_mots_clip(p).replace(" ", "") for p in _pseudos_du_clip(clip) if p]
    for n in noms:
        if re.search(rf"\b{re.escape(n)}\b", texte): return False
        if len(n) >= 4 and any(n.replace(" ", "") in p for p in pseudos): return False
    return True


def _filtrer_clips(v, matiere):
    """Un clip retenu qui ne cite aucun nom de la vidéo est retiré (jamais remplacé par un autre) ; s'il n'en reste
    aucun, le créneau est refusé et réécrit."""
    retenus = {w["x"] for p in v["plans"] for w in p.get("visuels") or [] if w.get("x")}
    if not retenus: return matiere
    noms = _noms_de_la_video(v, matiere)
    clips = [c for c in matiere.get("clips", []) if c["url"] in retenus]
    refuses = {c["url"] for c in clips if _clip_hors_sujet(c, noms)} | (retenus - {c["url"] for c in clips})
    if not refuses: return matiere
    for p in v["plans"]:
        if not p.get("visuels"): continue
        p["visuels"] = [w for w in p["visuels"] if w.get("x") not in refuses]
        if not p["visuels"]:
            p.update(type="titre", grand=p.get("texte") or p["a"])
    if not retenus - refuses: v["refus"] = "clip sans rapport avec le sujet"
    return {**matiere, "clips": [c for c in matiere.get("clips", []) if c["url"] not in refuses]}


_NEG = r"(pas(?! mal)|jamais|rien|personne|aucun|aucune)"
_VOY = "aeiouyhéèêàâîôûAEIOUYHÉÈÊÀÂÎÔÛ"


def _ne(v):
    return ("n'" if v[:1] in _VOY else "ne ") + v


def _negation_texte(s):
    s = re.sub(r"\b([Cc])'est (pas|jamais)\b(?! mal)", lambda m: f"{m.group(1)}e n'est {m.group(2)}", s)
    s = re.sub(r"(^|[^'\w])([Yy]) a (pas|plus|jamais|rien|personne)\b",
               lambda m: f"{m.group(1)}{'I' if m.group(2) == 'Y' else 'i'}l n'y a {m.group(3)}", s)
    s = re.sub(r"\b([Jj])'(\w+) " + _NEG + r"\b", lambda m: f"{m.group(1)}e n'{m.group(2)} {m.group(3)}", s)
    obj = ("ne", "n", "en", "y", "le", "la", "les", "lui", "leur", "se", "me", "te")
    s = re.sub(r"\b(je|tu|il|elle|on|nous|vous|ils|elles) (\w+) " + _NEG + r"\b",
               lambda m: m.group(0) if m.group(2).lower() in obj else f"{m.group(1)} {_ne(m.group(2))} {m.group(3)}", s, flags=re.I)
    return re.sub(r"\b(je|tu|il|elle|on|ils|elles) (peut|peux|veut|veux|sait|sais|joue|joues|jouent|répond|marque|existe|arrive) plus\b",
                  lambda m: f"{m.group(1)} {_ne(m.group(2))} plus", s, flags=re.I)


def negation_complete(v):
    """14/12 (leçon negation-complete, Gemini sur la chaîne foot : « il peut plus bricoler ») : sans « ne », la voix lit
    « peut plus » comme « davantage ». Le « ne » est remis dans le script et dans les mots « a » des plans (mêmes mots).
    « c'est plus simple » et « pas mal » ne sont pas des négations. → nombre de phrases corrigées."""
    lignes = str(v.get("script") or "").split("\n")
    neuves = [_negation_texte(l) for l in lignes]
    n = sum(a != b for a, b in zip(lignes, neuves))
    if n:
        v["script"] = "\n".join(neuves)
        for p in v.get("plans") or []:
            if isinstance(p, dict) and p.get("a"): p["a"] = _negation_texte(str(p["a"]))
        print(f"  négation complétée (« ne ») dans {n} phrase(s)", flush=True)
    return n


def mots_perdus(livre, garde, seuil=0.9):
    """18/12 (SCRIPT-ANCRES-1812) : → [défaut] si les plans gardés portent moins de `seuil` des mots de texte livrés dans les
    plans (un lecteur qui jette des plans en silence ne fait plus passer une fiche tronquée)."""
    # seuls les plans livrés SANS ancre portent la narration dans « texte » ; avec une ancre, « texte » est un mot à l'écran
    # (un plan « ABONNE-TOI » hors script retiré n'est pas une perte : fiche 2026-12-16 Pereira)
    narr = [str(p.get("texte") or "") for p in (livre.get("plans") or []) if isinstance(p, dict) and not p.get("a")]
    tot = sum(len(t.split()) for t in narr)
    restes = [str(p.get("texte") or "") for p in (garde.get("plans") or []) if isinstance(p, dict)]
    kept = sum(len(t.split()) for t in narr if t in restes)
    if tot and kept < seuil * tot:
        return [f"plans perdus à la lecture : {kept} mots gardés sur {tot} mots livrés (moins de {int(seuil * 100)} %)"]
    return []


def completer(v, cid, theme, mode, matiere, creneau):
    """Champs fixes, nettoyage des plans (mots « a » retrouvés dans le script, débuts des clips dans la durée)."""
    from .voix import _norm
    script = "\n".join(l.strip() for l in str(v.get("script") or "").split("\n") if l.strip())
    v["script"] = script
    if appel_a_la_fin(v): script = v["script"]     # leçon appel-a-la-fin
    if negation_complete(v): script = v["script"]  # leçon negation-complete
    # 13/12 (leçon plan-a-ponctuation) : « Verdict : resté » — le « : » isolé n'est pas un mot ; le garder dans la liste
    # faisait rater « a » et le plan était retiré en silence (plan voisin de 11 s, chevauchement bloquant).
    mots = [x for x in (_norm(m) for m in script.split()) if x]
    plans, pos = [], 0
    durees = {o["url"]: ((o.get("vu") or {}).get("medias") or [{}])[0].get("duree") or 60 for o in matiere.get("clips", [])}
    for k, p in enumerate(v.get("plans") or []):
        if not isinstance(p, dict): continue
        cible = [_norm(x) for x in str(p.get("a", "")).split() if _norm(x)][:4]
        if not cible and p.get("texte"):            # 18/12 (SCRIPT-ANCRES-1812) : plan livré sans ancre → placé par son texte
            cible = [_norm(x) for x in str(p["texte"]).split() if _norm(x)][:4]
            if cible: p["a"] = " ".join(str(p["texte"]).split()[:len(cible)])
        j = next((i for i in range(pos, len(mots)) if cible and mots[i:i + len(cible)] == cible), None)
        if k == 0 and j is None: j = 0; p["a"] = " ".join(script.split()[:3])
        if j is None: continue
        if plans and j == pos and k: continue
        pos = j
        for w in p.get("visuels") or []:
            if w.get("x"):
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
    matiere = _filtrer_clips(v, matiere)
    from . import motion3d as _m3
    _ret = _m3.chiffres_inventes(v, json.dumps(matiere, ensure_ascii=False, default=str))      # leçon chiffre-montre-chiffre-dit
    if _ret: print(f"  plans motion retirés (chiffres ni dits ni sourcés) : {_ret}", flush=True)
    if matiere.get("clips"): actions_sans_image(v, {o["url"]: o.get("vu") or {} for o in matiere["clips"]})
    v.update({"compte": cid, "date_prevue": creneau, "statut": "refuse" if v.get("refus") else "a_fabriquer", "format": "short",
              # leçon theme-de-la-video : chaque vidéo note le thème pour lequel elle est écrite (le relais l'oubliait)
              "theme": config.comptes().get(cid, {}).get("theme") or v.get("theme"),
              "niveau": theme.get("niveau", "tout-public"),
              "verite": theme.get("verite", "virale-non-verifiee") if mode == "actu" else "virale-non-verifiee"})
    _pers = (matiere.get("dossier") or {}).get("personnes")      # 11/12 : les personnes du dossier → portraits à l'écran (portraits.py)
    if _pers and not v.get("personnes"): v["personnes"] = _pers
    from . import actu_sortie
    v.pop("fraicheur_avant", None)  # jamais fourni par le modèle
    if mode != "actu": actu_sortie.developper(v, {})
    if mode == "actu":
        maintenant = dt.datetime.now(dt.timezone.utc)
        registre_actu = actu_sortie.catalogue(config.RACINE)
        e = actu_sortie.trouver(registre_actu, cid, matiere.get("sujet", ""), asof=maintenant)
        actu_sortie.developper(v, e)
        d = actu_sortie.instant(v.get("date_evenement"))
        if d and d <= maintenant:
            h = (maintenant - d).total_seconds() / 3600
            v["fraicheur_avant"] = "H12" if h < 12 else "H24" if h < 24 else "H48" if h < 48 else "plus_ancien"
        requete = actu_sortie.seo(registre_actu, cid, matiere.get("sujet", ""), maintenant)
        if requete: v["requete_recherche"] = requete
    if mode == "actu":
        v["sources"] = [a["lien"] for a in matiere["articles"]] + [o["url"] for o in matiere.get("clips", [])]
        # 19/12 (leçon fait-prouve-par-source-datee) : chaque article garde sa date et son titre ; une actualité sans source
        # datée qui confirme le fait (qui, quoi, quand) est refusée ici, le créneau prend un autre sujet
        v["sources_datees"] = [{"lien": a["lien"], "titre": str(a.get("titre") or "")[:200], "date": a.get("date")}
                               for a in matiere["articles"] if a.get("lien")]
        v.setdefault("ecrite_le", dt.datetime.now(PARIS).isoformat(timespec="minutes"))
        _fait = actu_sortie.verifier_fait(v)
        if _fait and actu_sortie.mode_fait() == "observer": v["fait_non_prouve"] = _fait
        elif _fait and not v.get("refus"): v.update(refus=_fait, statut="refuse")
    else:
        v["sources"] = [o["url"] for o in matiere["clips"]]
        if mode == "clip" and len(script.split()) < 65 and max(durees.values() or [60]) < 25: v["court"] = True
    if v.get("forme") not in qualite.STRATEGIE["formats"]: v["forme"] = "actu" if mode == "actu" else "recit"
    if isinstance(v.get("miniature"), dict): v["miniature"].setdefault("plans", [0, 1])
    fmt = (matiere or {}).get("_format_rdv") if isinstance(matiere, dict) else None
    if fmt:
        from . import formats_rdv
        formats_rdv.marquer(v, fmt)
    from . import auteurs                           # AUDIT-4PORTES-1812@1 : source_type de chaque clip monté
    auteurs.marquer_sources(v)
    jour = creneau[:10]
    slug = re.sub(r"[^a-z0-9]+", "-", _norm_slug(v.get("titre") or "video"))[:40].strip("-")
    v["id"] = f"{jour}-{slug}"
    return v


_FREQ = {}


def _frequences():
    """Veille 𝕏 récente : dans combien de posts chaque mot apparaît (préfixes de 5 lettres, sans accents), et les mots
    déjà lus en minuscules (donc des mots courants, pas des noms)."""
    if "df" not in _FREQ:
        df, bas, n, hors_dieses, entiers_bas = {}, set(), 0, set(), {}
        for fx in sorted((config.RACINE / "data" / "x").glob("20*.json"))[-8:]:
            try: posts = json.loads(fx.read_text())
            except Exception: continue
            for p in posts:
                n += 1; t = str(p.get("texte") or "")
                for m in {w[:5] for w in re.findall(r"\w{3,}", _norm_slug(t))}: df[m] = df.get(m, 0) + 1
                bas |= {_norm_slug(w) for w in re.findall(r"\b[a-zà-ÿ][\w'’-]{2,}", t)}
                # hors mots-dièses et pseudos (« #mbappe » n'en fait pas un mot courant) : pour les noms de famille
                hors_dieses |= {_nom(w)[:5] for w in re.findall(r"(?<![#@\w])[a-zà-ÿ][\w'’-]{2,}", t)}
                # 13/12 (leçon titre-anglais-pas-des-noms) : mots entiers lus en minuscules hors liens, dièses et pseudos
                for w in {_norm_slug(w) for w in re.findall(r"(?<![#@\w./-])[a-zà-ÿ][\w'’]{2,}", re.sub(r"https?://\S+", " ", t))}:
                    entiers_bas[w] = entiers_bas.get(w, 0) + 1
        _FREQ["df"], _FREQ["bas"], _FREQ["n"], _FREQ["minuscules"] = df, bas, n, hors_dieses
        _FREQ["courants"] = {w for w, k in entiers_bas.items() if k >= 3}   # lu en minuscules dans 3 posts ou plus
    return _FREQ["df"], _FREQ["bas"], _FREQ["n"]


class NomsSujet(set):
    """Les noms d'un sujet (préfixes de 5 lettres), avec leurs groupes : des mots à majuscule qui se suivent forment UN
    nom (« Villa des Cœurs Brisés », « Lamine Yamal »). `du_sujet` : les groupes lus dans la ligne du sujet elle-même ;
    `nom_de_famille` : le dernier mot du groupe suffit à le reconnaître (jamais lu en minuscules : « Mbappé », « Diaz »)."""
    groupes, du_sujet, nom_de_famille, entiers = (), frozenset(), frozenset(), {}


def meme_mot(cle, entiers, lus_mots):
    """13/12 (leçon cinq-lettres-pas-un-nom : la pub UFC « Experience Dune: Part Three » livrée à Frigo Drama pour la
    téléréalité « Fallout Shelter: The Experiment » — « exper » = « exper ») : un nom du sujet est lu dans le clip si un
    mot lu commence pareil ET que l'un prolonge l'autre (« Japon » / « japonais ») ou qu'ils partagent 7 lettres
    (« Barcelone » / « Barcelona ») ; « Experiment » / « Experience » n'en partagent que 6."""
    pleins = (entiers or {}).get(cle)
    if not pleins: return any(w[:5] == cle for w in lus_mots)
    for w in lus_mots:
        if w[:5] != cle: continue
        for p_ in pleins:
            court, long_ = sorted((p_, w), key=len)
            if long_.startswith(court) or len(os.path.commonprefix([p_, w])) >= 7: return True
    return False


LIANTS_NOM = {"de", "des", "du", "la", "le", "les", "of", "the", "et", "and", "del", "da", "di", "van", "von", "y", "el",
              "do", "un", "une", "au", "aux"}


def _nom(w):
    return _norm_slug(w).replace("œ", "oe").replace("æ", "ae")


def mots_distinctifs(sujet, arts=()):
    """Les mots qui désignent CE sujet : noms propres et sigles du sujet et des titres d'articles (« NBA », « Lanier »,
    « Emirates »). Un mot qu'on lit aussi en minuscules dans la veille (« Les », « Financement », « Quand ») ou qui revient
    dans plus d'un post sur vingt (« FLASH », « Ligue ») ne distingue aucun sujet.
    12/12 (leçon prenom-seul-pas-un-sujet : « La Villa des Cœurs Brisés » livré avec un After Foot sur le PSG, relié par
    « Kevin » — l'ex de Manon / Kevin Diaz — et « Villa » — Aston Villa) : on garde aussi les GROUPES de noms (un nom en
    plusieurs mots compte en entier, même fait de mots courants) et ceux du sujet lui-même ; voir rapport."""
    df, bas, n = _frequences()
    noms, larges, groupes, entiers = set(), set(), [], {}
    for ti, t in enumerate([sujet] + [a.get("titre", "") for a in list(arts or ())[:3]]):
        for bout in re.split(r"[:|.!?–—«»]", str(t)):
            groupe, fin = [], None
            for k, m in enumerate(re.finditer(r"[\w'’-]+", bout)):
                colle = fin is not None and not bout[fin:m.start()].strip()      # rien entre les deux mots (ni virgule ni « & »)
                fin, w = m.end(), re.sub(r"^[ldjnsLDJNS]['’]", "", m.group(0))   # « l'Emirates » → « Emirates »
                liant = w.lower() in LIANTS_NOM
                if groupe and (not colle or not (w[:1].isupper() or liant)):
                    groupes.append((ti, groupe)); groupe = []
                if len(w) < 3 or not w[0].isupper(): continue
                if not liant: groupe.append(_nom(w)[:5]); entiers.setdefault(_nom(w)[:5], set()).add(_nom(w))
                nu = _norm_slug(w)
                if df.get(nu[:5], 0) > max(3, 0.05 * n): continue
                if not mot_courant(nu, bas): noms.add(_nom(w)[:5])
                # repli : sigle (« NBA », lu aussi en « #nba ») ou majuscule en cours de phrase (« la Cour des comptes »)
                if w.isupper() or k > 0: larges.add(_nom(w)[:5])
            if groupe: groupes.append((ti, groupe))
    out = NomsSujet(noms or larges)
    vus = {}                                   # groupe → lu dans la ligne du sujet ?
    for ti, g in groupes:
        g = tuple(dict.fromkeys(g))
        vus[g] = vus.get(g, False) or ti == 0
    # un groupe contenu dans un plus grand est le même nom (« Villa » dans « Villa des Cœurs Brisés », « Real » du sujet
    # dans « Real Madrid » d'un article) ; puis un mot seul ne compte que s'il distingue le sujet
    for g in sorted(vus, key=len):
        plus = [h for h in vus if h != g and set(g) < set(h)]
        if plus:
            if vus[g]: vus[plus[0]] = True
            del vus[g]
    vus = {g: v for g, v in vus.items() if len(g) > 1 or g[0] in out}
    out.groupes = tuple(vus)
    out.entiers = entiers                      # leçon cinq-lettres-pas-un-nom
    out.du_sujet = frozenset(i for i, g in enumerate(out.groupes) if vus[g])
    minuscules = _FREQ.get("minuscules", set())
    out.nom_de_famille = frozenset(i for i, g in enumerate(out.groupes) if len(g) > 1 and g[-1] not in minuscules)
    return out


def en_rapport(sujet, arts, clips):
    """10/12 (relais : sujet « meilleures actions de la saison NBA » livré avec 4 clips de foot et d'e-sport ; « finances
    publiques du sport » avec un Rennes-Brest) : un clip n'accompagne un sujet d'actu que si sa légende, son auteur ou ses
    paroles contiennent au moins un mot qui désigne ce sujet. Les mots communs à tout le sport ne comptent pas."""
    mots = mots_distinctifs(sujet, arts)
    if not mots: return list(clips or [])
    garde = []
    for o in clips or []:
        if rapport(mots, o): garde.append(o)
        else: print(f"  clip écarté : sans rapport avec « {str(sujet)[:50]} » — {o.get('url', '')}", flush=True)
    return garde


def rapport(mots, o):
    """Un clip est-il en rapport avec le sujet ? Tout ce que le bot sait du clip : légende, auteur, paroles, textes lus à
    l'écran, compréhension (une légende réduite à un émoji n'écarte pas le but de Yamal : le score et les noms sont à
    l'image). Sans mot distinctif, tout clip est en rapport."""
    if not mots: return True
    t = " ".join([str(o.get("texte") or ""), str(o.get("auteur") or ""), json.dumps(o.get("vu") or {}, ensure_ascii=False)[:60000]])
    lus_mots = set(re.findall(r"\w{3,}", _nom(t)))
    lus = {w[:5] for w in lus_mots}
    groupes = getattr(mots, "groupes", ())
    if not groupes: return bool(mots & lus)
    ent = getattr(mots, "entiers", {})
    # 12/12 (leçon prenom-seul-pas-un-sujet) : un nom en plusieurs mots est vu par deux de ses mots, ou par son dernier
    # s'il ne s'écrit jamais en minuscules (« Mbappé » pour « Kylian Mbappé » ; « Villa » seul n'est pas « Villa des Cœurs
    # Brisés ») ; et il faut un nom du sujet lui-même, ou deux noms différents des articles (« Kevin » seul : n'importe
    # quel Kevin).
    trouves = {i for i, g in enumerate(groupes)
               if (meme_mot(g[0], ent, lus_mots) if len(g) == 1
                   else len(set(g) & lus) >= 2 or (i in mots.nom_de_famille and meme_mot(g[-1], ent, lus_mots)))}
    if trouves & mots.du_sujet: return True
    return len(trouves) >= (2 if mots.du_sujet else 1)


def autre_sujet(mots, o):
    """12/12 (leçon legende-d-un-autre-sujet : pour « 007 First Light », Glitch2fou a téléchargé et regardé des clips de
    l'UFC et de DailyLoud — planche, paroles, intérêt — avant de les jeter « sans rapport » : des minutes perdues par
    sujet). Une légende qui nomme au moins deux autres personnes ou choses et aucun nom du sujet parle d'un autre
    événement : écartée avant le téléchargement. Une légende vide, un émoji ou une phrase sans nom propre ne disent
    rien : ce clip-là est regardé. → les autres noms lus, ou "" pour regarder le clip."""
    if not mots or rapport(mots, {"texte": o.get("texte"), "auteur": o.get("auteur")}): return ""
    _frequences()
    connus = set(mots) | {m for g in getattr(mots, "groupes", ()) for m in g}
    minuscules, autres = _FREQ.get("minuscules", set()), []
    for m in re.finditer(r"(?<![#@\w])[A-ZÀ-Ý][\w'’-]{2,}", str(o.get("texte") or "")):
        w = re.sub(r"^[LDJNS]['’]", "", m.group(0))
        k = _nom(w)[:5]
        if len(w) >= 3 and w.lower() not in LIANTS_NOM and k not in minuscules and k not in connus and k not in autres:
            autres.append(k)
    return ", ".join(autres[:4]) if len(autres) >= 2 else ""


def trier_clip(o, mots, quand, sujet=""):
    """12/12 (leçon trier-avant-comprendre) : le tri bon marché d'un clip, au moment où l'analyse le permet.
    quand="textes" (textes de l'image lus) : sous-titres incrustés. quand="avant" (paroles et réponses lues, avant la
    compréhension) : sans rapport avec le sujet. → raison d'écarter le clip, ou None."""
    st = sous_titres_bloquants(o)
    if st: return f"sous-titres incrustés partout ({st} lus, aucun passage de {PLAGE_SANS_TEXTE:g} s sans texte)"
    if quand != "textes" and not rapport(mots, o): return f"sans rapport avec « {str(sujet)[:50]} »"
    return None


def _norm_slug(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def matiere_suffisante(theme, clips, duree_mini=12.0):
    """10/12 (relais : deux demandes Glitch2fou refusées — un seul clip de 21 s alors que la chaîne en exige deux, un mème
    de 5 s impossible à tenir 25 s sans boucler) : le thème dit combien de clips différents il faut (`clips_mini`) et la
    matière doit durer assez. → "" si elle suffit, sinon la raison (le rédacteur passe au sujet suivant sans rien demander)."""
    n = int((theme or {}).get("clips_mini") or 1)
    durees = [float(m.get("duree") or 0) for o in clips for m in (o.get("vu") or {}).get("medias", []) if m.get("type") == "video"]
    duree = sum(durees)
    if len(clips) < n: return f"{len(clips)} clip(s) en rapport, la chaîne en exige {n}"
    if durees and all(durees) and duree < duree_mini:                      # une durée inconnue n'est pas une durée trop courte
        return f"{duree:.0f} s d'images en tout, il en faut {duree_mini:.0f}"
    return ""


def mode_de(cid, theme):
    """`redaction:` du thème (clip, compil, actu) ; sinon : clips réels si le thème refuse l'IA, actu sinon."""
    return theme.get("redaction") or ("clip" if theme.get("images_ia") is False else "actu")


def limites_atteintes(cid, theme, vids):
    """Motifs des limites du thème déjà atteintes sur les dernières vidéos de la chaîne (même calcul que le contrôle)."""
    out = []
    vivants = sorted((a for a in vids if a.get("compte") == cid and a.get("statut") not in ("rejete", "perimee", "remplacee")),
                     key=lambda a: str(a.get("date_prevue") or ""))
    for lim in theme.get("limites") or []:
        sur, mx = int(lim.get("sur", 5)), int(lim.get("max", 1))
        recents = vivants[-(sur - 1):] if sur > 1 else []
        n = sum(1 for a in recents if re.search(lim["motif"], f"{a.get('titre', '')} {(a.get('script') or '')[:300]}", re.I))
        if n >= mx: out.append(lim["motif"])
    return out


def trier_avant_ecriture(cid, theme, vids, sujets, clips):
    """06/12 (créateur : « le quota sature vite » ; 2 scripts sur 3 jetés, dont beaucoup pour une limite du thème) :
    ce que le contrôle refuserait à coup sûr est écarté AVANT d'écrire (zéro appel d'IA gaspillé), et les sujets
    « peu prioritaires » du thème passent en dernier (créateur : « GTA, c'est pas interdit, mais pas une priorité »).
    Leçon trier-avant-ecrire."""
    def txt(x): return x if isinstance(x, str) else str(x.get("texte") or "")
    bloque = [re.compile(m, re.I) for m in limites_atteintes(cid, theme, vids)]
    if theme.get("titre_interdit"): bloque.append(re.compile(theme["titre_interdit"], re.I))
    bas = [re.compile(m, re.I) for m in theme.get("peu_prioritaire") or []]
    def garder(x): return not any(r.search(txt(x)) for r in bloque)
    def rang(x): return 1 if any(r.search(txt(x)) for r in bas) else 0
    s2 = sorted([x for x in sujets if garder(x)], key=rang)            # tri stable : l'ordre du palmarès est gardé
    c2 = sorted([x for x in clips if garder(x)], key=rang)
    if len(s2) < len(sujets) or len(c2) < len(clips):
        print(f"  {len(sujets) - len(s2) + len(clips) - len(c2)} sujet(s) écarté(s) avant écriture (limite du thème atteinte)", flush=True)
    return s2, c2


def jeter_hors_theme(vids):
    """12/12 (WTF Club passée au multisport : un script d'animal écrit après le changement occupait le créneau du
    lendemain et n'aurait été refusé qu'au moment de publier → jour vide). Avant de compter les créneaux, le stock pas
    encore envoyé repasse les règles de sujet de sa chaîne ; ce qui rate est jeté et le créneau se réécrit tout de suite
    (règle 2, leçon stock-au-theme-du-jour)."""
    from . import qualite
    jetes = []
    for v in vids:
        if v.get("statut") not in ("a_fabriquer", "prete", "a_valider") or v.get("youtube_id") or v.get("statut_force"): continue
        try: motifs = qualite.hors_theme(v)
        except Exception as e:
            print(f"  {v.get('id')} : règles de sujet illisibles ({str(e)[:80]})", flush=True); continue
        if not motifs: continue
        from . import verdict                      # 13/12 : le décideur unique tranche (leçon decideur-unique)
        action = verdict.jeter(v, "règles de sujet d'aujourd'hui (avant de compter les créneaux) : " + " ; ".join(motifs),
                               "redaction", script_seul=v.get("statut") == "a_fabriquer")
        f = config.RACINE / "data" / "videos" / str(v.get("id")) / "video.json"
        if f.exists(): f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
        if action != "rejete": continue
        jetes.append(v.get("id")); print(f"  {v.get('id')} jetée : {v['rejet'][:150]}", flush=True)
    return jetes


CLIP_SOURCE = re.compile(r"//(www\.|mobile\.|m\.|vm\.)?(x|twitter|tiktok|instagram|reddit)\.com/|//v\.redd\.it/")


def jeter_clips_perdus(vids):
    """12/12 (leçon panne-x-sans-clips-x) : compte 𝕏 suspendu → un script pas encore fabriqué dont TOUS les clips sont
    sur 𝕏 et absents de la réserve ne pourra jamais être monté (la fabrique perdrait 20 min pour une vidéo sans images).
    Il est jeté avant de compter les créneaux et le créneau se réécrit tout de suite (règle 2)."""
    from . import x as _x
    panne = _x.compte_ko()
    if not panne: return []
    jetes = []
    for v in vids:
        if v.get("statut") != "a_fabriquer" or v.get("youtube_id") or v.get("statut_force"): continue
        clips = [u for u in v.get("sources") or [] if CLIP_SOURCE.search(str(u))]
        perdus = [u for u in clips if _x.clip_perdu(u, panne)]
        if not perdus or len(perdus) < len(clips): continue
        from . import verdict                      # 13/12 : impossible à fabriquer → jetée par le décideur unique
        verdict.jeter(v, f"clip(s) 𝕏 intéléchargeable(s) : compte suspendu depuis {panne.get('depuis')} UTC et "
                         f"{len(perdus)} clip(s) absent(s) de la réserve (avant de compter les créneaux)", "redaction")
        f = config.RACINE / "data" / "videos" / str(v.get("id")) / "video.json"
        if f.exists(): f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
        jetes.append(v.get("id")); print(f"  {v.get('id')} jetée : {v['rejet'][:150]}", flush=True)
    return jetes


def _deja_refuse(t, refusee):
    """Leçon refus-meme-evenement : même sujet refusé sous un autre titre, ou gala numéroté refusé comme périmé."""
    try:
        from . import passerelle
        r = passerelle.sujet_deja_refuse(t, refusee.get("raisons") or {})
    except Exception as e:
        print("  sujets refusés illisibles :", str(e)[:100], flush=True); return False
    if r: print(f"  sujet écarté (déjà refusé : {r[1][:90]}) : {str(t)[:70]}", flush=True)
    return bool(r)


def a_ecrire(cid, compte):
    """Chaîne écrite par le rédacteur automatique (active, hors séries drama écrites par drama.py)."""
    return compte.get("actif", True) and compte.get("theme") != "drama-objets"


def preparer(jours=3):
    """12/12 (WTF Club sans rien pour le 13 et le 14/12 : un seul rédacteur pour toutes les chaînes, 80 min au total,
    toutes les 2 h ; une chaîne lente privait les autres). Les tâches COMMUNES tournent une fois, avant les rédacteurs
    par chaîne qui travaillent en parallèle : leçons, refus du conseiller, stock jeté aux règles du jour. → la liste des
    chaînes qui ont au moins un créneau libre (leçon redaction-parallele)."""
    try:
        from . import lecons
        e = lecons.apprendre()
        if e["regressions"] or e["nouvelles"]: print("leçons :", e, flush=True)
    except Exception as e: print("leçons :", e, flush=True)
    try:
        from . import passerelle
        passerelle.refus()
    except Exception as e: print("  refus du conseiller non lus :", str(e)[:100], flush=True)
    vids = videos()
    jeter_hors_theme(vids)
    jeter_clips_perdus(vids)
    liste = []
    for cid, compte in config.comptes().items():
        if not a_ecrire(cid, compte): continue
        n = len(creneaux_libres(cid, compte, vids, jours))
        print(f"{cid} : {n} créneau(x) libre(s) sur {jours} jours", flush=True)
        if n: liste.append(cid)
    return liste


PRISE_FRAICHE_H = 48          # CLIPS-GOULOT-1812@1 : une prise de plus de 48 h n'est plus un moment à raconter
PRISE_BUDGET = 6              # recherches d'articles au plus par créneau pour cette voie


def _clip_dans_la_chaine(o, compte, theme):
    """Les règles de sujet de la chaîne appliquées au clip lui-même (sport seul, mots du thème)."""
    txt = " ".join([str(o.get("texte") or ""), str(o.get("auteur") or "")])
    vu = json.dumps(o.get("vu") or {}, ensure_ascii=False)[:60000]
    if compte.get("sport_seul") == "foot" and not parle_de_foot(txt + " " + vu): return False
    if compte.get("sport_seul") == "hors-foot" and (FOOT.search(txt) or FOOT_SIGLES.search(txt)): return False
    if theme.get("mots_requis") and not re.search(theme["mots_requis"], txt + " " + vu, re.I): return False
    return True


def _reserve(e, cid, theme, utilises):
    if e.get("clips_repli") is None:
        try: e["clips_repli"] = sans_compilation(clips_disponibles(cid, theme, utilises, regarder_reddit=0))
        except Exception as ex:
            print("  réserve de clips illisible —", str(ex)[:100], flush=True); e["clips_repli"] = []
        print(f"  réserve : {len(e['clips_repli'])} clip(s) déjà regardé(s) pour {cid}", flush=True)
    return e["clips_repli"]


def prise_disponible(e, cid, compte, theme, utilises, trop=(), maintenant=None, budget=PRISE_BUDGET):
    """18/12 (CLIPS-GOULOT-1812@1, Chat PR 4 #7839887961) : partir d'une PRISE originale déjà regardée et en tirer le sujet,
    au lieu de chercher un clip pour un sujet (53 sujets écartés faute de clip en un passage). Admise seulement si : moins
    de 48 h, durée mesurée, auteur admis ET droits prouvés (auteurs.preuve_manquante, échec fermé), dans la règle de sujet
    de la chaîne, une personne nommée dedans ; puis 2 sites indépendants (deux reprises d'une dépêche comptent une fois)
    et autant de prises en rapport que la chaîne en exige. → matière {sujet, articles, clips} ou None. Aucune IA."""
    from . import auteurs, dossier, secours_redaction as S
    now = maintenant or dt.datetime.now(dt.timezone.utc)
    reserve, cherches = _reserve(e, cid, theme, utilises), 0
    for o in list(reserve):
        if _cle(o["url"]) in utilises: continue
        try:                                   # la veille note ses dates sans fuseau (UTC) : sinon toute prise passait pour « sans date »
            d = dt.datetime.fromisoformat(str(o.get("date")).replace("Z", "+00:00"))
            age = (now - (d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc))).total_seconds() / 3600
        except Exception: continue                                         # date inconnue : pas un moment daté
        if age > PRISE_FRAICHE_H: continue
        durees = [float(m.get("duree") or 0) for m in (o.get("vu") or {}).get("medias", []) if m.get("type") == "video"]
        if not durees or not all(durees): continue                         # durée inconnue : attend une mesure
        if trop and not _hors_repetes(" ".join([str(o.get("texte") or ""), str(o.get("auteur") or "")]), trop): continue
        if not _clip_dans_la_chaine(o, compte, theme): continue
        if auteurs.preuve_manquante({"plans": [{"visuels": [{"x": o["url"]}]}]}): continue
        sj = dossier.sujet_des_clips([o])
        if not sj or deja_rate(cid, sj) == "articles": continue
        if _rate_cle(sj) in e.setdefault("evenements_pris", set()): continue        # l'événement est réservé une seule fois
        if cherches >= budget: break
        cherches += 1
        arts = articles(sj.split(" : ")[0], 3)
        if len(S.origines(arts)) < 2:
            print(f"  prise {o['url']} : moins de 2 sites indépendants pour « {sj[:60]} »", flush=True); continue
        # un pseudo ou un rôle pris pour une personne (passage 50320889588 : « Ruthee », « Equipe Blanc ») : un nom n'est
        # gardé que si deux sites indépendants le citent ; sans nom confirmé, pas de sujet
        noms, _, reste = sj.partition(" : ")
        textes = [" ".join([str(a.get("titre") or ""), str(a.get("texte") or "")]) for _, a in S.origines(arts)]
        bons = S._confirmes([n.strip() for n in noms.split(",") if n.strip()], textes)
        if not bons:
            print(f"  prise {o['url']} : aucun nom confirmé par 2 sites", flush=True); continue
        sj = ", ".join(bons) + (" : " + reste if reste else "")
        mots = mots_distinctifs(sj, arts)
        if mots and not rapport(mots, o): continue
        autres = [x for x in reserve if x is not o and _cle(x["url"]) not in utilises and (not mots or rapport(mots, x))
                  and not auteurs.preuve_manquante({"plans": [{"visuels": [{"x": x["url"]}]}]})]
        cl = [o] + autres[:max(0, int(theme.get("clips_mini") or 1) - 1)]
        peu = matiere_suffisante(theme, cl)
        if peu: print(f"  prise {o['url']} : {peu}", flush=True); continue
        for x in cl: reserve.remove(x)
        e["evenements_pris"].add(_rate_cle(sj))
        print(f"  sujet tiré d'une prise disponible : « {sj[:70]} » ({len(cl)} clip(s), {len(S.origines(arts))} sites)", flush=True)
        return {"sujet": sj, "articles": arts, "clips": cl}
    return None


def repli_clip(e, cid, compte, theme, utilises, trop=(), rates=()):
    """12/12 (leçon repli-clip-viral-sport ; journaux WTF Club et la chaîne foot : 80 min, 0 vidéo, alors que la veille tenait
    déjà 15 clips viraux regardés par chaîne — KO de Wilder, Antonelli champion, Mbappé à 4 millions de j'aime) : quand
    aucun sujet d'actu n'a d'articles et d'images dans le temps du créneau, une chaîne `repli_clip` écrit sur le clip
    viral le plus fort de sa veille, déjà regardé (aucun téléchargement), raconté comme un moment (mode clip, vérité
    « virale-non-vérifiée », source citée). Les posts des sujets chauds restés sans articles passent en premier."""
    _reserve(e, cid, theme, utilises)
    rates = {_cle(u) for u in rates or ()}
    clips = e["clips_repli"]
    clips.sort(key=lambda o: 0 if _cle(o["url"]) in rates else 1)          # tri stable : le plus viral d'abord sinon
    for i, o in enumerate(clips):
        if _cle(o["url"]) in utilises: continue
        txt = " ".join([str(o.get("texte") or ""), str(o.get("auteur") or "")])
        if trop and not _hors_repetes(txt, trop): continue
        if compte.get("sport_seul") == "foot" and not parle_de_foot(
                txt + " " + json.dumps(o.get("vu") or {}, ensure_ascii=False)[:60000]): continue
        if compte.get("sport_seul") == "hors-foot" and (FOOT.search(txt) or FOOT_SIGLES.search(txt)): continue
        # 13/12 (leçon repli-dans-le-theme : manchots et musaraignes écrits pour WTF Club multisport, jetés ensuite « hors
        # sujet ») : le clip de repli passe la même règle de sujet que le contrôle (mots_requis du thème) avant l'écriture.
        if theme.get("mots_requis") and not re.search(theme["mots_requis"], txt + " " + json.dumps(
                o.get("vu") or {}, ensure_ascii=False)[:60000], re.I): continue
        if matiere_suffisante({}, [o], 8.0) or trier_clip(o, set(), "textes"): continue
        print(f"  repli sur un clip viral de la veille : {o['url']} — « {txt[:70]} »", flush=True)
        return {"clips": [clips.pop(i)]}
    return None


def rediger(jours=3, max_par_chaine=3, comptes=None):
    """comptes : écrire seulement ces chaînes (rédacteur par chaîne, en parallèle, 12/12) ; les tâches communes sont
    alors faites une fois par preparer(). Sans comptes : toutes les chaînes, tâches communes comprises."""
    seules = set(comptes) if comptes else None
    if not seules:
        try:                              # le bot apprend de ses rejets avant d'écrire (leçons, régressions)
            from . import lecons
            e = lecons.apprendre()
            if e["regressions"] or e["nouvelles"]: print("leçons :", e, flush=True)
        except Exception as e: print("leçons :", e, flush=True)
    vids = videos()
    a_moi = [v for v in vids if not seules or v.get("compte") in seules]
    jeter_hors_theme(a_moi)
    jeter_clips_perdus(a_moi)
    utilises = deja_utilises(vids)        # les clips de TOUTES les chaînes restent pris
    try:                                  # 13/12 : ceux des demandes parties chez Gemini aussi (même clip GTA demandé 2 fois)
        from . import passerelle as _p
        utilises |= _p.cles_en_attente()
    except Exception as ex: print("  demandes en attente illisibles :", str(ex)[:100], flush=True)
    refusee = {"clips": set(), "sujets": set()}
    try:                                  # 10/12 : ce qu'un conseiller a refusé d'écrire n'est pas reproposé (7 jours)
        from . import passerelle
        if not seules: passerelle.refus()
        refusee = passerelle.matiere_refusee()
        refusee["raisons"] = passerelle.raisons_refus()       # leçon refus-meme-evenement
        utilises |= refusee["clips"]
    except Exception as e: print("  matière refusée non lue :", str(e)[:100], flush=True)
    ecrites, etat = [], {}
    for cid, compte in config.comptes().items():
        if seules and cid not in seules: continue
        if not a_ecrire(cid, compte): continue                 # séries drama : écrites par drama.py (pilote, 04/12)
        theme = sujet_varie(cid, config.themes().get(compte.get("theme"), {}), vids)
        libres = creneaux_libres(cid, compte, vids, jours)
        # 13/12 (leçon creneau-demande-pas-reprepare : journal du rédacteur, « réponse du conseiller Gemini attendue » trois fois
        # pour la chaîne foot APRÈS avoir cherché l'actu et regardé les clips de chacun de ces créneaux) : un créneau déjà demandé
        # à Gemini, encore dans son délai, n'est pas préparé une deuxième fois.
        try:
            from . import passerelle as _p
            attend = [k for k in libres if _p.attente_ecriture(cid, k) == "attend"]
        except Exception as ex: attend = []; print("  demandes en attente illisibles :", str(ex)[:100], flush=True)
        if attend:
            print(f"  {cid} : {len(attend)} créneau(x) déjà demandé(s) à Gemini, pas repréparé(s) : "
                  + ", ".join(k[5:] for k in attend), flush=True)
            libres = [k for k in libres if k not in attend]
        print(f"{cid} : {len(libres)} créneau(x) libre(s) sur {jours} jours", flush=True)
        if not libres: continue
        mode = mode_de(cid, theme)
        sujets = [t for t in (sujets_actu(cid, theme, utilises, vids) if mode == "actu" else [])
                  if str(t).strip().lower() not in refusee["sujets"] and not _deja_refuse(t, refusee)
                  and not POLITIQUE.search(str(t))]
        if sujets:
            try:
                from .palmares import palmares, favoris_en_tete
                palmares(); sujets = favoris_en_tete(cid, sujets)
            except Exception as e: print("  palmarès :", e, flush=True)
        clips = sans_compilation(clips_disponibles(cid, theme, utilises)) if mode != "actu" else []
        sujets, clips = trier_avant_ecriture(cid, theme, vids, sujets, clips)
        try:                                  # 11/12 : une vidéo sur deux explore une autre famille de sujets
            from .familles import alterner
            clips = alterner(cid, theme, vids, clips)
        except Exception as e: print("  familles :", e, flush=True)
        print(f"  mode {mode} : {len(clips)} clip(s), {len(sujets)} sujet(s) d'actu", flush=True)
        etat[cid] = dict(compte=compte, theme=theme, libres=list(libres), mode=mode, sujets=sujets, clips=clips, n=0,
                         repli=mode == "actu" and bool(theme.get("repli_clip")))
    # 10/12 (WTF Club sans vidéo : dernière de la liste, jamais atteinte avant la limite de temps) : une vidéo par chaîne
    # à chaque tour, la chaîne la moins fournie d'abord — plus jamais trois vidéos pour l'une et zéro pour l'autre.
    def stock(c):
        return sum(1 for v in vids if v.get("compte") == c and v.get("statut") in ("prete", "envoyee", "a_fabriquer")
                   and str(v.get("date_prevue", "")) >= dt.datetime.now(PARIS).strftime("%Y-%m-%d %H:%M"))
    for _tour in range(max_par_chaine):
        for cid in sorted(etat, key=stock):
            e = etat[cid]
            if e.get("fini") or not e["libres"]: continue
            compte, theme, mode, sujets, clips = e["compte"], e["theme"], e["mode"], e["sujets"], e["clips"]
            creneau = e["libres"].pop(0)
            matiere, mode_v, t_creneau, rates = None, mode, time.time(), []
            trop = noms_repetes(cid, vids, creneau)      # leçon nom-repete-autour-du-creneau : les 4 vidéos d'avant CE créneau
            if trop: print(f"  {creneau} : déjà dans 2 des vidéos autour (4 avant, 2 après), exclus pour ce créneau : {', '.join(trop)}", flush=True)
            reportes = []
            if mode == "actu":
                from . import actu_sortie
                utc = dt.datetime.now(dt.timezone.utc)
                data_actu = actu_sortie.catalogue(config.RACINE)
                sortie = actu_sortie.date_prevue({"date_prevue": creneau})
                if sortie:
                    sujets[:] = actu_sortie.ordonner(sujets, data_actu, cid, utc, sortie)
                # 09/12 (créateur : « on parle de l'autre sport qui fait le plus de buzz en ce moment ») : au créneau
                # `autre_sport` de la chaîne, le sujet le plus chaud qui n'est PAS du foot passe en tête.
                if compte.get("autre_sport") and str(creneau).endswith(str(compte["autre_sport"])):
                    i = next((k for k, t in enumerate(sujets) if AUTRE_SPORT.search(t)), None)
                    if i is not None:
                        sujets.insert(0, sujets.pop(i)); print(f"  créneau autre sport : « {sujets[0][:60]} »", flush=True)
                # 13/12 (Frigo Drama : 85 min, 16 sujets people sans un clip, 0 vidéo écrite ; la chaîne foot 70 min) : quand un
                # créneau a déjà épuisé son temps d'actu sans matière, l'actu de ce passage n'a pas d'images ; les créneaux
                # suivants vont DIRECTEMENT au clip viral au lieu de rejouer 15 minutes de sujets sans clip chacun.
                if e.get("actu_vide") and e["repli"]:
                    print(f"  {creneau} : l'actu de ce passage n'a donné aucune matière, clip viral direct", flush=True)
                try: matiere = prise_disponible(e, cid, compte, theme, utilises, trop)      # CLIPS-GOULOT-1812@1 : la prise d'abord
                except Exception as ex: print("  prise disponible :", type(ex).__name__, str(ex)[:120], flush=True)
                while sujets and not matiere and not (e.get("actu_vide") and e["repli"]):
                    if e["repli"] and time.time() - t_creneau > BUDGET_CRENEAU_ACTU:
                        print(f"  {time.time() - t_creneau:.0f} s d'actu sans matière pour {creneau} : repli sur un clip viral", flush=True)
                        e["actu_vide"] = True
                        break
                    s = sujets.pop(0)
                    e_actu = actu_sortie.trouver(data_actu, cid, s, asof=utc)
                    if actu_sortie.mode() == "strict":
                        if not sortie or actu_sortie.tranche(e_actu, sortie, utc) != "frais": continue
                        if actu_sortie.deja({**e_actu, "compte": cid}, sortie, vids): continue
                    if not _hors_repetes(s, trop): reportes.append(s); continue        # gardé pour un créneau suivant
                    # 11/12 (créateur, badminton sorti sur Story2fou : « c'est pas l'audience, c'est pas la chaîne ») :
                    # une chaîne `sport_seul` ne traite aucun autre sport, à aucun créneau.
                    if compte.get("sport_seul") and AUTRE_SPORT.search(s) and compte["sport_seul"] == "foot":
                        print(f"  « {s[:60]} » écarté : autre sport que le {compte['sport_seul']}, pas pour cette chaîne", flush=True); continue
                    # 11/12 (créateur) : WTF Club devient multisport, le foot reste à la chaîne foot.
                    if compte.get("sport_seul") == "hors-foot" and (FOOT.search(s) or FOOT_SIGLES.search(s)):
                        print(f"  « {s[:60]} » écarté : du foot, c'est pour la chaîne foot", flush=True); continue
                    r = deja_rate(cid, s)
                    if r: print(f"  « {s[:60]} » : déjà raté il y a peu ({'pas d’articles' if r == 'articles' else 'pas de clip'}), sauté", flush=True); continue
                    d = dementi(s)
                    if d: print(f"  « {s[:60]} » écarté : démenti par les fact-checkeurs — {d}", flush=True); continue
                    arts = articles(s)
                    if len(arts) < 2:
                        print(f"  « {s[:60]} » : pas assez d'articles lisibles", flush=True)
                        if sujet_sans_articles(cid, s): rates.extend(getattr(s, "posts", ()) or ())
                        continue
                    if compte.get("sport_seul") == "foot" and not parle_de_foot(s, arts):
                        print(f"  « {s[:60]} » écarté : ne parle pas de foot, pas pour cette chaîne", flush=True); continue
                    if compte.get("sport_seul") == "hors-foot" and not hors_foot(s, arts):
                        print(f"  « {s[:60]} » écarté : pas un sport hors foot, pas pour cette chaîne", flush=True); continue
                    cl = en_rapport(s, arts, sans_compilation(clips_actu(s, arts, utilises)))
                    if compte.get("sport_seul") == "foot":            # et chaque clip gardé montre du foot, pas un plateau télé
                        avant = len(cl)
                        cl = [o for o in cl if parle_de_foot(" ".join([str(o.get("texte") or ""), str(o.get("auteur") or ""),
                                                                    json.dumps(o.get("vu") or {}, ensure_ascii=False)[:60000]]))]
                        if len(cl) < avant: print(f"  {avant - len(cl)} clip(s) écarté(s) : rien du foot dedans", flush=True)
                    # une actu se MONTRE : sans une seule image du sujet, on passe au sujet suivant
                    if not cl: print(f"  « {s[:60]} » : aucun clip en rapport, sujet suivant", flush=True); sujet_rate(cid, s, "clip"); continue
                    peu = matiere_suffisante(theme, cl)
                    if peu: print(f"  « {s[:60]} » : {peu}, sujet suivant", flush=True); sujet_rate(cid, s, "clip"); continue
                    matiere = {"sujet": s, "articles": arts, "clips": cl}
                sujets[:0] = reportes
                if not matiere and e["repli"]:
                    matiere = repli_clip(e, cid, compte, theme, utilises, trop, rates)
                    if matiere: mode_v = "clip"
            elif mode == "compil" and len(clips) >= 2:
                matiere = {"clips": [clips.pop(0) for _ in range(min(3, len(clips)))]}
            elif clips:
                while clips and matiere_suffisante(theme, clips[:1], 8.0):       # un extrait de quelques secondes ne tient pas une vidéo
                    print("  clip trop court pour une vidéo :", clips.pop(0).get("url"), flush=True)
                i = next((k for k, o in enumerate(clips) if _hors_repetes(" ".join([str(o.get("texte") or ""),
                          str(((o.get("vu") or {}).get("post") or {}).get("texte") or "")]), trop)), None)
                if i is not None: matiere = {"clips": [clips.pop(i)]}
                elif clips: print(f"  {creneau} : tous les clips restants parlent de {', '.join(trop)}", flush=True)
            if not matiere and trop and (reportes or clips):     # il reste de la matière, mais qui répète CE créneau
                print(f"  {creneau} laissé libre : tout ce qui reste parle de {', '.join(trop)}", flush=True); continue
            if not matiere: print("  plus de matière pour", cid, flush=True); e["fini"] = True; continue
            v = ecrire(cid, compte, theme, mode_v, matiere, creneau, vids)
            if not v:                            # 13/12 : demandée à Gemini ou ratée : ses clips ne servent pas au créneau suivant
                utilises |= {_cle(c["url"]) for c in (matiere.get("clips") or []) if isinstance(c, dict) and c.get("url")}
                continue
            d = config.RACINE / "data" / "videos" / v["id"]
            if d.exists(): v["id"] += "-" + creneau[11:13]; d = config.RACINE / "data" / "videos" / v["id"]
            d.mkdir(parents=True, exist_ok=True)
            v.setdefault("ecrite_le", dt.datetime.now(PARIS).isoformat(timespec="minutes"))
            (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))
            from . import preuves
            preuves.garder(v, matiere, d)        # 13/12 : ce qu'il a lu reste à côté de la vidéo (le contrôle le relit)
            vids.append(v); utilises |= {_cle(s) for s in v.get("sources", [])}
            ecrites.append(v["id"]); e["n"] += 1
            print(f"  écrite : {v['id']} pour {creneau}", flush=True)
    j = config.RACINE / "data" / "journal" / f"{dt.date.today()}.md"
    j.parent.mkdir(parents=True, exist_ok=True)
    with j.open("a") as f:
        qui = f" ({', '.join(sorted(seules))})" if seules else ""
        f.write(f"\nRédacteur {dt.datetime.now(PARIS):%H:%M}{qui} — {len(ecrites)} vidéo(s) écrite(s) : {', '.join(ecrites) or 'aucune'}.\n")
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
        if len(t) > 400 and pertinent(t, old["titre"]): arts.append({"titre": old["titre"], "lien": lien, "texte": t})
    if len(arts) < 2: arts += [a for a in articles(old["titre"]) if a["lien"] not in {b["lien"] for b in arts}]
    vids = videos()
    matiere = {"sujet": old["titre"], "articles": arts[:3], "clips": clips_actu(old["titre"], arts, set(),
                                                                                  quand=dt.datetime.fromisoformat(old.get("fabriquee_le", old["date_prevue"])[:16]))}
    vitrine, riche = suffixe.startswith("vitrine"), None
    if not matiere["clips"] and not vitrine: raise SystemExit("aucun clip de l'événement trouvé : rien de réécrit (on ne refait pas une vidéo de photos)")
    v = None
    for essai in range((3 if vitrine else 1) if matiere["clips"] else 0):
        v = ecrire(cid, compte, theme, "actu", matiere, old["date_prevue"], [w for w in vids if w.get("id") != vid], essai_libre=vitrine)
        if not v or not vitrine: break
        nm = sum(1 for p in v["plans"] if p.get("type") == "motion" or isinstance(p.get("motion"), dict))
        if riche is None or (nm, len(v["plans"])) > riche[0]: riche = ((nm, len(v["plans"])), v)
        if len(v["plans"]) >= 15 and nm >= 2: break          # vitrine trop pauvre (08/12 : 6 plans, 0 motion) → réécrire
        print(f"  vitrine trop pauvre ({len(v['plans'])} plans, {nm} motion) : réécriture", flush=True); v = None
    if not v and riche: v = riche[1]; print("  vitrine : on garde la plus riche des versions écrites (l'essai ne s'arrête plus là)", flush=True)   # 10/12
    if not v and vitrine:
        # 10/12 (créateur : « le bug de la vidéo d'essai, au moins la 50e fois ») : 7 essais sur 9 morts ici, parce qu'aucune IA ne répondait
        # ou qu'un reproche de script restait. Un essai sert à montrer le MONTAGE : sans IA, il reprend le dernier script connu
        # (essai précédent, sinon la vidéo d'origine) et se fabrique quand même.
        prec = config.RACINE / "data" / "videos" / f"{vid}-{suffixe}" / "video.json"
        for src_v in (prec, src):
            try: w = json.loads(src_v.read_text())
            except Exception: continue
            if any(q.get("gravite") == "grave" for q in (w.get("controle") or {}).get("problemes") or []):
                # 11/12 (essai Coulibaly, planche regardée : tout l'essai sur les images d'un AUTRE match) : un script déjà
                # jugé gravement fautif (hors sujet, mauvais match) n'est jamais repris tel quel
                print(f"  vidéo d'essai : script de {src_v.parent.name} écarté (défaut grave au contrôle)", flush=True); continue
            if w.get("script") and w.get("plans"):
                v = {k: w[k] for k in w if k not in ("statut", "controle", "youtube", "publiee_le", "fabriquee_le", "correction", "note")}
                print(f"  vidéo d'essai : aucune IA n'a écrit, script repris de {src_v.parent.name}", flush=True); break
    if not v and not matiere["clips"]: raise SystemExit("réécriture impossible : aucun clip du sujet trouvé, on ne fabrique pas un essai sur les images d'un autre événement")
    if not v: raise SystemExit("réécriture impossible")
    v["id"] = f"{vid}-{suffixe}"
    v["alerte"] = "ESSAI : version refaite (clips du match, score), ne pas publier sans accord du créateur"
    if suffixe.startswith("vitrine"): v["statut_force"] = "essai"; v["statut"] = "a_fabriquer"
    d = config.RACINE / "data" / "videos" / v["id"]; d.mkdir(parents=True, exist_ok=True)
    (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))
    print("réécrite :", v["id"], "—", sum(1 for p in v["plans"] for w in p.get("visuels") or [] if w.get("x")), "plan(s) clip", flush=True)
    return v["id"]
