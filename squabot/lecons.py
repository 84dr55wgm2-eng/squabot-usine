"""Le bot apprend de lui-même (refonte du 04/12) : registre des leçons (data/analyse/lecons.yaml).

- classer(motif)  : à quelle leçon connue appartient un motif de rejet ;
- apprendre()     : relit les rejets récents. Motif connu d'une leçon « reglee » qui revient = RÉGRESSION (le garde-fou
                    a une faille) ; motif inconnu vu 2 fois = nouvelle leçon « a_traiter » ajoutée au registre.
                    Le rapport (lecons_etat.json) est lu par la ronde quotidienne, qui transforme chaque leçon à traiter
                    en garde-fou + test (tests/test_lecons.py) et corrige chaque régression.
- regles(etape)   : les règles à relire à chaque script (étape « ecriture ») : le rédacteur les reçoit toutes.

04/12 (créateur) : une leçon apprise est une RÈGLE ABSOLUE, pour TOUTES les chaînes et toutes les plateformes (YouTube,
TikTok et celles à venir) : rien n'est filtré par chaîne. Elle ne peut plus être supprimée : chaque leçon réglée est
gelée dans squabot/lecons_gelees.json (registre où l'on ne fait qu'ajouter, dans le moteur). Si une leçon gelée
disparaît du registre des données ou repasse « a_traiter », charger() la restaure telle quelle ; le test le vérifie.
"""
import collections, datetime, json, re
import yaml
from . import config


from pathlib import Path

GELEES = Path(__file__).resolve().parent / "lecons_gelees.json"


def _f():
    return config.RACINE / "data" / "analyse" / "lecons.yaml"


def gelees():
    try: return json.loads(GELEES.read_text())
    except FileNotFoundError: return {}


def charger():
    try: ls = (yaml.safe_load(_f().read_text()) or {}).get("lecons") or []
    except FileNotFoundError: ls = []
    g = gelees()
    if not g: return ls
    par = {l.get("id"): l for l in ls}
    restaurees = []
    for lid, l in g.items():                    # une leçon gelée ne disparaît jamais et ne régresse jamais
        if lid not in par: ls.append(dict(l)); restaurees.append(lid)
        elif par[lid].get("statut") != "reglee" or not par[lid].get("regle"):
            par[lid].update({k: l[k] for k in ("regle", "garde", "etape", "motif", "statut") if l.get(k)}); restaurees.append(lid)
    if restaurees:
        print("leçons restaurées (gelées, impossibles à supprimer) :", ", ".join(restaurees), flush=True)
        try:
            d = yaml.safe_load(_f().read_text()) or {} if _f().exists() else {}
            d["lecons"] = ls
            _f().write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=120))
        except OSError: pass
    return ls


def geler():
    """Ajoute au registre gelé chaque leçon réglée (jamais de retrait). → ids nouvellement gelés."""
    g = gelees(); nouv = []
    for l in charger():
        if l.get("statut") == "reglee" and l.get("regle") and l["id"] not in g:
            g[l["id"]] = {k: str(l.get(k)) for k in ("id", "date", "symptome", "regle", "garde", "etape", "motif", "depuis") if l.get(k)}
            g[l["id"]]["statut"] = "reglee"; nouv.append(l["id"])
    GELEES.write_text(json.dumps(g, ensure_ascii=False, indent=1) + "\n")
    return nouv


def classer(motif, lecons=None):
    lecons = lecons if lecons is not None else charger()
    # 06/12 : un rejet qui cite sa leçon (« (leçon limites-du-theme) ») est rangé sous elle, jamais en leçon « auto » doublon
    cite = re.search(r"le[çc]on ([a-z0-9-]+)", motif or "", re.I)
    if cite and any(l["id"] == cite.group(1) for l in lecons): return cite.group(1)
    for l in lecons:
        if l.get("motif") and re.search(l["motif"], motif or "", re.I): return l["id"]
    return None


def regles(etape="ecriture"):
    """Règles absolues d'une étape (ou de plusieurs : « montage,controle »), pour toutes les chaînes."""
    et = set(str(etape).split(","))
    txt = "\n".join(f"- {l['regle']}" for l in charger() if l.get("etape") in et and l.get("regle")
                    and l.get("statut") == "reglee")
    if "ecriture" in et:                  # 06/12 : ce que le PUBLIC nous reproche, mot pour mot (commentaires YouTube)
        try:
            coms = json.loads((config.RACINE / "data" / "analyse" / "commentaires.json").read_text()).values()
            rep = [c for c in coms if CRITIQUE.search(c.get("texte") or "")][-12:]
            if rep: txt += "\nReproches du public à ne plus mériter :\n" + "\n".join(f"- « {c['texte'][:160]} »" for c in rep)
        except Exception: pass
    return txt


def _cle(motif):
    m = re.sub(r"^(contrôle auto : )?(contrôle( IA)? : )?(\(IA\) )?", "", motif or "").lower()
    m = re.sub(r"[\d,.%«»\"'()]+", " ", m)
    return " ".join(m.split()[:5])


