"""Actu express (08/12, créateur : « un match, un moment fort… dans maximum 2 heures après, un clip posté ») :
toutes les 30 min, les posts 𝕏 avec vidéo des 2 dernières heures qui explosent (buzz ≥ SEUIL) deviennent une vidéo
écrite pour MAINTENANT + 50 min, fabriquée et publiée hors des créneaux habituels. Seulement pour les chaînes
« express: true ». Au plus MAX_JOUR express par jour et par chaîne, 3 h d'écart entre deux. Vérité : 2 articles lisibles
minimum et pas de démenti (sinon on attend le passage suivant, la presse suit en général en moins d'une heure)."""
import datetime as dt, json
from zoneinfo import ZoneInfo
from . import config

PARIS = ZoneInfo("Europe/Paris")
SEUIL, MAX_JOUR, ECART_H, FENETRE_H = 1500, 3, 3, 2
# 09/12 (créateur : « la nuit on se calme, les gens dorment ; une vraie page tenue par un humain ») : audience en France,
# donc une express ne sort qu'entre 8 h et 23 h (Paris) = 2 h–17 h à Ottawa ; « express_heures: [debut, fin] » par chaîne.
HEURES = (8, 23)


def de_jour(compte, quand):
    debut, fin = compte.get("express_heures") or HEURES
    return debut <= quand.hour < fin


def _express_du_jour(cid, vids, maintenant):
    return [v for v in vids if v.get("compte") == cid and v.get("express")
            and str(v.get("date_prevue", ""))[:10] == maintenant.strftime("%Y-%m-%d")]


def lancer():
    from . import redacteur as r, x
    maintenant = dt.datetime.now(PARIS)
    vids = r.videos(); utilises = r.deja_utilises(vids); ecrites = []
    comptes = {cid: c for cid, c in config.comptes().items() if c.get("actif", True) and c.get("express")}
    if not comptes: print("aucune chaîne en express", flush=True); return []
    choix = x.candidats(par_chaine=5, heures=FENETRE_H, regarder_aussi=False, enregistrer=False)
    for cid, compte in comptes.items():
        if not de_jour(compte, maintenant + dt.timedelta(minutes=50)):
            print(f"{cid} : nuit en France, pas d'express", flush=True); continue
        faites = _express_du_jour(cid, vids, maintenant)
        if len(faites) >= MAX_JOUR: print(f"{cid} : {len(faites)} express aujourd'hui, plafond atteint", flush=True); continue
        if faites and max(v.get("ecrite_le", "") for v in faites) > (maintenant - dt.timedelta(hours=ECART_H)).isoformat():
            print(f"{cid} : express trop récent", flush=True); continue
        posts = [p for p in choix.get(cid, []) if p.get("buzz", 0) >= SEUIL and r._cle(p["url"]) not in utilises]
        # 09/12 : les veilles de Gemini (chat du créateur) passent en premier ; mêmes garde-fous (2 articles, pas de démenti)
        from . import passerelle
        for d in passerelle.idees(compte.get("nom", cid), FENETRE_H):
            u = (d.get("liens") or [""])[-1] or d["ligne"][:80]
            if r._cle(u) not in utilises: posts.insert(0, {"url": u, "texte": d["moment"], "buzz": SEUIL, "gemini": True})
        # 11/12 (créateur : « on connaît les horaires des matchs ») : pendant et juste après un match suivi, les posts qui
        # citent une des deux équipes passent d'abord ; pendant le match seule une action énorme part, après la fin le
        # meilleur moment suffit (seuil bas) ; un match = une vidéo.
        du_match = {}
        if compte.get("calendrier"):
            from . import calendrier
            for p, m in calendrier.moments([p for p in choix.get(cid, []) if r._cle(p["url"]) not in utilises], vids, maintenant):
                if p["url"] not in du_match: du_match[p["url"]] = m
            if du_match:
                posts = [p for p in choix.get(cid, []) if p["url"] in du_match] + [p for p in posts if p["url"] not in du_match]
                print(f"{cid} : {len(du_match)} moment(s) de match suivi ({', '.join(sorted({m['id'] for m in du_match.values()}))})", flush=True)
        print(f"{cid} : {len(posts)} moment(s) fort(s) des {FENETRE_H} dernières heures", flush=True)
        theme = config.themes().get(compte.get("theme"), {})
        for p in posts[:2]:
            sujet = (p.get("texte") or "").split("\n")[0][:200]
            if r.dementi(sujet): print(f"  « {sujet[:60]} » : démenti", flush=True); continue
            arts = r.articles(sujet)
            if len(arts) >= 2:
                break
            print(f"  « {sujet[:60]} » : pas encore 2 articles, on réessaie dans 30 min", flush=True)
        else:
            continue
        clips = r.en_rapport(sujet, arts, r.sans_compilation(r.clips_actu(sujet, arts, utilises)))     # le post du moment y est retrouvé par la veille
        if not clips: print("  aucun clip lisible du moment", flush=True); continue
        peu = r.matiere_suffisante(theme, clips)
        if peu: print(f"  matière insuffisante : {peu}", flush=True); continue
        cible = maintenant + dt.timedelta(minutes=50)
        from . import actu_sortie
        if actu_sortie.mode() in {"observer", "strict"}:
            from .radar_actu import creneau_post_match
            data = actu_sortie.catalogue(config.RACINE)
            evt = actu_sortie.trouver(data, cid, sujet, asof=maintenant)
            match = evt.get("competition")
            rapide = creneau_post_match(match, maintenant, delai=35) if isinstance(match, dict) else None
            if rapide and de_jour(compte, rapide) and actu_sortie.mode() == "strict":
                cible = rapide
            if actu_sortie.mode() == "strict" and (actu_sortie.tranche(evt, cible, maintenant) != "frais"
                    or actu_sortie.deja({**evt, "compte": cid}, cible, vids)):
                continue
        creneau = cible.strftime("%Y-%m-%d %H:%M")
        v = r.ecrire(cid, compte, theme, "actu", {"sujet": sujet, "articles": arts, "clips": clips}, creneau, vids,
                     passerelle_dabord=False)       # express : pas le temps d'attendre le chat
        if not v: continue
        v["express"] = True; v["ecrite_le"] = maintenant.isoformat(); v["moment"] = p["url"]
        if p["url"] in du_match: v["match"] = du_match[p["url"]]["id"]
        d = config.RACINE / "data" / "videos" / v["id"]
        if d.exists(): v["id"] += "-express"; d = config.RACINE / "data" / "videos" / v["id"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))
        ecrites.append(v["id"]); print(f"  EXPRESS écrite : {v['id']} pour {creneau} (Paris)", flush=True)
    return ecrites
