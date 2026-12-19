"""Le bot apprend de lui-même (refonte du 04/12) : registre des leçons (data/analyse/lecons.yaml).

- classer(motif)  : à quelle leçon connue appartient un motif de rejet ;
- apprendre()     : relit les rejets récents. Motif connu d'une leçon « reglee » qui revient = RÉGRESSION (le garde-fou
                    a une faille) ; motif inconnu vu 2 fois = nouvelle leçon « a_traiter » ajoutée au registre.
                    Le rapport (lecons_etat.json) est lu par la ronde quotidienne, qui transforme chaque leçon à traiter
                    en garde-fou + test (tests/test_lecons.py) et corrige chaque régression.
- regles(etape)   : les règles à relire à chaque script (étape « ecriture ») : le rédacteur les reçoit toutes.

04/12 (créateur) : une leçon apprise est une RÈGLE ABSOLUE, pour TOUTES les chaînes et toutes les plateformes (YouTube,
TikTok et celles à venir) : rien n'est filtré par chaîne. Elle ne peut plus être supprimée : chaque leçon réglée est
gelée (registre où l'on ne fait qu'ajouter : texte dans le dépôt privé, empreinte dans squabot/lecons_gelees.json). Si une leçon gelée
disparaît du registre des données ou repasse « a_traiter », charger() la restaure telle quelle ; le test le vérifie.
"""
import collections, datetime, json, re
import yaml
from . import config


from pathlib import Path

GELEES = Path(__file__).resolve().parent / "lecons_gelees.json"     # public : identifiant → empreinte, jamais de texte
# 18/12 (SECU-ANCIENS-NOMS) : le texte des leçons gelées vit dans le dépôt privé ; l'usine n'en garde que les empreintes.
_SANS_TEXTE = "leçon gelée : texte dans le dépôt privé (data/analyse/lecons_gelees.json)"


def _f():
    return config.RACINE / "data" / "analyse" / "lecons.yaml"


def _prive():
    return config.RACINE / "data" / "analyse" / "lecons_gelees.json"


def _lire(f):
    try: return json.loads(f.read_text())
    except FileNotFoundError: return {}


def empreinte(l):
    import hashlib
    return hashlib.sha256(json.dumps(l, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def gelees():
    """Registre complet : texte du privé, et toute leçon du registre public absente du privé revient quand même
    (texte minimal, statut réglé) : une leçon gelée ne disparaît jamais."""
    g = {k: v for k, v in _lire(_prive()).items() if isinstance(v, dict)}
    for lid in _lire(GELEES):
        g.setdefault(lid, {"id": lid, "regle": _SANS_TEXTE, "statut": "reglee"})
    return g


def alterees():
    """Leçons gelées dont le texte privé ne correspond plus à l'empreinte publique."""
    p = _lire(_prive())
    return sorted(k for k, e in _lire(GELEES).items() if k in p and empreinte(p[k]) != e)


def charger(*, restaurer_sur_disque=True):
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
    if restaurees and restaurer_sur_disque:
        print("leçons restaurées (gelées, impossibles à supprimer) :", ", ".join(restaurees), flush=True)
        try:
            d = yaml.safe_load(_f().read_text()) or {} if _f().exists() else {}
            d["lecons"] = ls
            _f().write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=120))
        except OSError: pass
    return ls


def geler():
    """Ajoute au registre gelé chaque leçon réglée (jamais de retrait). → ids nouvellement gelés."""
    p, pub, nouv = _lire(_prive()), _lire(GELEES), []
    for l in charger():
        if l.get("statut") == "reglee" and l.get("regle") and l["id"] not in pub:
            if l["id"] not in p:
                p[l["id"]] = {k: str(l.get(k)) for k in ("id", "date", "symptome", "regle", "garde", "etape", "motif", "depuis") if l.get(k)}
                p[l["id"]]["statut"] = "reglee"
            pub[l["id"]] = empreinte(p[l["id"]]); nouv.append(l["id"])
    if nouv:                                          # on n'écrit qu'en ajoutant : jamais un registre réécrit à vide
        _prive().parent.mkdir(parents=True, exist_ok=True)
        _prive().write_text(json.dumps(p, ensure_ascii=False, indent=1) + "\n")
        GELEES.write_text(json.dumps(pub, ensure_ascii=False, indent=1) + "\n")
    return nouv


