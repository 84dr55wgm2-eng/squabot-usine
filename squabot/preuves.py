"""Preuves (13/12, créateur : « le problème des choses inventées… ça fait trop » ; demande 36, réponse de Chat :
« aucune assertion factuelle sans preuve vérifiable ; preuve absente = réparer ou attendre, pas déclarer faux »).

Premier garde-fou, mesuré sur 10 vrais scripts et leurs vraies sources (42 affirmations, dont 4 détails ajoutés hors
sources : « 19 ans », « sur RMC », « 35 mètres », « à la pause ») : chaque NOMBRE et chaque NOM PROPRE dit par le script
doit se trouver dans ce que le bot a vraiment lu (articles, légende et paroles des clips, textes à l'écran) ; un nombre
suivi d'une unité doit y avoir la même sorte d'unité (« 35 mètres » alors que la source dit « 35 ans »).
Les juges NLI proposés par Chat (DistilCamemBERT et mDeBERTa, licence MIT) ont été mesurés sur les mêmes phrases :
11 à 17 fausses alertes sur 38 phrases justes. Ils ne décident donc rien ici.
Le dossier de contexte n'est PAS une preuve : il est écrit par une IA à partir des sources (Chat : un article sur Espart a
contaminé une phrase sur Cubarsí). Les réactions du public non plus (le ton, jamais des faits)."""
import json
import os
import re
import unicodedata

from .voix import NOMBRES, dit

GROUPES = re.compile(r"(?<!\d)(\d{1,3})((?:[   .]\d{3})+)(?!\d)")
SANS = {"un", "une", "et", "zero"}          # « un partout », « zéro solution » : façons de parler, pas des chiffres sourcés
# Sortes d'unités : un nombre dit avec une unité doit exister dans les sources avec une unité de la même sorte.
UNITES = [{"metre", "metres", "m", "km", "kilometre", "kilometres", "centimetres", "cm"},
          {"an", "ans", "annee", "annees", "age"}, {"mois"}, {"semaine", "semaines"}, {"jour", "jours"},
          {"heure", "heures", "h"}, {"minute", "minutes", "min", "eme", "minute"}, {"seconde", "secondes", "s"},
          {"but", "buts", "goal", "goals", "gol", "goles"}, {"point", "points", "pts"},
          {"match", "matchs", "selection", "selections", "cape", "capes", "rencontre", "rencontres", "caps", "apparitions"},
          {"euro", "euros", "eur"}, {"dollar", "dollars", "usd"},
          {"vue", "vues", "views", "abonne", "abonnes", "followers", "likes", "fans"},
          {"titre", "titres", "trophee", "trophees", "sacre", "sacres", "coupes"}, {"kilo", "kilos", "kg"}]
DE = {"de", "d", "des", "du"}
# Mots qui prennent une majuscule en tête de réplique ou de citation sans être des noms propres.
STOP_MAJ = set("le la les l un une des de du d et ou mais donc or ni car ce cet cette ces c ca il elle ils elles on je tu nous vous "
               "sa son ses leur leurs mon ma mes ton ta tes qui que quoi quand comment pourquoi ou oui non si sauf "
               "dis abonne partage lache regarde merci bravo bon bah ah oh eh wow ok xxl mdr lol wtf goat top".split())


def colle(t):
    """« 32 891 874 » → « 32891874 » (les milliers séparés par une espace forment un seul nombre)."""
    return GROUPES.sub(lambda m: m.group(1) + re.sub(r"[   .]", "", m.group(2)), str(t))


def _ascii(t):
    return unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().lower()


ANNEE = re.compile(r"(?<!\d)(1\d{3}|20\d{2})(?!\d)")


def plat(t):
    """Texte comparable : chiffres en lettres comme la voix les dit, sans accents ni ponctuation, entouré d'espaces.
    13/12 (Arsenal–PSG, fausse alerte « deux mille vingt-neuf » alors que la source dit « juin 2029 ») : la voix garde les
    années en chiffres (le moteur de voix les lit), mais un script les écrit souvent en lettres ; ici, les deux deviennent
    des lettres (leçon annees-en-lettres)."""
    from .oral import nombre_fr
    t = ANNEE.sub(lambda m: nombre_fr(int(m.group(0))), dit(colle(t)))
    return " " + " ".join(re.findall(r"[a-z0-9]+", _ascii(t))) + " "


