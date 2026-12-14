"""Palmarès : ce qui a marché et ce qui n'a pas marché, chaîne par chaîne, relu par le rédacteur avant chaque vidéo.

- palmares()      → data/analyse/palmares.json + palmares.md (tableau classé, vues ramenées à l'âge de la vidéo)
- lecons(cid)     → data/analyse/lecons/<cid>.md : une IA légère compare les tops et les flops (1 appel / chaîne / jour)
- pour_redacteur(cid) → bloc de texte injecté dans la consigne d'écriture

Mesure : fenêtres bornées 24 h, 48 h et 7 j. Sans relevé entre 48 h et 50 h, pas de rang ni de verdict.
On compare chaque vidéo à la médiane de SA chaîne (×3 = carton, ÷3 = flop) : une petite chaîne n'est pas jugée
comme une grande."""
import datetime, json, re, statistics
from zoneinfo import ZoneInfo
from . import config, niche, recette, preuves_performance

OTTAWA = ZoneInfo("America/Toronto")
JOURS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]
A = lambda: config.RACINE / "data" / "analyse"


def _date(s):
    try: d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception: return None
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


def _minutage(v):
    """[[début s, type, premiers mots, nature du visuel, texte]] : enregistré à la fabrication, sinon estimé
    d'après la place des premiers mots de chaque plan dans le script (vidéos plus anciennes)."""
    if v.get("minutage"): return v["minutage"]
    mots = re.findall(r"\w+", (v.get("script") or "").lower()); duree = v.get("duree") or 0
    out, k = [], 0
    for p in v.get("plans") or []:
        a = re.findall(r"\w+", (p.get("a") or "").lower())
        for i in range(k, len(mots)):
            if a and mots[i:i + len(a)] == a: k = i; break
        nat = "clip" if any(w.get("x") for w in (p.get("visuels") or [])) else "image" if p.get("visuels") else "graphique"
        out.append([round(duree * k / max(len(mots), 1), 2), p.get("type"), (p.get("a") or "")[:40], nat, (p.get("texte") or "")[:30]])
    return out


def decrochage(s, v):
    """Lit la courbe YouTube : part restée à 3 s (accroche), plus forte chute (et le plan à l'écran), revisionnage."""
    c, duree = s.get("courbe"), v.get("duree") or 0
    if not c or len(c) < 10 or not duree: return None
    pts = [(r * duree, w) for r, w, _ in c]
    a3 = next((w for t, w in pts if t >= 3), pts[0][1])
    pire, ou = 0, None
    for i in range(1, len(pts)):
        if pts[i][0] < 3: continue            # le décrochage du tout début est l'affaire de l'accroche
        d = pts[i - 1][1] - pts[i][1]
        if d > pire: pire, ou = d, pts[i][0]
    pics = [t for (t, w), (_, w0) in zip(pts[1:], pts) if w - w0 > 0.05]
    plans = _minutage(v)
    def plan_a(t):
        p = [m for m in plans if m[0] <= t]
        return p[-1] if p else None
    pa = plan_a(ou) if ou is not None else None
    return {"reste_3s": round(100 * a3), "chute_pts": round(100 * pire), "chute_a_s": round(ou or 0, 1),
            "plan_chute": (f"plan {pa[1]} ({pa[3]}) « {pa[2]} »" + (f" texte {pa[4]}" if pa[4] else "")) if pa else None,
            "revu_a_s": [round(t, 1) for t in pics[:3]], "fin": round(100 * pts[-1][1])}


