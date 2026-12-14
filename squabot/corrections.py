"""Corrections de montage exécutables (14/12, chantier « montage juste »).

Avant : les instructions exactes de Gemini (« plan 2, zoom 1,6 centré sur le chat ») étaient coupées à 400 caractères
et relues comme du texte par le réalisateur, qui ne sait poser que des bruitages et des zooms légers : la plupart
n'étaient jamais appliquées. Ici chaque correction devient une opération typée d'un vocabulaire fermé, validée par le
code (bornes, plan existant), exécutée sur les plans, et tracée dans v["corrections"] : appliquée ou non, et pourquoi.
"""
import json

from . import recette

ACTIONS = ("zoom", "cadre", "decaler", "son_clip", "retirer", "musique", "effacer_textes")
RETIRABLES = ("texte", "tampon", "fleche", "bruit")


def _nombre(x, mini, maxi):
    try: n = float(str(x).replace(",", "."))
    except (TypeError, ValueError): return None
    return n if mini <= n <= maxi else None


def valider(op, n_plans):
    """→ (opération propre, None) ou (None, raison du refus). Rien n'est deviné : hors bornes = refusé."""
    if not isinstance(op, dict) or op.get("action") not in ACTIONS: return None, "action inconnue"
    a, r = op["action"], {"action": op["action"], "source": str(op.get("source") or "")[:80]}
    if a not in ("musique", "effacer_textes"):
        try: r["plan"] = int(op.get("plan"))
        except (TypeError, ValueError): return None, "plan absent"
        if not 0 <= r["plan"] < n_plans: return None, "plan hors de la vidéo"
    if a == "zoom":
        z, c = _nombre(op.get("zoom"), 1.05, 2.0), op.get("centre")
        if z is None: return None, "zoom hors de 1,05–2"
        c = [_nombre(k, 0, 1) for k in c[:2]] if isinstance(c, list) and len(c) >= 2 else [0.5, 0.5]
        if None in c: return None, "centre hors de l'image"
        r.update(zoom=round(z, 2), centre=[round(c[0], 2), round(c[1], 2)])
    elif a == "cadre":
        if op.get("valeur") not in ("large", "serre"): return None, "cadre inconnu"
        r["valeur"] = op["valeur"]
    elif a == "decaler":
        s = _nombre(op.get("secondes"), -3, 3)
        if not s: return None, "décalage hors de ±3 s"
        r["secondes"] = round(s, 2)
    elif a == "son_clip":
        n = _nombre(op.get("niveau"), 0, 1)
        if n is None: return None, "niveau hors de 0–1"
        r["niveau"] = round(n, 2)
    elif a == "retirer":
        if op.get("quoi") not in RETIRABLES: return None, "élément inconnu"
        r["quoi"] = op["quoi"]
    elif a == "musique":
        n = _nombre(op.get("niveau"), 0.5, 1.5)
        if n is None: return None, "niveau hors de 0,5–1,5"
        r["niveau"] = round(n, 2)
    return r, None


def _clips(plan):
    return [w for w in plan.get("visuels") or [] if isinstance(w, dict) and (w.get("x") or w.get("url") or w.get("fichier"))]


def executer(v, operations):
    """Applique les opérations validées aux plans de la vidéo. → le journal [{…opération, applique, raison}]."""
    plans, journal = v.get("plans") or [], []
    for brut in operations or []:
        op, raison = valider(brut, len(plans))
        if op is None:
            journal.append({"action": str((brut or {}).get("action"))[:20] if isinstance(brut, dict) else "?", "applique": False, "raison": raison}); continue
        a, fait, raison = op["action"], True, None
        p = plans[op["plan"]] if "plan" in op else None
        if a in ("zoom", "cadre", "decaler", "son_clip"):
            cibles = _clips(p) if a != "zoom" else [w for w in p.get("visuels") or [] if isinstance(w, dict)]
            if not cibles: fait, raison = False, "aucun visuel réglable dans ce plan"
            for w in cibles:
                if a == "zoom": w.update(zoom=op["zoom"], centre=op["centre"], zoom_par="correction")
                elif a == "cadre": w["cadre"] = op["valeur"]; w["cadre_voulu"] = True
                elif a == "decaler": w["debut"] = round(max(0.0, float(w.get("debut") or 0) + op["secondes"]), 2)
                elif a == "son_clip": w["son"] = op["niveau"]
        elif a == "retirer":
            if p.get(op["quoi"]) in (None, "", [], {}): fait, raison = False, "rien à retirer"
            else: p.pop(op["quoi"])
        elif a == "musique":
            v["mix"] = {**(v.get("mix") or {}), "musique": op["niveau"]}
        elif a == "effacer_textes":
            v["effacement_renforce"] = 1
        journal.append({**op, "applique": fait, **({"raison": raison} if raison else {})})
    v["corrections"] = (v.get("corrections") or []) + journal
    return journal


def invite(v, textes):
    plans = "\n".join(f"plan {i} — « {p.get('a', '')} » — {p.get('type', '')} — "
                      + "; ".join(str(w.get("montre") or w.get("recherche") or "")[:90] for w in (p.get("visuels") or [])[:2] if isinstance(w, dict))
                      + (f" — de {p['_debut']:.1f} à {p['_fin']:.1f} s" if isinstance(p.get("_debut"), (int, float)) and isinstance(p.get("_fin"), (int, float)) else "")
                      for i, p in enumerate(v.get("plans") or []))
    return (recette.texte("corrections.CONSIGNE") + f"\n\nPLANS DE LA VIDÉO :\n{plans}\n\nCORRECTIONS DU MONTEUR :\n"
            + "\n".join(f"- {t}" for t in textes))


def typer(v, textes, demander=None):
    """Corrections en texte libre → opérations brutes (une IA traduit, le code valide ensuite). [] si personne ne répond."""
    if not textes: return [], []
    if demander is None:
        from . import llm
        demander = lambda t: llm.demander([{"role": "user", "content": t}], json_attendu=True, temperature=0.1, max_tokens=2500)[0]
    try:
        d = demander(invite(v, textes))
        if isinstance(d, str):
            from . import llm
            d = llm.extraire_json(d)
            if isinstance(d, str): d = json.loads(d)
    except Exception as e:
        print(f"  corrections : traduction impossible ({type(e).__name__})", flush=True); return [], []
    if not isinstance(d, dict): return [], []
    return [o for o in d.get("operations") or [] if isinstance(o, dict)], [str(s)[:120] for s in d.get("sans_operation") or []][:12]


def corriger(v, textes, demander=None):
    """Chaîne complète pour une vidéo à remonter. → (appliquées, refusées, sans opération)."""
    ops, sans = typer(v, textes, demander)
    journal = executer(v, ops)
    if sans: v["corrections_sans_operation"] = sans
    ok = [j for j in journal if j["applique"]]
    print(f"  corrections : {len(textes)} reçue(s), {len(ok)} opération(s) appliquée(s), {len(journal) - len(ok)} refusée(s), "
          f"{len(sans)} sans opération possible", flush=True)
    return ok, [j for j in journal if not j["applique"]], sans
