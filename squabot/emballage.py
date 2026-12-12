import re
"""Emballage d'une vidéo : formules d'accroche, contrôle titre + miniature, tournoi de titres.

Idées reprises (reformulées en français, adaptées aux Shorts) de Jakeschincariol/youtube-agent-skill (MIT) :
21 formules d'accroche, titre et miniature jugés ENSEMBLE (la miniature ne répète pas le titre), « écrire dix, en
garder un ». Et de AgriciDaniel/claude-youtube (MIT) : la 1re image d'un Short est sa vraie miniature dans le fil.
"""
import json, re

FORMULES = [
    ("chiffre", "Un chiffre que personne ne connaît, dit à plat, puis sa conséquence.", "Meurt si le chiffre est flou ou sans source."),
    ("verdict", "Le jugement tranchant d'abord, la preuve ensuite (« Ce jeu est cassé, et voilà la preuve. »).", "Il faut la preuve dans les 5 s."),
    ("moment-fou", "On ouvre SUR l'image la plus folle, sans contexte, puis « attends, je t'explique ».", "L'image doit vraiment être folle dès la 1re seconde."),
    ("contre-pied", "L'idée reçue, puis on la démolit.", "Sans preuve rapide, ça sonne gratuit."),
    ("erreur", "L'erreur que tout le monde fait sans le savoir.", "L'erreur doit être courante et vérifiable en 1 s."),
    ("question", "La question exacte que le spectateur se pose (« Pourquoi personne n'a vu ça ? »).", "Doit être SA question, pas la nôtre."),
    ("avant-apres", "Deux états, une coupe entre les deux.", "Seulement avec une image qui montre les deux."),
    ("superlatif", "Le plus rapide / le pire / le seul de sa catégorie, en nommant ce qu'il bat.", "Un superlatif gratuit fait fuir."),
    ("compte-a-rebours", "Le temps borne la promesse (« En 30 secondes tu vas comprendre… »).", "Le délai doit être vrai."),
    ("personne-n-en-parle", "Le détail que personne n'a remarqué, montré à l'image.", "Il faut le montrer, pas le promettre."),
    ("resultat-de-quelqu-un", "Le résultat chiffré d'une personne publique, puis comment.", "Ne jamais inventer le chiffre."),
    ("absurde", "Une phrase impossible dite comme un fait (« Le frigo a porté plainte. »).", "Pour la fiction seulement ; l'image doit suivre."),
]
REGLES = ["La 1re phrase confirme le titre (sinon on part à 0:02).", "Une seule promesse par vidéo.",
          "Précis bat grand : « 400 à 200 000 en 7 mois » bat « une croissance énorme ».",
          "Ne jamais commencer par se présenter ni par « Salut ».",
          "La 1re image est la vraie miniature d'un Short dans le fil : elle bouge déjà et porte 2-3 mots énormes."]


def consigne():
    """Texte ajouté à la consigne du rédacteur."""
    return ("FORMULES D'ACCROCHE (choisis-en une, indique son nom dans \"formule_accroche\") :\n"
            + "\n".join(f"- {n} : {f} Piège : {p}" for n, f, p in FORMULES)
            + "\nRègles : " + " ".join(REGLES)
            + "\nTITRE ET MINIATURE = UN SEUL ENSEMBLE : le titre ≤ 60 caractères (idéal ≤ 40, le reste est coupé sur "
              "téléphone), un chiffre, un nom ou une date plutôt qu'un adjectif, 2 mots en MAJUSCULES au plus ; "
              "\"miniature.titre\" = 3 mots au plus, qui NE répètent PAS le titre (même promesse, autres mots). "
              "Donne 5 titres différents dans \"titres_possibles\" (formules différentes).")


VIDES = {"incroyable", "choquant", "fou", "dingue", "hallucinant", "inimaginable", "énorme", "jamais", "vu"}


def _mots(t): return [m for m in re.findall(r"[\wÀ-ÿ']+", (t or "").lower()) if len(m) > 2]