def lignes():
    """Une ligne par vidéo publiée : chiffres + ce qui la décrit (format, sujet, heure, musique, note du contrôle)."""
    try: suivi = json.loads((A() / "suivi.json").read_text())
    except Exception: return []
    vids = {}
    for f in (config.RACINE / "data" / "videos").glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("youtube_id"): vids[v["youtube_id"]] = v
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    out = []
    for yid, s in suivi.items():
        if s.get("visibilite") != "public": continue
        v = vids.get(yid, {})
        pub = _date(s.get("publiee_le") or "")
        age = (maintenant - pub).total_seconds() / 3600 if pub else 0
        horizons = preuves_performance.conserver(s, maintenant)
        v48 = (horizons.get("48") or {}).get("vues")
        paris = pub.astimezone(ZoneInfo("Europe/Paris")) if pub else None
        plans = v.get("plans") or []
        clips = sum(1 for p in plans if any(w.get("x") for w in (p.get("visuels") or [])) or p.get("x"))
        out.append({
            "youtube_id": yid, "id": v.get("id"), "compte": s.get("compte") or v.get("compte"), "titre": s.get("titre") or v.get("titre"), "theme": v.get("theme"),
            "vues": s.get("vues", 0), "likes": s.get("likes", 0), "commentaires": s.get("commentaires", 0),
            "abonnes": s.get("abonnes_gagnes"), "regarde_pct": s.get("pourcentage_regarde"),
            "vues_ref": v48, "vues_age": horizons, "age_h": round(age),
            "jeune": v48 is None and age < 50,
            "jour_paris": paris.weekday() if paris else None,
            "fraicheur_avant": v.get("fraicheur_avant"),
            "format": v.get("format_visuel") or v.get("forme") or v.get("format"), "verite": v.get("verite"),
            "duree_s": round(v.get("duree") or 0), "clips": clips, "plans": len(plans),
            "heure_paris": pub.astimezone(ZoneInfo("Europe/Paris")).strftime("%H:%M") if pub else None,
            "heure_ottawa": JOURS[pub.astimezone(OTTAWA).weekday()] + pub.astimezone(OTTAWA).strftime(" %H h") if pub else None,
            "musique": v.get("credit_musique"), "note_controle": (v.get("controle") or {}).get("note"),
            "decrochage": decrochage(s, v), "experience": v.get("experience"), "consigne": v.get("consigne_version"),
            "avis_createur": " ".join(_avis(x) for x in (v.get("note_createur"), v.get("avis_pouce"), v.get("avis_createur")) if x) or None,
        })
    return out


TRANCHES = ((0, 5, "nuit (0-5 h)"), (6, 9, "matin (6-9 h)"), (10, 13, "midi (10-13 h)"), (14, 17, "après-midi (14-17 h)"),
            (18, 23, "soir (18-23 h)"))


def horaires(l):
    """05/12 (créneaux choisis sur des chiffres) : indice médian des vidéos par tranche d'heure de sortie (Ottawa).
    Une tranche ne compte qu'à partir de 3 vidéos ; « meilleure » seulement si elle fait ≥ 2× la suivante."""
    par = {}
    for x in l:
        if x.get("jeune") or not x.get("heure_ottawa") or x.get("indice") is None: continue
        h = int(x["heure_ottawa"].split()[1])
        nom = next(n for a, b, n in TRANCHES if a <= h <= b)
        par.setdefault(nom, []).append(x["indice"])
    if not par: return []
    rang = sorted(((statistics.median(v), n, len(v)) for n, v in par.items()), reverse=True)
    md = ["| Heure de sortie (Ottawa) | Vidéos | Indice médian |", "|---|---|---|"]
    md += [f"| {n} | {k} | ×{m:.2f} |" for m, n, k in rang]
    fiables = [r for r in rang if r[2] >= 3]
    if len(fiables) >= 2 and fiables[0][0] >= 2 * fiables[1][0]:
        md.append(f"\n**Meilleure tranche : {fiables[0][1]}** (×{fiables[0][0]:.2f} contre ×{fiables[1][0]:.2f}) — à proposer au créateur pour les créneaux.")
    else:
        md.append("\n_Pas encore assez de vidéos par tranche pour conclure (il en faut 3 par tranche et un écart du simple au double)._")
    return md + [""]


