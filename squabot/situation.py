"""Tableau de situation d'un sujet (11/12, créateur : « le bot a plein d'outils, mais ils ne travaillent pas main dans la
main »). Un seul endroit où chaque outil dépose ce qu'il a trouvé sur le clip — ce que l'œil a vu (personnages), ce
qui est écrit à l'image, ce qui est dit, ce que dit le post — et des règles « ce qui manque → quel outil appeler »,
avec un budget. Aujourd'hui : savoir QUI est à l'image et qui est seulement cité, corriger le dossier quand les images
le contredisent, chercher le rôle d'une personne que la fiche ne présente pas. Chaque décision est notée au journal."""
import re, unicodedata


def _n(t):
    t = unicodedata.normalize("NFD", str(t).lower())
    return re.sub(r"[^a-z0-9 ]+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn"))


def tableau(clips):
    """Ce que les outils savent déjà du ou des clips : {vu, ecran, dit, post, compris (bool)}, textes normalisés."""
    vu, ecran, dit, post, compris = [], [], [], [], False
    for o in clips or []:
        v = o.get("vu") or {}
        post.append(str((v.get("post") or {}).get("texte") or o.get("texte") or ""))
        for m in v.get("medias") or []:
            c = m.get("comprendre") or {}
            if isinstance(c, dict) and (c.get("personnages") or c.get("moments")):
                compris = True
                vu += [f"{p.get('nom', '')}" for p in c.get("personnages") or [] if isinstance(p, dict)]
                vu += [str(x.get("quoi") or "") for x in c.get("moments") or [] if isinstance(x, dict)]
            ecran += [str(t.get("texte") or "") for t in m.get("textes_ecran") or [] if isinstance(t, dict)]
            dit += [str(p.get("texte") or "") for p in m.get("paroles") or [] if isinstance(p, dict)]
    return {"vu": _n(" ".join(vu)), "ecran": _n(" ".join(ecran)), "dit": _n(" ".join(dit)), "post": _n(" ".join(post)), "compris": compris}


def a_l_image(nom, t):
    """(True|False|None, preuve) : la personne est-elle à l'image ? True si l'œil l'a nommée ou si son nom est écrit à
    l'écran ; False si le clip a été compris et qu'elle n'y figure pas ; None si le bot n'a pas regardé le clip."""
    cles = [x for x in _n(nom).split() if len(x) >= 4 and x not in ("junior", "senior", "saint")] or [x for x in _n(nom).split() if len(x) >= 3]
    if not cles: return None, "nom vide"
    motif = r"\b(?:" + "|".join(map(re.escape, cles)) + ")"        # « Vinicius Junior » = « Vinicius Jr. » : un mot du nom suffit
    for ou, lib in (("vu", "vue par l'œil"), ("ecran", "nom écrit à l'écran")):
        if re.search(motif, t.get(ou) or ""): return True, lib
    if t.get("compris"):
        return False, "citée par la voix du clip, absente des images" if re.search(motif, t.get("dit") or "") else "absente des images comprises"
    return None, "clip pas encore compris"


def completer(matiere, fiche, chercher=None, demander=None, budget=2):
    """Passe les règles sur la fiche du dossier. → (fiche corrigée, journal des décisions)."""
    journal = []
    if not fiche: return fiche, journal
    t = tableau(matiere.get("clips"))
    for p in fiche.get("personnes") or []:
        avant = p.get("visible")
        v, preuve = a_l_image(p.get("nom"), t)
        if v is not None and v != avant:                     # les images priment sur ce que l'IA de texte a supposé
            p["visible"] = v
            journal.append(f"{p['nom']} : {'à l image' if v else 'pas à l image'} ({preuve})" + ("" if avant is None else " — le dossier disait l'inverse"))
    # personne sans présentation : une recherche, une phrase (dans la limite du budget)
    for p in fiche.get("personnes") or []:
        if budget <= 0 or len(p.get("role") or "") >= 6: continue
        budget -= 1
        try:
            if chercher is None:
                from .redacteur import articles as chercher
            arts = chercher(f"{p['nom']} qui est", 2)
            if not arts: journal.append(f"{p['nom']} : rôle inconnu, aucune source → désignée par ce qu'on voit"); continue
            if demander is None:
                from .llm import demander
            rep, _ = demander([{"role": "user", "content": "En trois à six mots, sans phrase, qui est " + p["nom"] + " d'après ces textes ? "
                                "Réponds « inconnu » si ce n'est pas dit.\n\n" + "\n\n".join(f"{a.get('titre')}\n{str(a.get('texte'))[:700]}" for a in arts)}],
                              temperature=0.1, max_tokens=40, leger=True)
            role = str(rep).strip().strip(".«»\" ")[:60]
            if role and "inconnu" not in role.lower(): p["role"] = role; journal.append(f"{p['nom']} : rôle trouvé par recherche (« {role} »)")
            else: journal.append(f"{p['nom']} : rôle introuvable dans les sources")
        except Exception as e: journal.append(f"{p['nom']} : recherche du rôle impossible ({str(e)[:60]})")
    for l in journal: print("  situation :", l, flush=True)
    return fiche, journal