def _clip_textes(c):
    vu = (c.get("vu") or {}) if isinstance(c, dict) else {}
    out = [str((vu.get("post") or {}).get("texte") or c.get("texte") or "") if isinstance(c, dict) else ""]
    for m in vu.get("medias") or []:
        out += [p.get("texte", "") for p in m.get("paroles") or [] if isinstance(p, dict)]
        out += [p.get("texte", "") for p in m.get("textes_ecran") or [] if isinstance(p, dict)]
        comp = m.get("comprendre")
        if isinstance(comp, dict):        # ce que l'œil a vu (noms reconnus, résumé) : lu, mais pas une source écrite
            out += [str(comp.get(k) or "") for k in ("resume", "titre", "contexte")]
            out += [str(p.get("nom") or "") for p in comp.get("personnages") or [] if isinstance(p, dict)]
    return out


def texte_sources(matiere):
    """Tout ce que le bot a lu pour écrire ce script (jamais le dossier, jamais les réactions du public)."""
    m = matiere or {}
    out = [str(m.get("sujet") or "")]
    for a in m.get("articles") or []:
        if isinstance(a, dict): out += [str(a.get("titre") or ""), str(a.get("texte") or "")]
    for c in m.get("clips") or []: out += _clip_textes(c)
    for k in ("texte", "legende", "post"):
        if isinstance(m.get(k), str): out.append(m[k])
    return "\n".join(x for x in out if x and x.strip())


def _sorte(mot):
    return next((i for i, g in enumerate(UNITES) if mot in g), None)


def _unite_apres(jetons, i):
    """Sorte d'unité qui suit le nombre finissant au jeton i (« 35 mètres », « 145 sélections », « 4 mois de prison »)."""
    for j in range(i + 1, min(i + 4, len(jetons))):
        if jetons[j] in DE: continue
        return _sorte(jetons[j])
    return None


NB = r"(?:" + "|".join(sorted(NOMBRES - {"et"}, key=len, reverse=True)) + r")"
SUITE_NB = re.compile(r"\b" + NB + r"(?:\s+(?:et\s+)?" + NB + r")*\b|\b(?:1[0-9]|20)\d\d\b")


