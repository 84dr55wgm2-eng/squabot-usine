"""Consigne d'écriture qui s'améliore seule, chaîne par chaîne (idée reprise de GEPA et darwin-skill, MIT ; code à nous).

Chaque chaîne a une consigne courte (≤ 10 règles) que le rédacteur applique. Chaque vidéo garde le numéro de la version
qui l'a écrite. Une fois par jour au plus :
1. JUGER : quand la version active a ≥ 4 vidéos mûres (48 h), sa note = médiane de leurs indices (vues ÷ médiane de la
   chaîne). Si elle fait nettement moins bien (< 0,8 ×) que la meilleure version précédente → on revient à celle-ci.
2. RÉFLÉCHIR : une IA lit la consigne, les flops, les vidéos refusées par le contrôle, les avis du créateur et les
   cartons, puis propose une nouvelle version qui change AU PLUS 2 règles (un changement à la fois = on sait ce qui marche).
Rien n'est effacé : toutes les versions restent dans data/analyse/consignes/<cid>.json.
"""
import datetime, json, statistics
from . import config

F = lambda cid: config.RACINE / "data" / "analyse" / "consignes" / f"{cid}.json"


def _lire(cid):
    try: return json.loads(F(cid).read_text())
    except Exception: return {"active": 0, "versions": []}


def _ecrire(cid, c):
    F(cid).parent.mkdir(parents=True, exist_ok=True)
    F(cid).write_text(json.dumps(c, ensure_ascii=False, indent=1) + "\n")


def _de_la_niche(cid, v):
    """12/12 (leçon niche-change-tout) : une version apprise sur l'ancienne niche de la chaîne ne guide plus l'écriture."""
    from . import niche
    return niche.valide(cid, v.get("depuis"), v.get("theme"))


def perimee(cid):
    c = _lire(cid)
    v = next((x for x in c["versions"] if x["v"] == c.get("active")), None)
    return bool(v) and not _de_la_niche(cid, v)


def courante(cid):
    """(texte à donner au rédacteur, numéro de version) ; ("", 0) tant qu'aucune consigne de la niche actuelle n'existe."""
    c = _lire(cid)
    v = next((x for x in c["versions"] if x["v"] == c.get("active")), None)
    if not v or not _de_la_niche(cid, v): return "", 0
    return ("CONSIGNE APPRISE DE LA CHAÎNE (version %d, tirée de ses vrais résultats, à appliquer) :\n" % v["v"]
            + "\n".join(f"- {r}" for r in v["regles"])), v["v"]


def _video_niche(cid, v):
    from . import niche
    return niche.video(cid, v)


def _refus(cid, n=8):
    out = []
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json"), reverse=True):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("compte") == cid and v.get("rejet") and _video_niche(cid, v):
            out.append(f"« {v.get('titre')} » : {v['rejet'][:220]}")
        if len(out) >= n: break
    return out


