"""07/12 (créateur : « il nous manque des effets, des sound effects et du montage 2026 ; Gemini sait comment les chaînes
virales qui font des millions de vues montent les leurs ») : Gemini 4 regarde et écoute les Shorts hors norme de chaque
niche (radar viraux.json) et relève leur MONTAGE à la seconde (coupes, zooms, bruitages et sur quel moment, musique,
sous-titres, effets). Le code en tire la bible de montage de chaque chaîne → data/analyse/montage_viral.yaml (+ .md),
lue par le réalisateur Gemini avant chaque fabrication. On copie la technique, jamais le contenu.

    python -m squabot montage-viral [vidéos par chaîne]"""
import collections, json, os, statistics, urllib.request
from . import config, niche, recette

MODELES = ("gemini-4-carbon", "gemini-4-neon", "gemini-3.8-flash")


def etudier():
    """07/12 (créateur : « Gemini peut nous dire la recette de cette vidéo : humour, écriture, naturel, dialecte ? la première
    image donne envie de cliquer ») : les Shorts que le créateur a choisis (data/analyse/a_etudier.txt) sont étudiés UNE fois
    (data/analyse/etudes/<id>.json) ; leurs règles « à copier » sont lues par le rédacteur de toutes les chaînes."""
    a = config.RACINE / "data" / "analyse"
    f = a / "a_etudier.txt"
    if not f.exists(): return
    cles = [c for c in ((os.environ.get("GEMINI_API_KEY") or "").strip(), (os.environ.get("GEMINI_CLE_PRO") or "").strip()) if c]
    for ligne in f.read_text().splitlines():
        yid = ligne.split("#")[0].strip()
        if not yid: continue
        sortie = a / "etudes" / f"{yid}.json"
        if sortie.exists(): continue
        corps = {"contents": [{"parts": [{"file_data": {"file_uri": f"https://www.youtube.com/shorts/{yid}", "mime_type": "video/*"}},
                                         {"text": recette.texte("montage_viral.ETUDE")}]}],
                 "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2, "maxOutputTokens": 6000}}
        for m in MODELES:
            try:
                from . import budget
                for cle in cles:
                    try:
                        t = "".join(p.get("text", "") for p in budget.gemini(cle, m, corps, 300)["candidates"][0]["content"]["parts"])
                        d = json.loads(t[t.find("{"): t.rfind("}") + 1]); d.update(modele=m, id=yid)
                        sortie.parent.mkdir(parents=True, exist_ok=True); sortie.write_text(json.dumps(d, ensure_ascii=False, indent=1))
                        print(f"étude {yid} faite ({m})", flush=True); raise StopIteration
                    except StopIteration: raise
                    except Exception as e: print(f"  étude {yid} {m} : {str(e)[:80]}", flush=True)
            except StopIteration: break


def lecons_etudes(n=12):
    """Règles « à copier » des Shorts étudiés, pour le rédacteur (texte vide si aucune étude)."""
    regles = []
    for f in sorted((config.RACINE / "data" / "analyse" / "etudes").glob("*.json")):
        try: d = json.loads(f.read_text())
        except Exception: continue
        regles += [str(x) for x in d.get("a_copier") or []]
        if d.get("premiere_image"): regles.append("Première image : " + str(d["premiere_image"]))
    regles = list(dict.fromkeys(regles))[-n:]
    return ("RECETTES DE SHORTS QUI MARCHENT (choisis par le créateur ; copie la technique, jamais le contenu) :\n- "
            + "\n- ".join(regles)) if regles else ""


def regarder(yid, compte=None):
    """Relevé de montage d'un Short YouTube (Gemini lit la vidéo directement depuis YouTube). Mis en cache."""
    f = config.RACINE / "data" / "analyse" / "montage_viral" / f"{yid}.json"
    ancien = json.loads(f.read_text()) if f.exists() else None
    if ancien and "transitions" in ancien:
        if compte and ancien.get("compte") in (None, compte) and ancien.get("theme") != niche.theme(compte):
            ancien.update(compte=compte, theme=niche.theme(compte), le=niche._maintenant())   # revu pour la niche actuelle
            try: f.write_text(json.dumps(ancien, ensure_ascii=False, indent=1))
            except OSError: pass
        return ancien   # relevé ancien : refait une fois avec la consigne élargie, gardé si échec
    corps = {"contents": [{"parts": [{"file_data": {"file_uri": f"https://www.youtube.com/shorts/{yid}", "mime_type": "video/*"}},
                                     {"text": recette.texte("montage_viral.CONSIGNE")}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1, "maxOutputTokens": 6000}}
    cles = [c for c in ((os.environ.get("GEMINI_API_KEY") or "").strip(), (os.environ.get("GEMINI_CLE_PRO") or "").strip()) if c]
    for m in MODELES:
        for cle in cles:
            try:
                from . import budget           # 07/12 : clé payante comptée et plafonnée aux crédits de l'abonnement
                t = "".join(p.get("text", "") for p in budget.gemini(cle, m, corps, 300)["candidates"][0]["content"]["parts"])
                d = json.loads(t[t.find("{"): t.rfind("}") + 1]); d["modele"] = m
                if compte:                               # 11/12 : chaque relevé sait pour quelle chaîne il a été fait (cumul)
                    d.update(compte=compte, theme=niche.theme(compte), le=niche._maintenant())   # 12/12 : et pour quelle niche
                f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(d, ensure_ascii=False, indent=1))
                return d
            except Exception as e:
                print(f"  {yid} {m} : {getattr(e, 'read', lambda: b'')()[:160]!r} {str(e)[:60]}", flush=True)
    return ancien


def _num(x):
    try: return float(x)
    except Exception: return None


def synthese(releves):
    """Chiffres de la niche à partir des relevés : rythme des coupes, zooms, bruitages par moment, sous-titres, effets."""
    rel = [r for r in releves if r and _num(r.get("duree"))]
    if not rel: return {}
    plans, zooms, brs, eff = [], [], collections.Counter(), collections.Counter()
    par_moment = collections.defaultdict(collections.Counter)
    pos, mpe, anim, vol, couleurs, secrets, accroches = (collections.Counter(), [], collections.Counter(), collections.Counter(),
                                                        collections.Counter(), [], [])
    debut = collections.Counter()
    autres = {k: collections.Counter() for k in ("transitions", "incrustations", "motion")}
    consignes, etal = [], collections.Counter()
    for r in rel:
        d = _num(r["duree"]); n = len([c for c in r.get("coupes") or [] if _num(c) is not None])
        plans.append(d / (n + 1)); zooms.append(10 * len(r.get("zooms") or []) / d)
        for b in r.get("bruitages") or []:
            if not isinstance(b, dict): continue
            brs[b.get("type")] += 1; par_moment[b.get("moment") or "autre"][b.get("type")] += 1
            if (_num(b.get("t")) or 99) < 1.5: debut[b.get("type")] += 1
        for e in r.get("effets") or []:
            if isinstance(e, dict): eff[e.get("type")] += 1
        for k, c in autres.items():
            for e in r.get(k) or []:
                if isinstance(e, dict) and e.get("type"): c[str(e["type"]).lower()] += 1
        consignes += [str(c) for c in r.get("consignes") or [] if c]
        if r.get("etalonnage"): etal[str(r["etalonnage"])] += 1
        st = r.get("sous_titres") or {}
        pos[st.get("position")] += 1; anim[st.get("animation")] += 1
        if _num(st.get("mots_par_ecran")): mpe.append(_num(st["mots_par_ecran"]))
        for c in st.get("couleurs") or []: couleurs[str(c).lower()] += 1
        vol[(r.get("musique") or {}).get("volume")] += 1
        if r.get("secret"): secrets.append(r["secret"])
        if r.get("accroche"): accroches.append(r["accroche"])
    k = len(rel)
    return {"videos": k,
            "secondes_par_plan": round(statistics.median(plans), 2),
            "zooms_par_10s": round(statistics.median(zooms), 1),
            "bruitages_par_video": round(sum(brs.values()) / k, 1),
            "bruitages_frequents": [t for t, _ in brs.most_common(8) if t],
            "bruitage_par_moment": {m: [t for t, _ in c.most_common(3) if t] for m, c in par_moment.items()},
            "bruitage_d_ouverture": [t for t, _ in debut.most_common(3) if t],
            "effets_frequents": [t for t, _ in eff.most_common(8) if t],
            "sous_titres": {"position": pos.most_common(1)[0][0], "mots_par_ecran": round(statistics.median(mpe)) if mpe else None,
                            "animation": anim.most_common(1)[0][0], "couleurs": [c for c, _ in couleurs.most_common(3)]},
            "musique_volume": vol.most_common(1)[0][0],
            **{f"{k}_frequentes": [t for t, _ in c.most_common(8)] for k, c in autres.items()},
            "etalonnage": [t for t, _ in etal.most_common(3)],
            "consignes": list(dict.fromkeys(consignes))[:15],
            "secrets": secrets[:8], "accroches": accroches[:5]}


def anciens(compte):
    """Tous les relevés déjà en mémoire pour cette chaîne."""
    out = []
    for f in sorted((config.RACINE / "data" / "analyse" / "montage_viral").glob("*.json")):
        try: d = json.loads(f.read_text())
        except ValueError: continue
        if d.get("compte") == compte and not d.get("douteux") and niche.valide(compte, d.get("le"), d.get("theme")): out.append(d)
    return out


def rythme_viral():
    """{chaîne: {"n", "coupes_min", "premiere_coupe_s", "duree"}} : le rythme médian des Shorts viraux étudiés, par chaîne."""
    par = {}
    for f in (config.RACINE / "data" / "analyse" / "montage_viral").glob("*.json"):
        try: d = json.loads(f.read_text())
        except ValueError: continue
        c, du = d.get("coupes") or [], _num(d.get("duree"))
        if (d.get("compte") and c and du and not d.get("douteux") and niche.valide(d["compte"], d.get("le"), d.get("theme"))):
            par.setdefault(d["compte"], []).append((60 * len(c) / du, _num(c[0]) or 0, du))
    med = lambda l, k: round(statistics.median(x[k] for x in l), 1)
    return {c: {"n": len(l), "coupes_min": med(l, 0), "premiere_coupe_s": med(l, 1), "duree": med(l, 2)} for c, l in par.items()}


def bible(par_chaine=10):
    try: etudier()
    except Exception as e: print("études :", e, flush=True)
    import yaml
    from . import decortiquer
    f = config.RACINE / "data" / "analyse" / "viraux.json"
    trouves = decortiquer.chercher_viraux(par_chaine) if os.environ.get("YOUTUBE_API_KEY") else json.loads(f.read_text())
    out, md = {}, ["# Bible de montage des Shorts viraux", "",
                   "_Gemini a regardé et écouté les Shorts hors norme de chaque niche ; on copie la technique, jamais le contenu._", ""]
    for compte, liste in trouves.items():
        liste = [s for s in liste if niche.valide(compte, None, s.get("theme"))]   # 12/12 : radar de la niche actuelle
        rel = [regarder(s["id"], compte) for s in liste[:par_chaine]]
        # 11/12 (créateur : « on est novices, il y a de meilleurs exemples ») : la bible se refaisait à chaque passage avec
        # les seuls Shorts du jour (3 à 6 par chaîne) ; elle cumule maintenant TOUS les relevés déjà faits pour la chaîne.
        rel = [r for r in rel if r] + [r for r in anciens(compte) if r not in rel]
        s = synthese(rel)
        if not s: continue
        s["theme"] = niche.theme(compte)                 # 12/12 (leçon niche-change-tout) : bible tamponnée de sa niche
        out[compte] = s
        md += [f"## {compte} ({s['videos']} Shorts)", "",
               f"- Un plan toutes les **{s['secondes_par_plan']} s**, {s['zooms_par_10s']} zooms / 10 s, {s['bruitages_par_video']} bruitages par vidéo",
               f"- Bruitages : {', '.join(s['bruitages_frequents'])} ; à l'ouverture : {', '.join(s['bruitage_d_ouverture']) or '—'}",
               "- Par moment : " + " ; ".join(f"{m} → {', '.join(t)}" for m, t in s["bruitage_par_moment"].items()),
               f"- Effets : {', '.join(s['effets_frequents'])}",
               f"- Sous-titres : {s['sous_titres']} ; musique {s['musique_volume']}",
               f"- Transitions : {', '.join(s['transitions_frequentes']) or '—'} ; incrustations : {', '.join(s['incrustations_frequentes']) or '—'} ; motion : {', '.join(s['motion_frequentes']) or '—'}",
               *[f"  - {c}" for c in s["consignes"][:8]],
               "- Secrets : " + " / ".join(s["secrets"][:5]), ""]
    if not out:   # leçon bible-jamais-videe : quota épuisé → on garde la bible d'avant
        print("aucun relevé lisible : bible inchangée"); return
    (config.RACINE / "data" / "analyse" / "montage_viral.yaml").write_text(yaml.safe_dump(out, allow_unicode=True, sort_keys=False))
    (config.RACINE / "data" / "analyse" / "montage_viral.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    if os.environ.get("GITHUB_ACTIONS"):
        for c, x in out.items():
            print(f"::notice title=bible {c}::" + json.dumps({k: x[k] for k in x if k not in ("accroches",)}, ensure_ascii=False)[:3000])
    return out


def pour(compte):
    """Bible de la chaîne (dict vide si pas encore faite)."""
    import yaml
    f = config.RACINE / "data" / "analyse" / "montage_viral.yaml"
    try: b = (yaml.safe_load(f.read_text()) or {}).get(compte) or {}
    except Exception: return {}
    return b if niche.valide(compte, None, b.get("theme")) else {}        # bible d'une ancienne niche : ignorée