# 06/12 (créateur : « il y a déjà des commentaires, pourquoi il ne les prend pas en compte ? ») : un reproche du public est
# un rejet comme un autre. Commentaire critique → leçon connue (= RÉGRESSION de son garde-fou) ou nouvelle leçon à traiter.
CRITIQUE = re.compile(r"chat ?gpt|\bia\b|\bai\b|intelligence artificielle|robot(ique)?|\bvoix\b|\bson\b|musique|trop fort|"
                      r"\bfaux\b|fake|erreur|n'importe quoi|\bnul+e?\b|mensonge|menteur|arnaque|sous-titres?|flou|on voit que|"
                      r"applique[- ]toi|moche|bizarre|incompr[ée]hensible|on comprend rien|clickbait|pute à clic|ennuyeux|"
                      r"trop (long|rapide|lent)|saccad|coup[ée]|\bvol[ée]?\b|copi[ée]", re.I)


def retours_public(lecons, regress, nouvelles):
    """Commentaires YouTube (data/analyse/commentaires.json, relevés par l'analyste) jamais lus par les leçons → classés."""
    f = config.RACINE / "data" / "analyse" / "commentaires.json"
    try: coms = json.loads(f.read_text())
    except Exception: return []
    vus = []
    for cle, c in coms.items():
        if c.get("lecon_vue"): continue
        c["lecon_vue"] = True
        texte = c.get("texte") or ""
        if not CRITIQUE.search(texte): continue
        lid = classer(texte, lecons)
        if lid: regress.setdefault(lid, []).append(f"commentaire {c.get('video')} : {texte[:80]}")
        else:
            lid = "public-" + re.sub(r"[^a-z0-9]+", "-", texte.lower())[:30].strip("-")
            if not any(x["id"] == lid for x in lecons):
                lecons.append({"id": lid, "date": datetime.date.today().isoformat(), "symptome": f"commentaire ({c.get('compte')}, "
                               f"« {c.get('titre')} », {c.get('likes', 0)} like(s)) : {texte[:200]}", "regle": "", "garde": "",
                               "etape": "a_definir", "motif": "", "statut": "a_traiter", "exemples": [c.get("video")]})
                nouvelles.append(lid)
        c["lecon"] = lid; vus.append({"lecon": lid, "compte": c.get("compte"), "texte": texte[:200], "likes": c.get("likes", 0)})
    f.write_text(json.dumps(coms, ensure_ascii=False, indent=1))
    return vus


def apprendre(jours=7):
    lecons = charger()
    lim = (datetime.date.today() - datetime.timedelta(days=jours)).isoformat()
    regress, inconnus = collections.defaultdict(list), collections.defaultdict(list)
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json")):
        if f.parent.name[:10] < lim: continue
        v = json.loads(f.read_text())
        if v.get("statut") != "rejete" or not v.get("rejet"): continue
        quand = v.get("rejet_auto") or ""           # heure réelle du rejet ; sans elle, rejet ancien : pas une régression
        lid = classer(v["rejet"], lecons)
        l = next((x for x in lecons if x["id"] == lid), None)
        depuis = str(l.get("depuis") or f"{l.get('date')} 23:59") if l else ""
        if l and l.get("statut") == "reglee" and quand > depuis: regress[lid].append(v["id"])
        elif not l: inconnus[_cle(v["rejet"])].append((v["id"], v["rejet"][:200]))
    nouvelles = []
    public = retours_public(lecons, regress, nouvelles)
    try:                                   # 07/12 : directive de l'entraîneur tenace 3 jours → à coder (garde-fou + test)
        from . import entraineur
        nouvelles += entraineur.vers_lecons(lecons)
    except Exception as e: print("  entraîneur → leçons :", str(e)[:80], flush=True)
    for cle, ex in inconnus.items():
        if len(ex) < 2 or not cle: continue
        import unicodedata
        lid = "auto-" + re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFD", cle).encode("ascii", "ignore").decode())[:40].strip("-")
        if any(x["id"] == lid for x in lecons): continue
        lecons.append({"id": lid, "date": datetime.date.today().isoformat(), "symptome": ex[0][1],
                       "regle": "", "garde": "", "etape": "a_definir", "motif": re.escape(cle).replace("\\ ", ".*"),
                       "statut": "a_traiter", "exemples": [e[0] for e in ex[:5]]})
        nouvelles.append(lid)
    if nouvelles or public:
        d = yaml.safe_load(_f().read_text()) or {}
        d["lecons"] = lecons
        _f().write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=120))
    etat = {"date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "regressions": dict(regress),
            "a_traiter": [l["id"] for l in lecons if l.get("statut") == "a_traiter"], "nouvelles": nouvelles,
            "public": public}
    (config.RACINE / "data" / "analyse" / "lecons_etat.json").write_text(json.dumps(etat, ensure_ascii=False, indent=1))
    return etat