def controle(titre, mini=""):
    """Note sur 10 et liste des défauts d'un couple titre + texte de miniature (règles mesurables)."""
    t, d, note = (titre or "").strip(), [], 10.0
    if len(t) > 60: d.append(f"titre trop long ({len(t)} > 60)"); note -= 3
    elif len(t) > 40: d.append(f"coupé sur téléphone après 40 caractères ({len(t)})"); note -= 1
    if len(t) < 15: d.append("titre trop court pour dire la promesse"); note -= 2
    maj = [m for m in re.findall(r"\b[A-ZÀ-Ý]{3,}\b", t)]
    if len(maj) > 2: d.append(f"{len(maj)} mots en majuscules (2 au plus)"); note -= 1.5
    if not re.search(r"\d|\b[A-ZÀ-Ý][a-zà-ÿ]+\b.*\b[A-ZÀ-Ý][a-zà-ÿ]+\b", t[1:]): d.append("ni chiffre ni nom propre"); note -= 1
    vides = [m for m in _mots(t) if m in VIDES]
    if len(vides) >= 2 or (vides and len(_mots(t)) <= 4): d.append(f"mots creux : {', '.join(vides)}"); note -= 1.5
    if mini:
        mm = _mots(mini)
        if len(mini.split()) > 3: d.append(f"miniature : {len(mini.split())} mots (3 au plus)"); note -= 1
        if mm and sum(m in _mots(t) for m in mm) / len(mm) > 0.5: d.append("la miniature répète le titre"); note -= 2
    return round(max(0.0, note), 1), d


def tournoi(v, compte, tops=None):
    """Choisit le meilleur titre parmi titre + titres_possibles : contrôle mesurable puis jugement d'une IA qui
    connaît les titres gagnants de la chaîne. Écrit v["titre"], v["tournoi_titres"]. Ne lève jamais."""
    mini = (v.get("miniature") or {}).get("titre", "")
    cands = []
    from .qualite import titre_casse
    bruts = []
    for t in [v.get("titre")] + list(v.get("titres_possibles") or []):
        bruts += re.split(r'"\s*,\s*"', str(t or ""))          # 09/12 : liste JSON collée en une seule chaîne
    for t in bruts:
        t = str(t or "").strip().strip('"«»[], ')
        if titre_casse(t): continue                              # 09/12 (leçon titre-morceau-de-json)
        if t.lower() not in {c.lower() for c in cands}: cands.append(t)
    if len(cands) < 2: return v
    notes = {t: controle(t, mini) for t in cands}
    gardes = sorted(cands, key=lambda t: -notes[t][0])[:5]
    choix, pourquoi = gardes[0], "contrôle"
    try:
        from .llm import demander, extraire_json
        rep, qui = demander([{"role": "user", "content":
            f"Chaîne YouTube Shorts « {compte.get('nom', '')} ». Début du script :\n{v.get('script', '')[:500]}\n\n"
            + ("Titres qui ont le mieux marché sur la chaîne :\n" + "\n".join(f"- {x}" for x in tops[:6]) + "\n\n" if tops else "")
            + f"Texte de la miniature : « {mini} »\nCandidats (avec défauts mesurés) :\n"
            + "\n".join(f"{i + 1}. {t} — note {notes[t][0]}/10 {notes[t][1] or ''}" for i, t in enumerate(gardes))
            + "\n\nLequel donne le plus envie de cliquer, en restant VRAI par rapport au script ? Réponds en JSON : "
              '{"numero": n, "pourquoi": "…"}'}], json_attendu=True, max_tokens=300, temperature=0.2, leger=True)
        d = extraire_json(rep); n = int(d.get("numero", 1)) - 1
        if 0 <= n < len(gardes) and notes[gardes[n]][0] >= notes[gardes[0]][0] - 2:
            choix, pourquoi = gardes[n], f"{qui} : {str(d.get('pourquoi', ''))[:160]}"
    except Exception as e:
        print(f"  tournoi de titres : juge indisponible ({e})"[:160], flush=True)
    v["tournoi_titres"] = {"candidats": {t: notes[t][0] for t in gardes}, "gagnant": choix, "pourquoi": pourquoi}
    if choix != v.get("titre"):
        print(f"  titre : « {v.get('titre')} » → « {choix} » ({pourquoi[:80]})", flush=True)
        v["titre"] = choix
    return v


def titres_gagnants(cid):
    """Titres des meilleures vidéos de la chaîne (palmarès), pour le juge."""
    from . import config
    try: p = json.loads((config.RACINE / "data" / "analyse" / "palmares.json").read_text())
    except Exception: return []
    l = p.get(cid) or p.get("chaines", {}).get(cid) or []
    if isinstance(l, dict): l = l.get("videos", [])
    from . import niche                  # 12/12 (leçon niche-change-tout) : titres de la niche actuelle seulement
    l = niche.garder(cid, [x for x in l if isinstance(x, dict) and x.get("titre")])
    return [x["titre"] for x in sorted(l, key=lambda x: -(x.get("indice") or 0))[:6]]
