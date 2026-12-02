"""Palmarès : ce qui a marché et ce qui n'a pas marché, chaîne par chaîne, relu par le rédacteur avant chaque vidéo.

- palmares()      → data/analyse/palmares.json + palmares.md (tableau classé, vues ramenées à l'âge de la vidéo)
- lecons(cid)     → data/analyse/lecons/<cid>.md : une IA légère compare les tops et les flops (1 appel / chaîne / jour)
- pour_redacteur(cid) → bloc de texte injecté dans la consigne d'écriture

Mesure : vues à 48 h (lues dans l'historique de l'analyste), sinon vues actuelles si la vidéo a moins de 48 h.
On compare chaque vidéo à la médiane de SA chaîne (×3 = carton, ÷3 = flop) : une petite chaîne n'est pas jugée
comme une grande."""
import datetime, json, re, statistics
from zoneinfo import ZoneInfo
from . import config

OTTAWA = ZoneInfo("America/Toronto")
JOURS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]
A = lambda: config.RACINE / "data" / "analyse"


def _date(s):
    try: d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception: return None
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


def _vues_48h(s, pub):
    """Vues à 48 h après publication (historique [heure UTC, vues]) ; None si la vidéo est trop jeune."""
    if not pub: return None
    for quand, vues in s.get("historique") or []:
        d = _date(quand)
        if d and (d - pub).total_seconds() >= 48 * 3600: return vues
    return None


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
        v48 = _vues_48h(s, pub)
        plans = v.get("plans") or []
        clips = sum(1 for p in plans if any(w.get("x") for w in (p.get("visuels") or [])) or p.get("x"))
        out.append({
            "youtube_id": yid, "id": v.get("id"), "compte": s.get("compte") or v.get("compte"), "titre": s.get("titre") or v.get("titre"),
            "vues": s.get("vues", 0), "likes": s.get("likes", 0), "commentaires": s.get("commentaires", 0),
            "abonnes": s.get("abonnes_gagnes"), "regarde_pct": s.get("pourcentage_regarde"),
            "vues_ref": v48 if v48 is not None else s.get("vues", 0), "age_h": round(age),
            "jeune": v48 is None and age < 48,
            "format": v.get("format_visuel") or v.get("forme") or v.get("format"), "verite": v.get("verite"),
            "duree_s": round(v.get("duree") or 0), "clips": clips, "plans": len(plans),
            "heure_ottawa": JOURS[pub.astimezone(OTTAWA).weekday()] + pub.astimezone(OTTAWA).strftime(" %H h") if pub else None,
            "musique": v.get("credit_musique"), "note_controle": (v.get("controle") or {}).get("note"),
            "avis_createur": " ".join(x for x in (v.get("note_createur"), v.get("avis_pouce"), v.get("avis_createur")) if x) or None,
        })
    return out


def palmares():
    ls = lignes()
    par = {}
    for l in ls: par.setdefault(l["compte"], []).append(l)
    md = [f"# Palmarès des chaînes ({datetime.datetime.now(OTTAWA):%d/%m/%Y %H h} Ottawa)",
          "_Vues à 48 h comparées à la médiane de la chaîne. Relu par le rédacteur avant chaque vidéo._", ""]
    for cid, l in sorted(par.items()):
        med = statistics.median([x["vues_ref"] for x in l if not x["jeune"]] or [x["vues_ref"] for x in l]) or 1
        for x in l:
            x["indice"] = round(x["vues_ref"] / max(med, 1), 2)
            assez = x["vues_ref"] >= 30                 # sous 30 vues, ×3 ne veut rien dire
            if x["jeune"]: x["verdict"] = "carton (en cours)" if assez and x["indice"] >= 3 else "en cours"
            else: x["verdict"] = ("carton" if assez and x["indice"] >= 3 else "bon" if assez and x["indice"] >= 1.5
                                  else "flop" if x["indice"] <= 1 / 3 else "moyen")
            x["engagement"] = round(100 * (x["likes"] + 3 * x["commentaires"]) / max(x["vues"], 1), 1)
        l.sort(key=lambda x: -x["vues_ref"])
        md += [f"## {cid} — médiane {med:g} vues à 48 h, {len(l)} vidéos", "",
               "| Vues (48 h) | Indice | Verdict | Engag. % | Regardé % | Format | Durée | Heure | Titre |", "|---|---|---|---|---|---|---|---|---|"]
        for x in l:
            md.append(f"| {x['vues']} ({x['vues_ref']}) | ×{x['indice']} | {x['verdict']} | {x['engagement']} | "
                      f"{'' if x['regarde_pct'] is None else round(x['regarde_pct'])} | {x['format'] or ''} | {x['duree_s']} s | "
                      f"{x['heure_ottawa'] or ''} | {(x['titre'] or '')[:70].replace('|', '/')} |")
        md.append("")
    A().mkdir(parents=True, exist_ok=True)
    (A() / "palmares.json").write_text(json.dumps(par, ensure_ascii=False, indent=1) + "\n")
    (A() / "palmares.md").write_text("\n".join(md) + "\n")
    print(f"palmarès : {len(ls)} vidéos publiques, {len(par)} chaînes", flush=True)
    return par