def palmares():
    ls = lignes()
    par = {}
    for l in ls: par.setdefault(l["compte"], []).append(l)
    md = [f"# Palmarès des chaînes ({datetime.datetime.now(OTTAWA):%d/%m/%Y %H h} Ottawa)",
          "_Vues à 48 h comparées à la médiane de la chaîne. Relu par le rédacteur avant chaque vidéo._", ""]
    for cid, l in sorted(par.items()):
        med = statistics.median([x["vues_ref"] for x in l if x["vues_ref"] is not None] or [1]) or 1
        for x in l:
            v48 = x["vues_ref"]
            x["indice"] = round(v48 / max(med, 1), 2) if v48 is not None else None
            if v48 is None:
                x["verdict"] = "en cours" if x["jeune"] else "48 h non mesurées"
            else:
                x["verdict"] = ("carton" if v48 >= 30 and x["indice"] >= 3 else "bon" if v48 >= 30 and x["indice"] >= 1.5
                                  else "flop" if x["indice"] <= 1 / 3 else "moyen")
            x["engagement"] = round(100 * (x["likes"] + 3 * x["commentaires"]) / max(x["vues"], 1), 1)
        l.sort(key=lambda x: (x["vues_ref"] is None, -(x["vues_ref"] or 0)))
        md += [f"## {cid} — médiane {med:g} vues à 48 h, {len(l)} vidéos", "",
               "| Vues (48 h) | Indice | Verdict | Engag. % | Regardé % | Format | Durée | Heure | Titre |", "|---|---|---|---|---|---|---|---|---|"]
        for x in l:
            indice = "—" if x["indice"] is None else f"×{x['indice']}"
            md.append(f"| {x['vues']} ({x['vues_ref'] if x['vues_ref'] is not None else '—'}) | {indice} | {x['verdict']} | {x['engagement']} | "
                      f"{'' if x['regarde_pct'] is None else round(x['regarde_pct'])} | {x['format'] or ''} | {x['duree_s']} s | "
                      f"{x['heure_ottawa'] or ''} | {(x['titre'] or '')[:70].replace('|', '/')} |")
        md.append("")
        md += horaires(l)
    try:
        from .creneaux import calculer
        md += calculer(par)
    except Exception as e: print("  créneaux :", e, flush=True)
    A().mkdir(parents=True, exist_ok=True)
    (A() / "palmares.json").write_text(json.dumps(par, ensure_ascii=False, indent=1) + "\n")
    (A() / "palmares.md").write_text("\n".join(md) + "\n")
    print(f"palmarès : {len(ls)} vidéos publiques, {len(par)} chaînes", flush=True)
    try:
        from .experiences import evaluer
        evaluer(par)
    except Exception as e: print("  expériences :", e, flush=True)
    return par


def _avis(a):
    """05/12 : un avis du créateur peut être un objet {note, texte} (appli) : le palmarès entier plantait dessus (depuis
    le 04/12, le rédacteur ne recevait plus l'audience de sa chaîne)."""
    if isinstance(a, dict): return (f"{a['note']}/10 " if a.get("note") is not None else "") + str(a.get("texte") or "")
    return str(a)


def _fiche(x):
    # 05/12 : la courbe est ajoutée à part — avant, faute de parenthèses, toute fiche sans courbe de décrochage sortait
    # VIDE (le rédacteur ne voyait pas ses meilleures vidéos)
    ref = (x.get("vues_age") or {}).get("48") or {}
    repere = (f"{ref['vues']} vues à {ref['age_h']:g} h ({x['verdict']}, ×{x['indice']} la médiane)"
              if ref else "sans relevé comparable à 48 h")
    t = (f"« {x['titre']} » : {repere}. Indicateurs actuels hors comparaison : {x['likes']} likes, "
         f"{x['commentaires']} commentaires" + (f", regardée à {round(x['regarde_pct'])} %" if x.get("regarde_pct") else "")
         + f" ; format {x['format'] or '?'}, {x['duree_s']} s, {x['clips']} plans de clips / {x['plans']}, publiée {x['heure_ottawa']} (Ottawa)"
         + (f" ; avis du créateur : {x['avis_createur']}" if x.get("avis_createur") else ""))
    d = x.get("decrochage")
    if d:
        t += (f" ; COURBE : {d['reste_3s']} % encore là à 3 s, plus forte chute −{d['chute_pts']} pts à {d['chute_a_s']} s"
              + (f" sur {d['plan_chute']}" if d.get("plan_chute") else "") + (f", revisionnée vers {d['revu_a_s']} s" if d.get("revu_a_s") else "")
              + f", {d['fin']} % à la fin")
    return t