def nombres_absents(phrase, src_plat):
    """Nombres du script absents des sources, ou présents seulement avec une autre sorte d'unité."""
    p = plat(phrase).strip()
    jet = p.split(); s_jet = src_plat.split(); out = []
    for m in SUITE_NB.finditer(p):
        n = m.group(0).strip()
        if n in SANS or not n: continue
        if f" {n} " not in src_plat:
            out.append(n); continue
        fin = len(p[:m.end()].split()) - 1
        u = _unite_apres(jet, fin)
        vals = [w for w in n.split() if w not in ("et",)]
        if u is None or not any(w not in ("un", "une", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf") for w in vals):
            continue                       # petit nombre (« deux buts » contre « 2-0 ») : l'unité ne se vérifie pas
        k = len(n.split()); sortes = set()
        for i in range(len(s_jet) - k + 1):
            if s_jet[i:i + k] == n.split():
                s = _unite_apres(s_jet, i + k - 1)
                if s is not None: sortes.add(s)
        if sortes and u not in sortes:
            out.append(f"{n} {jet[fin + 1] if fin + 1 < len(jet) else ''}".strip())
    return out


def noms_absents(phrase, src_plat, capitales=True):
    """Noms propres du script (majuscule hors début de phrase ou de citation) absents des sources.
    capitales=False : les mots tout en capitales (étiquettes d'écran : MAN UTD, PSG) ne sont pas des noms à retrouver."""
    out = []
    for bout in re.split(r"[.!?…:;«»\"“”()\n]+", str(phrase)):
        mots = re.findall(r"[A-Za-zÀ-ÿ][\w'’-]*", bout)
        for i, w in enumerate(mots):
            if i == 0 or not w[0].isupper(): continue
            if not capitales and len(w) > 1 and w.isupper(): continue
            for u in w.replace("’", "'").split("-"):
                u = u.split("'")[-1]
                b = _ascii(u)
                if len(b) < 3 or b in STOP_MAJ or not u[:1].isupper(): continue
                if f" {b[:max(4, len(b) - 2)]}" not in src_plat and f" {b} " not in src_plat:
                    out.append(u)
    return list(dict.fromkeys(out))


def verifier(script, matiere):
    """→ [(phrase, [détails absents des sources])] pour chaque phrase du script qui en contient."""
    src = plat(texte_sources(matiere))
    if len(src) < 40: return []           # rien de lu (récit de fiction, essai) : rien à comparer
    out = []
    for ph in [x.strip() for x in re.split(r"\n+", str(script or "")) if x.strip()]:
        a = nombres_absents(ph, src) + noms_absents(ph, src)
        if a: out.append((ph, a))
    return out


CLES_MOTION = ("texte", "titre", "legende", "sous_titre")


def textes_ecran(v):
    """[(où, texte)] : ce que la vidéo ÉCRIT (étiquettes et titres animés des plans, miniature, titres YouTube).
    13/12 : « 35 MÈTRES » s'affichait sur Matic alors qu'aucune source ne le dit : l'écran se vérifie comme la voix."""
    out = []
    for i, p in enumerate(v.get("plans") or []):
        if not isinstance(p, dict): continue
        if isinstance(p.get("texte"), str): out.append((("plan", i), p["texte"]))
        m = p.get("motion") if isinstance(p.get("motion"), dict) else {}
        for k in CLES_MOTION:
            if isinstance(m.get(k), str): out.append((("motion", i, k), m[k]))
    mi = v.get("miniature") if isinstance(v.get("miniature"), dict) else {}
    for k in ("titre", "tampon"):
        if isinstance(mi.get(k), str): out.append((("miniature", k), mi[k]))
    if isinstance(v.get("titre"), str): out.append((("titre",), v["titre"]))
    for j, t in enumerate(v.get("titres_possibles") or []):
        if isinstance(t, str): out.append((("titres_possibles", j), t))
    return [(o, t.strip()) for o, t in out if t.strip()]


def ecran_absents(v, src):
    """[(où, texte, absents)] : textes écrits dont un nombre ou un nom manque aux sources (src = plat des sources)."""
    out = []
    for o, t in textes_ecran(v):
        a = nombres_absents(t, src) + noms_absents(t, src, capitales=False)
        if a: out.append((o, t, a))
    return out


def reparer_ecran(v, matiere):
    """Répare l'écran au lieu de jeter le script (un script Gemini refusé est perdu) : une étiquette fautive se retire, un
    titre animé fautif reprend la phrase dite à ce moment si elle est propre, un titre proposé fautif est écarté, le titre
    cède la place à un titre proposé propre, la miniature perd le texte fautif.
    → ce qui a été changé (court) ; ce qui reste fautif est reproché par a_l_ecriture."""
    src = plat(texte_sources(matiere))
    if len(src) < 40: return []
    faits, ecartes = [], set()
    for o, t, a in ecran_absents(v, src):
        if o[0] == "plan":
            v["plans"][o[1]].pop("texte", None); faits.append(f"étiquette « {t[:40]} » retirée ({', '.join(a)})")
        elif o[0] == "motion":
            p = v["plans"][o[1]]; m = p["motion"]; voix = str(p.get("a") or "").strip()
            if o[2] == "texte" and voix and not (nombres_absents(voix, src) + noms_absents(voix, src)):
                m["texte"] = voix.upper(); faits.append(f"titre animé « {t[:40]} » → « {m['texte'][:40]} »")
            else:
                m.pop(o[2], None); faits.append(f"« {t[:40]} » retiré de l'animation ({', '.join(a)})")
        elif o[0] == "miniature":
            v["miniature"].pop(o[1], None); faits.append(f"miniature : « {t[:40]} » retiré ({', '.join(a)})")
        elif o[0] == "titres_possibles":
            ecartes.add(o[1]); faits.append(f"titre proposé « {t[:40]} » écarté ({', '.join(a)})")
    if ecartes:
        v["titres_possibles"] = [t for j, t in enumerate(v.get("titres_possibles") or []) if j not in ecartes]
    if any(o == ("titre",) for o, _, _ in ecran_absents(v, src)):
        propre = next((x for x in v.get("titres_possibles") or [] if isinstance(x, str) and x.strip()), None)
        if propre: faits.append(f"titre « {str(v.get('titre'))[:40]} » → « {propre[:40]} »"); v["titre"] = propre
    return faits


def atomique_strict(v):
    return os.environ.get("SQUABOT_PREUVES_ATOMIQUES") == "strict" and v.get("verite") == "verifiee"


def reproches_atomiques(v, matiere):
    """La porte stricte est opt-in tant que le banc réel n'a pas validé le seuil."""
    if not atomique_strict(v):
        return []
    from . import preuves_atomiques as p
    audit = p.evaluer(v.get("script"), p.sources_lues(matiere))
    return [f"affirmation {i} ({x['debut']}–{x['fin']}) : "
            + ("contredite" if x["statut"] == p.CONTREDIT else "non établie")
            + " ; vérifie la source puis ne corrige que cette plage, ou retire-la"
            for i, x in enumerate(audit, 1) if x["statut"] in (p.CONTREDIT, p.INCONNU)]


def a_l_ecriture(v, matiere):
    """Reproches bloquants pour le rédacteur (il réécrit la phrase) : un détail que rien de ce qu'il a lu ne dit."""
    out = reproches_atomiques(v, matiere)
    for ph, a in (verifier(v.get("script"), matiere) if not atomique_strict(v) else []):
        out.append("détail absent des sources : " + ", ".join(f"« {x} »" for x in a) + f" dans « {ph[:90]} » — retire-le "
                   "ou remplace-le par ce que disent les articles et le clip (jamais de chiffre, de nom ou de lieu de mémoire)")
    src = plat(texte_sources(matiere))
    if len(src) >= 40:
        for o, t, a in ecran_absents(v, src):
            out.append("détail affiché absent des sources : " + ", ".join(f"« {x} »" for x in a) + f" dans « {t[:60]} » "
                       f"({o[0]}) — écris à l'écran seulement ce que disent les sources")
    return out


def garder(v, matiere, dossier):
    """Range les sources lues à côté de la vidéo (data/videos/<id>/sources.json) : le contrôle peut les relire plus tard
    (règle 9 : un garde-fou corrige aussi le stock)."""
    try:
        from dataclasses import asdict
        from . import preuves_atomiques as p
        corpus = p.sources_lues(matiere)
        doc = {"texte": texte_sources(matiere)[:60000], "version_preuves": 2,
               "preuves_atomiques": [asdict(s) for s in corpus]}
        if v.get("verite") == "verifiee":
            doc["audit_atomique"] = p.evaluer(v.get("script"), corpus)
        (dossier / "sources.json").write_text(json.dumps(doc, ensure_ascii=False))
    except Exception as e:
        print("  preuves v2 non gardées :", type(e).__name__, flush=True)
        try: (dossier / "sources.json").write_text(json.dumps({"texte": texte_sources(matiere)[:60000]}, ensure_ascii=False))
        except Exception as e2: print("  sources non gardées :", type(e2).__name__, flush=True)


def relire(v, dossier):
    """Pour le contrôle : détails absents des sources gardées (liste vide si la vidéo n'a pas de sources gardées)."""
    try: t = json.loads((dossier / "sources.json").read_text()).get("texte") or ""
    except Exception: return []
    src = plat(texte_sources({"texte": t}))
    ecran = [(f"à l'écran : {x}", a) for _, x, a in ecran_absents(v, src)] if len(src) >= 40 else []
    return verifier(v.get("script"), {"texte": t}) + ecran


def _nom_dans(b, src_plat):
    return f" {b[:max(4, len(b) - 2)]}" in src_plat or f" {b} " in src_plat


def dementi(quoi, v, dossier):
    """13/12 (Harry Potter : « le casting de Dominic McLaughlin est totalement inventé », vidéo jetée, alors que les articles
    lus par le bot le disent mot pour mot) : l'IA juge un fait « inventé » de MÉMOIRE, et sa mémoire a une date. Réponse de
    Chat (demande 36) : preuve absente = réparer ou attendre, jamais déclarer faux sans preuve. Ici, l'inverse : si chaque nom
    propre et chaque nombre que l'accusation met en cause ET que la vidéo dit (voix ou écran) se trouve dans les sources gardées,
    l'accusation est démentie par les sources. → termes retrouvés ; liste vide = rien à démentir (pas de sources gardées, rien
    de vérifiable, ou un terme absent des sources)."""
    try: t = json.loads((dossier / "sources.json").read_text()).get("texte") or ""
    except Exception: return []
    src = plat(texte_sources({"texte": t}))
    if len(src) < 40: return []
    q = re.sub(r"\[[^\]]*\]|\((?:IA|vision)[^)]*\)", " ", str(quoi))
    dit_ = plat(" \n".join([str(v.get("script") or "")] + [x for _, x in textes_ecran(v)]))
    noms = noms_absents(q, " ")                       # tous les noms propres de l'accusation
    petits = {"deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix"}
    nbs = [m.group(0).strip() for m in SUITE_NB.finditer(plat(q))]
    nbs = [n for n in dict.fromkeys(nbs) if n and n not in SANS and not set(n.split()) <= petits]
    if any(not _nom_dans(_ascii(u), src) for u in noms) or any(f" {n} " not in src for n in nbs): return []
    termes = [u for u in noms if _nom_dans(_ascii(u), dit_)] + [n for n in nbs if f" {n} " in dit_]
    return termes                                     # vide : l'accusation ne vise rien que la vidéo dise