def _fiche(x):
    return (f"« {x['titre']} » : {x['vues']} vues ({x['verdict']}, ×{x['indice']} la médiane), {x['likes']} likes, "
            f"{x['commentaires']} commentaires" + (f", regardée à {round(x['regarde_pct'])} %" if x.get("regarde_pct") else "")
            + f" ; format {x['format'] or '?'}, {x['duree_s']} s, {x['clips']} plans de clips / {x['plans']}, publiée {x['heure_ottawa']} (Ottawa)"
            + (f" ; avis du créateur : {x['avis_createur']}" if x.get("avis_createur") else ""))


def lecons(cid, par=None, forcer=False):
    """Une IA légère compare tops et flops de la chaîne → leçons courtes. Au plus une fois par jour et par chaîne."""
    f = A() / "lecons" / f"{cid}.md"
    if f.exists() and not forcer and (datetime.datetime.now().timestamp() - f.stat().st_mtime) < 20 * 3600:
        return f.read_text()
    par = par or json.loads((A() / "palmares.json").read_text())
    l = [x for x in par.get(cid, []) if not x["jeune"] or x["verdict"].startswith("carton")]
    if len(l) < 3: return ""
    autres = [x for c, xs in par.items() if c != cid for x in xs if x["verdict"] == "carton"]
    try: avis = [ligne for ligne in (A() / "apprentissages.md").read_text().splitlines() if cid in ligne.lower() or "créateur" in ligne][-12:]
    except Exception: avis = []
    texte = (f"Chaîne YouTube Shorts « {cid} ». Ses vidéos publiées, de la plus vue à la moins vue :\n"
             + "\n".join("- " + _fiche(x) for x in l)
             + ("\n\nCartons des autres chaînes du même créateur :\n" + "\n".join("- " + _fiche(x) for x in autres[:4]) if autres else "")
             + ("\n\nNotes et avis déjà relevés :\n" + "\n".join(avis) if avis else "")
             + "\n\nCompare ce qui distingue les vidéos qui marchent de celles qui ne marchent pas : sujet, angle, promesse du "
               "titre, format, présence de vrais clips, durée, heure de sortie, engagement. Ne conclus rien d'un seul cas sans le "
               "dire. Réponds en français, en 8 puces maximum, de la forme « FAIRE : … » ou « ÉVITER : … » ou « TESTER : … » "
               "(une idée de sujet ou de format à essayer pour gagner vues, likes, commentaires et abonnés). Pas d'introduction.")
    from .llm import demander
    try: rep, qui = demander([{"role": "user", "content": texte}], max_tokens=900, temperature=0.4, leger=True)
    except Exception as e:
        print(f"  leçons {cid} : IA indisponible ({e})"[:200], flush=True)
        return f.read_text() if f.exists() else ""
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"_Leçons du {datetime.datetime.now(OTTAWA):%d/%m/%Y} ({qui}), tirées de {len(l)} vidéos_\n\n{rep.strip()}\n")
    print(f"  leçons {cid} ({qui}) écrites", flush=True)
    return f.read_text()


def pour_redacteur(cid):
    """Ce que le rédacteur doit savoir avant d'écrire pour cette chaîne (vide si pas encore de données)."""
    try: par = palmares()
    except Exception as e:
        print("  palmarès indisponible :", e, flush=True); return ""
    l = par.get(cid, [])
    if not l: return ""
    mures = [x for x in l if not x["jeune"]]
    hauts = [x for x in l if x["verdict"].startswith("carton") or x["verdict"] == "bon"][:3]
    bas = [x for x in mures if x["verdict"] == "flop"][-3:]
    morceaux = []
    if hauts: morceaux.append("CE QUI A MARCHÉ SUR CETTE CHAÎNE (s'en inspirer : même type de sujet, d'angle, de titre) :\n" + "\n".join("- " + _fiche(x) for x in hauts))
    if bas: morceaux.append("CE QUI N'A PAS MARCHÉ (ne pas refaire le même angle) :\n" + "\n".join("- " + _fiche(x) for x in bas))
    try: le = lecons(cid, par)
    except Exception as e: le = ""; print("  leçons :", e, flush=True)
    if le: morceaux.append("LEÇONS TIRÉES DES CHIFFRES :\n" + re.sub(r"^_.*_\n+", "", le).strip())
    return "\n\n".join(morceaux)


def _racines(t):
    from unicodedata import normalize
    t = normalize("NFKD", (t or "").lower()).encode("ascii", "ignore").decode()
    return {m[:5] for m in re.findall(r"[a-z]{5,}", t)} - {"apres", "avant", "comme", "toute", "cette", "contr", "quand", "plus"}


def favoris_en_tete(cid, sujets):
    """Exploiter / explorer : le sujet qui ressemble le plus aux cartons de la chaîne passe en premier ;
    les autres gardent leur ordre (on continue d'essayer d'autres choses)."""
    try: par = json.loads((A() / "palmares.json").read_text())
    except Exception: return sujets
    l = par.get(cid, [])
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