def _lecons_du_theme(t, th):
    """Le fichier de leçons est-il de ce thème ? → son texte (sans l'en-tête vide), sinon None."""
    tete = t.split("\n", 1)[0]
    if not tete.endswith(f"thème {th}_"): return None
    return t if re.sub(r"^_.*_\n+", "", t).strip() else ""


def lecons(cid, par=None, forcer=False):
    """Une IA légère compare tops et flops de la chaîne → leçons courtes. Au plus une fois par jour et par chaîne.
    12/12 (leçon niche-change-tout) : seulement les vidéos de la niche actuelle ; l'en-tête porte le jour et le thème
    (la date du fichier ne vaut rien après un checkout) : un autre jour ou une autre niche → refaites."""
    f = A() / "lecons" / f"{cid}.md"
    th, jour = niche.theme(cid) or "", datetime.datetime.now(OTTAWA).strftime("%d/%m/%Y")
    if f.exists() and not forcer:
        t = f.read_text()
        if t.startswith(f"_Leçons du {jour}") and _lecons_du_theme(t, th) is not None: return _lecons_du_theme(t, th)
    par = par or json.loads((A() / "palmares.json").read_text())
    l = [x for x in niche.garder(cid, par.get(cid, [])) if x.get("indice") is not None]
    if len(l) < 3:
        f.parent.mkdir(parents=True, exist_ok=True)       # l'ancienne niche ne doit plus être relue
        f.write_text(f"_Leçons du {jour}, pas encore assez de vidéos de la niche ({len(l)}) — thème {th}_\n")
        return ""
    autres = [x for c, xs in par.items() if c != cid for x in niche.garder(c, xs) if x["verdict"] == "carton"]
    avis = niche.apprentissages(cid, 12)
    texte = (f"Chaîne YouTube Shorts « {cid} ». Ses vidéos publiées, de la plus vue à la moins vue :\n"
             + "\n".join("- " + _fiche(x) for x in l)
             + ("\n\nCartons des autres chaînes du même créateur :\n" + "\n".join("- " + _fiche(x) for x in autres[:4]) if autres else "")
             + ("\n\nNotes et avis déjà relevés :\n" + "\n".join(avis) if avis else "")
             + "\n\nCompare ce qui distingue les vidéos qui marchent de celles qui ne marchent pas : sujet, angle, promesse du "
               "titre, format, présence de vrais clips, durée, heure de sortie, engagement. Ne déduis pas de cause de ce classement descriptif (sujet, âge et distribution peuvent différer). Ne conclus rien d'un seul cas sans le "
               "dire. Réponds en français, en 8 puces maximum, de la forme « FAIRE : … » ou « ÉVITER : … » ou « TESTER : … » "
               "(une idée de sujet ou de format à essayer pour gagner vues, likes, commentaires et abonnés). Pas d'introduction.")
    from .llm import demander
    try: rep, qui = demander([{"role": "user", "content": texte}], max_tokens=900, temperature=0.4, leger=True)
    except Exception as e:
        print(f"  leçons {cid} : IA indisponible ({e})"[:200], flush=True)
        return (_lecons_du_theme(f.read_text(), th) or "") if f.exists() else ""
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"_Leçons du {jour} ({qui}), tirées de {len(l)} vidéos — thème {th}_\n\n{rep.strip()}\n")
    print(f"  leçons {cid} ({qui}) écrites", flush=True)
    return f.read_text()