def classer(motif, lecons=None):
    lecons = lecons if lecons is not None else charger()
    # 06/12 : un rejet qui cite sa leçon (« (leçon limites-du-theme) ») est rangé sous elle, jamais en leçon « auto » doublon
    cite = re.search(r"le[çc]on ([a-z0-9-]+)", motif or "", re.I)
    if cite and any(l["id"] == cite.group(1) for l in lecons): return cite.group(1)
    for l in lecons:
        # La présence de « (IA) » indique l'origine, pas une fausse alerte ni l'échec du garde-fou.
        # Une adjudication explicite peut toujours citer la leçon via la branche ci-dessus.
        if l["id"] == "alerte-contre-verifiee":
            continue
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
    a_auditer = []
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json")):
        if f.parent.name[:10] < lim: continue
        v = json.loads(f.read_text())
        if v.get("statut") != "rejete" or not v.get("rejet"): continue
        quand = v.get("rejet_auto") or ""           # heure réelle du rejet ; sans elle, rejet ancien : pas une régression
        lid = classer(v["rejet"], lecons)
        l = next((x for x in lecons if x["id"] == lid), None)
        depuis = str(l.get("depuis") or f"{l.get('date')} 23:59") if l else ""
        if l and l.get("statut") == "reglee" and quand > depuis:
            # 19/12 (demandes 48 et 50) : pour une leçon de CONTRÔLE, un rejet grave est son garde-fou qui marche, pas
            # une récidive ; seul un rejet non grave en est une (règle 2 : un défaut non grave se corrige, ne se jette pas)
            if l.get("etape") == "controle":
                from . import verdict
                if verdict.grave(v["rejet"]): continue
            regress[lid].append(v["id"])
        elif not l:
            if "(IA)" in v["rejet"] and quand:
                a_auditer.append({"id": v["id"], "rejet_auto": quand})
            else:
                inconnus[_cle(v["rejet"])].append((v["id"], v["rejet"][:200]))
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
            "public": public, "rejets_ia_a_auditer": a_auditer}
    (config.RACINE / "data" / "analyse" / "lecons_etat.json").write_text(json.dumps(etat, ensure_ascii=False, indent=1))
    return etat


# 12/12 (créateur : « à chaque fois que le bot fait des erreurs après plusieurs corrections, demande à Chat une façon
# durable de régler ça une bonne fois pour toutes ») : une leçon réglée qui régresse (garde-fou en place, au moins SEUIL
# rejets depuis sa correction) ouvre toute seule une demande à Chat avec son historique (leçon recidive-vers-chat). Le
# gabarit vit dans le dépôt privé (passerelle-chat/RECIDIVE.md) ; celui-ci ne sert que s'il manque.
RECIDIVE_COURTE = ("_Claude (automatique), {date} (Ottawa)_\n\n# {num} — PRIORITAIRE — Erreur qui revient malgré la "
                   "correction : {lid}\n\nexige: depots\n\nCe qui revient : {symptome}\nRègle : {regle}\nGarde-fou en "
                   "place : {garde} ({test})\nCorrigée le {depuis}, revenue {nb} fois depuis (tour {tour}).\n{precedent}\n"
                   "Exemples :\n{exemples}\n\nUne solution durable : 3 dépôts ou outils au moins (lien, licence, version), "
                   "le raccord chez nous, le gain attendu et le test qui casse si ça revient.\n")
SEUIL_RECIDIVE, RECIDIVES_PAR_JOUR = 3, 3


def _rejet(vid):
    """Heure réelle du rejet d'une vidéo (rejet_auto), son motif ; ('', '') si on ne la trouve pas."""
    try: v = json.loads((config.RACINE / "data" / "videos" / vid / "video.json").read_text())
    except (OSError, ValueError): return "", ""
    return str(v.get("rejet_auto") or ""), str(v.get("rejet") or "")