def affiner(cid, par, forcer=False):
    c = _lire(cid)
    aujourd = datetime.date.today().isoformat()
    if c.get("essaye_le") == aujourd and not forcer: return
    from . import niche
    l = niche.garder(cid, par.get(cid, []))          # 12/12 (leçon niche-change-tout) : seulement la niche actuelle
    act = next((x for x in c["versions"] if x["v"] == c.get("active")), None)
    if act and not _de_la_niche(cid, act): act = None
    if not act and niche.a_change(cid) and len(l) < 3: return      # nouvelle niche : 3 vraies vidéos avant une 1re consigne
    if act:
        # 08/12 (créateur : apprendre plus vite) : un Short fait l'essentiel de ses vues en 24 h → 3 vidéos de 24 h suffisent
        mures = [x["indice"] for x in l if x.get("consigne") == act["v"] and x.get("indice") is not None and (x.get("age_h") or 0) >= 24]
        if len(mures) < 3 and not forcer: return               # pas encore assez de preuves pour la version active
        if mures:
            act["note"] = round(statistics.median(mures), 2); act["n"] = len(mures)
        notees = [x for x in c["versions"] if x.get("note") is not None and x["v"] != act["v"] and _de_la_niche(cid, x)]
        meilleure = max(notees, key=lambda x: x["note"], default=None)
        if meilleure and act.get("note") is not None and act["note"] < 0.8 * meilleure["note"]:
            c["journal"] = c.get("journal", []) + [f"{aujourd} : v{act['v']} ({act['note']}) moins bonne que v{meilleure['v']} "
                                                   f"({meilleure['note']}) → retour à v{meilleure['v']}"]
            act = meilleure; c["active"] = meilleure["v"]
    tops = [x for x in l if x["verdict"].startswith("carton") or x["verdict"] == "bon"][:4]
    flops = [x for x in l if x["verdict"] == "flop"][-5:]
    from .palmares import _fiche, A
    avis = niche.apprentissages(cid, 15)
    def _script(x):          # 08/12 (créateur : « le bot peut pas apprendre à mieux écrire ? ») : le TEXTE dit, pas que les chiffres
        try: return "\n    TEXTE DIT : " + json.loads((config.RACINE / "data" / "videos" / x["id"] / "video.json").read_text())["script"][:1200]
        except Exception: return ""
    compte = config.comptes().get(cid) or {}
    th = config.themes().get(compte.get("theme"), {})
    texte = (f"Tu améliores la consigne d'écriture de la chaîne YouTube Shorts « {compte.get('nom', cid)} » "
             f"(thème : {th.get('description', '')}). Ton voulu par le créateur : {th.get('ton', '')}\n\n"
             + ("CONSIGNE ACTUELLE (v%d%s) :\n" % (act["v"], f", note {act['note']}" if act.get("note") is not None else "")
                + "\n".join(f"- {r}" for r in act["regles"]) if act else "AUCUNE CONSIGNE ENCORE : écris la première.")
             + ("\n\nVIDÉOS QUI ONT MARCHÉ :\n" + "\n".join("- " + _fiche(x) + _script(x) for x in tops) if tops else "")
             + ("\n\nFLOPS :\n" + "\n".join("- " + _fiche(x) + _script(x) for x in flops) if flops else "")
             + ("\n\nREFUSÉES PAR LE CONTRÔLE AVANT PUBLICATION :\n" + "\n".join("- " + r for r in _refus(cid)) if _refus(cid) else "")
             + ("\n\nAVIS ET DÉCISIONS DU CRÉATEUR (prioritaires sur tout le reste) :\n" + "\n".join(avis) if avis else "")
             + "\n\nRéfléchis d'abord à la CAUSE des échecs (sujet, accroche, rythme, images, voix, titre). Puis écris la "
               "nouvelle consigne : au plus 10 règles concrètes et vérifiables, à l'impératif, en français. "
             + ("Change AU PLUS 2 règles par rapport à la consigne actuelle (garde les autres mot pour mot). " if act else "")
             + 'Réponds en JSON : {"cause": "…", "regles": ["…"], "changements": "ce qui change et pourquoi"}')
    from .llm import demander
    from .llm import extraire_json
    try:
        rep, qui = demander([{"role": "user", "content": texte}], json_attendu=True, max_tokens=1400, temperature=0.5, gros=True)
        d = extraire_json(rep)
        regles = [str(r).strip() for r in d.get("regles") or [] if str(r).strip()][:10]
    except Exception as e:
        print(f"  affinage {cid} : IA indisponible ({e})"[:200], flush=True); return
    c["essaye_le"] = aujourd
    if len(regles) < 3:
        _ecrire(cid, c); return
    n = max((x["v"] for x in c["versions"]), default=0) + 1
    c["versions"].append({"v": n, "regles": regles, "depuis": aujourd, "theme": niche.theme(cid), "par": qui,
                          "cause": str(d.get("cause", ""))[:600],
                          "changements": str(d.get("changements", ""))[:600], "parent": act["v"] if act else None})
    c["active"] = n
    c["journal"] = c.get("journal", []) + [f"{aujourd} : v{n} ({qui}) — {str(d.get('changements', ''))[:200]}"]
    _ecrire(cid, c)
    print(f"  consigne {cid} : v{n} active ({qui})", flush=True)