def pour_redacteur(cid):
    """Ce que le rédacteur doit savoir avant d'écrire pour cette chaîne (vide si pas encore de données)."""
    try: par = palmares()
    except Exception as e:
        print("  palmarès indisponible :", e, flush=True); return ""
    l = niche.garder(cid, par.get(cid, []))            # 12/12 (leçon niche-change-tout) : la niche actuelle seulement
    mures = [x for x in l if x.get("indice") is not None]
    hauts = [x for x in l if x["verdict"].startswith("carton") or x["verdict"] == "bon"][:3]
    bas = [x for x in mures if x["verdict"] == "flop"][-3:]
    morceaux = []
    if hauts: morceaux.append("CE QUI A MARCHÉ SUR CETTE CHAÎNE (s'en inspirer : même type de sujet, d'angle, de titre) :\n" + "\n".join("- " + _fiche(x) for x in hauts))
    if bas: morceaux.append("CE QUI N'A PAS MARCHÉ (ne pas refaire le même angle) :\n" + "\n".join("- " + _fiche(x) for x in bas))
    try: le = lecons(cid, par)
    except Exception as e: le = ""; print("  leçons :", e, flush=True)
    corps = re.sub(r"^_.*_\n+", "", le or "").strip()
    if corps: morceaux.append("HYPOTHÈSES DESCRIPTIVES À TESTER :\n" + corps)
    try: x = succes_croises(cid, par)                # 05/12 (créateur) : ce qui marche sur NOS AUTRES chaînes
    except Exception as e: x = ""; print("  succès croisés :", e, flush=True)
    if x: morceaux.append(x)
    try:                                         # ce qui explose en ce moment dans la niche (radar, decortiquer.py)
        rad = [x for x in json.loads((A() / "viraux.json").read_text()).get(cid) or [] if niche.valide(cid, None, x.get("theme"))]
        if rad: morceaux.append("CE QUI EXPLOSE EN CE MOMENT DANS LA NICHE (s'inspirer du FORMAT et de l'angle, jamais copier) :\n"
                                + "\n".join(f"- ×{x.get('multiplicateur', '?')} la moyenne de sa chaîne, {x['vues']:,} vues : « {x['titre']} »" for x in rad[:5]))
    except Exception: pass
    return "\n\n".join(morceaux)


PRINCIPES_SHORTS = recette.texte("palmares.PRINCIPES_SHORTS")


def succes_croises(cid, par=None):
    """Les meilleures vidéos de nos AUTRES chaînes (même formule d'écriture à transposer) + les principes mesurés."""
    par = par or palmares()
    def a_48h(x):
        return ((x.get("vues_age") or {}).get("48") or {}).get("vues", 0)
    autres = sorted((x for c, l in par.items() if c != cid for x in niche.garder(c, l) if a_48h(x) >= 300),
                    key=a_48h, reverse=True)[:5]
    t = PRINCIPES_SHORTS
    if autres:
        t += ("\nNOS CARTONS SUR LES AUTRES CHAÎNES (transpose la RECETTE à ton thème, jamais le sujet) :\n"
              + "\n".join(f"- [{x['compte']}] " + _fiche(x) for x in autres))
    return t


def _racines(t):
    from unicodedata import normalize
    t = normalize("NFKD", (t or "").lower()).encode("ascii", "ignore").decode()
    return {m[:5] for m in re.findall(r"[a-z]{5,}", t)} - {"apres", "avant", "comme", "toute", "cette", "contr", "quand", "plus"}


def favoris_en_tete(cid, sujets):
    """Exploiter / explorer : le sujet qui ressemble le plus aux cartons de la chaîne passe en premier ;
    les autres gardent leur ordre (on continue d'essayer d'autres choses)."""
    try: par = json.loads((A() / "palmares.json").read_text())
    except Exception: return sujets
    l = niche.garder(cid, par.get(cid, []))
    gagnants, perdants = set(), set()
    for x in l:
        if x["verdict"].startswith("carton") or x["verdict"] == "bon": gagnants |= _racines(x["titre"])
        elif x["verdict"] == "flop": perdants |= _racines(x["titre"])
    gagnants -= perdants
    if not gagnants or not sujets: return sujets
    notes = [len(_racines(s) & gagnants) for s in sujets]
    i = max(range(len(sujets)), key=lambda k: notes[k])
    if notes[i] == 0: return sujets
    print(f"  sujet favori (ressemble aux cartons) : « {sujets[i][:70]} »", flush=True)
    return [sujets[i]] + sujets[:i] + sujets[i + 1:]