def vers_chat(base=None, etat=None, maintenant=None, seuil=SEUIL_RECIDIVE, par_jour=RECIDIVES_PAR_JOUR):
    """Ouvre une demande à Chat (passerelle-chat/NN-recidive-<leçon>/question.md) pour chaque leçon réglée qui régresse,
    les plus fréquentes d'abord, au plus `par_jour` par jour. Une seule demande en cours par leçon ; quand elle est
    TRAITÉE, l'erreur ne recompte qu'à partir de là et, si elle revient encore `seuil` fois, un nouveau tour part avec la
    demande précédente en référence. Registre : passerelle-chat/.recidives.json. → les dossiers créés."""
    from pathlib import Path
    from zoneinfo import ZoneInfo
    from . import route
    base = Path(base or config.RACINE / "passerelle-chat")
    if not base.exists(): return []
    maintenant = maintenant or datetime.datetime.now()
    if etat is None:
        try: etat = json.loads((config.RACINE / "data" / "analyse" / "lecons_etat.json").read_text())
        except (OSError, ValueError): etat = {}
    fr = base / ".recidives.json"
    try: registre = json.loads(fr.read_text())
    except (OSError, ValueError): registre = {}
    horo, change, crees = maintenant.strftime("%Y-%m-%d %H:%M"), False, []
    for tours in registre.values():                 # une demande traitée garde sa date : on recompte à partir de là
        if tours and not tours[-1].get("traitee") and (base / tours[-1]["dossier"] / "traitee.md").exists():
            tours[-1]["traitee"] = horo; change = True
    faites = sum(1 for tours in registre.values() for t in tours if str(t.get("date", ""))[:10] == horo[:10])
    lecons = {l.get("id"): l for l in charger()}
    modele = base / "RECIDIVE.md"
    gabarit = modele.read_text() if modele.exists() else RECIDIVE_COURTE
    tests = Path(__file__).resolve().parent.parent / "tests" / "test_lecons.py"
    tests = tests.read_text() if tests.exists() else ""
    for lid, ids in sorted((etat.get("regressions") or {}).items(), key=lambda x: (-len(x[1]), x[0])):
        if faites >= par_jour: break
        l = lecons.get(lid)
        if not l or l.get("statut") != "reglee" or not str(l.get("garde") or "").strip(): continue
        tours = registre.get(lid) or []
        if tours and not tours[-1].get("traitee") and (base / tours[-1]["dossier"]).exists(): continue  # Chat y est
        depuis = str(tours[-1].get("traitee") or "") if tours else ""
        ids = [i for i in ids if not depuis or _rejet(i)[0] > depuis]
        if len(ids) < seuil: continue
        num = max((int(route.numero(d.name)) for d in route.demandes(base)), default=0) + 1
        nom = f"{num:02d}-recidive-{lid}"[:56].rstrip("-") + (f"-{len(tours) + 1}" if tours else "")
        nt = "test_" + re.sub(r"[^a-z0-9]+", "_", lid.lower()).strip("_")
        test = (f"test `{nt}` de tests/test_lecons.py, dépôt squabot-usine" if f"def {nt}(" in tests
                else "aucun test à son nom dans tests/test_lecons.py")
        ex = "\n".join(f"- {i} : {(_rejet(i)[1] or '?')[:180]}" for i in ids[-4:])
        prec = (f"Tour précédent : demande {tours[-1]['dossier']} (traitée le {depuis}) : la solution branchée n'a pas "
                "tenu ; lis sa réponse et dis pourquoi avant de proposer autre chose.\n") if tours else ""
        champs = {"date": datetime.datetime.now(ZoneInfo("America/Toronto")).strftime("%d/%m %H:%M"), "num": f"{num:02d}",
                  "lid": lid, "symptome": str(l.get("symptome") or "")[:400], "regle": str(l.get("regle") or "")[:400],
                  "garde": str(l.get("garde") or "")[:300], "test": test,
                  "depuis": depuis or str(l.get("depuis") or l.get("date") or "?"), "nb": len(ids),
                  "tour": len(tours) + 1, "precedent": prec, "exemples": ex}
        try: texte = gabarit.format(**champs)
        except (KeyError, IndexError, ValueError): texte = RECIDIVE_COURTE.format(**champs)
        d = base / nom
        d.mkdir(parents=True, exist_ok=True)
        (d / "question.md").write_text(texte)
        registre.setdefault(lid, []).append({"dossier": nom, "date": horo, "nb": len(ids)})
        faites += 1; change = True; crees.append(nom)
    if change: fr.write_text(json.dumps(registre, ensure_ascii=False, indent=1) + "\n")
    return crees

