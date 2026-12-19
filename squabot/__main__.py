import os
"""Commandes :
  python -m squabot verifier                  vérifie comptes, thèmes et réseaux
  python -m squabot fabriquer <dossier>       fabrique la vidéo d'un dossier data/videos/<id>
  python -m squabot planche <dossier>         planche-contact seulement (rapide, pour relire)
  python -m squabot a-fabriquer               liste les vidéos en attente de fabrication
  python -m squabot compilations [n]          vidéo longue YouTube dès qu'un compte a n vidéos prêtes (8 par défaut)
  python -m squabot synchroniser <dossier>     crée les comptes demandés dans l'appli (documents exportés)
  python -m squabot connecter <réseau> <compte>   brancher un compte (sur ton Mac, une seule fois)
  python -m squabot variete                   risque « contenu produit en masse » par chaîne (0-100)
  python -m squabot tendances [fr en es]      le buzz du moment sur toutes les plateformes (data/tendances/)
  python -m squabot veille                    collecte les sujets frais de chaque thème actif (data/veille/)
  python -m squabot index                     met à jour data/index.json pour le tableau de bord
"""
import json, sys, urllib.parse
from pathlib import Path
from . import config

VIDEOS = config.RACINE / "data" / "videos"


def argent(vids):
    """Revenus par compte et réseau : réels quand relevés, sinon estimés (vues × RPM) ; progression vers la monétisation."""
    import datetime as dt
    pf = config.plateformes(); mois = dt.date.today().strftime("%Y-%m")
    out = {"mois": mois, "comptes": {}, "total_reel": 0.0, "total_estime": [0.0, 0.0]}
    for cid, c in config.comptes().items():
        f = config.RACINE / "data" / "stats" / f"{cid}.json"
        st = json.loads(f.read_text()).get("reseaux", {}) if f.exists() else {}
        lignes = {}
        for r in (c.get("publier_sur") or {}):
            s, p = st.get(r, {}), pf.get(r, {})
            reel = (s.get("revenus_reels_eur") or {}).get(mois)
            fmt = "long" if r == "tiktok" else "short"
            rpm = (p.get("rpm_eur") or {}).get(fmt) or [0, 0]
            vues = s.get("vues_30j", 0)
            est = [vues / 1000 * rpm[0], vues / 1000 * rpm[1]]
            prog = {k: min(1.0, (s.get(k, 0) / v) if v else 0) for k, v in (p.get("seuils") or {}).items()}
            lignes[r] = {"reel": reel, "estime": est, "vues_30j": vues, "vues_90j": s.get("vues_90j", 0), "abonnes": s.get("abonnes", 0),
                         "abonnes_certifies": s.get("abonnes_certifies", 0),
                         "seuils": p.get("seuils") or {}, "progression": prog, "connecte": bool(s)}
            if reel: out["total_reel"] += reel
            out["total_estime"][0] += est[0]; out["total_estime"][1] += est[1]
        out["comptes"][cid] = lignes
    return out


def index():
    vids = []
    for f in sorted(VIDEOS.glob("*/video.json")):
        v = json.loads(f.read_text())
        vids.append({k: v.get(k) for k in ("id", "compte", "titre", "statut", "date_prevue", "duree", "niveau",
                                           "verite", "publications", "fabriquee_le", "sources", "miniature_url", "video_url", "description", "titres_possibles")})
        vids[-1]["dossier"] = f.parent.name
        if (f.parent / "miniature.jpg").exists() and not vids[-1].get("miniature_url"):
            vids[-1]["miniature_url"] = f"../data/videos/{f.parent.name}/miniature.jpg"
        if (f.parent / "apercu.mp4").exists():
            vids[-1]["apercu_url"] = f"../data/videos/{f.parent.name}/apercu.mp4"
    import yaml
    idees_f = config.RACINE / "data" / "idees" / "idees.yaml"
    idees = yaml.safe_load(idees_f.read_text()) if idees_f.exists() else []
    cx_f = config.RACINE / "data" / "connexions.json"
    presents = set(json.loads(cx_f.read_text()).get("secrets", [])) if cx_f.exists() else set()
    from .connecter import nom_secret
    from .coffre import branches
    coffre_ok = branches()
    connexions = {cid: {r: nom_secret(r, cid) in presents or r in coffre_ok.get(cid, []) for r in (c.get("publier_sur") or {})}
                  for cid, c in config.comptes().items()}
    data = {"connexions": connexions, "cerveau_actif": "CLAUDE_CODE_OAUTH_TOKEN" in presents, "argent": argent(vids), "idees": idees or [], "comptes": config.comptes(), "themes": config.themes(), "plateformes": config.plateformes(), "videos": vids}
    txt = json.dumps(data, ensure_ascii=False, indent=1)
    (config.RACINE / "data" / "index.json").write_text(txt)
    (config.RACINE / "tableau" / "donnees.js").write_text(f"window.SQUABOT = {txt};\n")
    print(f"{len(vids)} vidéo(s) dans data/index.json")


PAUSE_COMPILATIONS = True


def compilations(minimum=8, maintenant=None):
    """Format long hebdomadaire (05/12, leçon compilation-publiee) : pour chaque chaîne active ayant assez de Shorts
    sortis et pas encore compilés, une vidéo 16:9 rangée dans data/videos (type compilation, format long) : le
    publieur l'envoie comme les autres, le dimanche à 15 h Paris (9 h Ottawa), en plus des Shorts du jour.
    Les Shorts sont classés par audience (indice du palmarès) : les meilleurs ouvrent la compilation."""
    import datetime as dt, subprocess
    from zoneinfo import ZoneInfo
    from .compilation import compiler, duree, miniature
    from . import qualite
    maintenant = maintenant or dt.datetime.now(ZoneInfo("Europe/Paris"))
    # 06/12 (créateur : « la miniature est nulle, on n'est pas en 2014 » ; le clip montré dans la compilation ne doit
    # pas être un Short) : en pause tant que le montage paysage et la miniature 2026 ne sont pas vérifiés sur image.
    if PAUSE_COMPILATIONS:
        print("compilations en pause : montage paysage et miniature 2026 à valider"); return
    try: pal = json.loads((config.RACINE / "data" / "analyse" / "palmares.json").read_text())
    except Exception: pal = {}
    from .niche import video as _de_la_niche     # 12/12 (leçon niche-change-tout) : une compilation reste dans la niche
    for cid, c0 in config.comptes().items():
        if not c0.get("actif"): continue
        c = config.compte(cid)
        indice = {x.get("id"): x.get("indice") or 0 for x in pal.get(cid) or []}
        prets = []
        for f in sorted(VIDEOS.glob("*/video.json")):
            v = json.loads(f.read_text())
            if (v.get("compte") == cid and v.get("statut") in ("envoyee", "publie") and not v.get("compilee") and _de_la_niche(cid, v)
                    and v.get("format", "short") != "long" and v.get("type") != "compilation" and not v.get("rejet")):
                # 06/12 (leçon compilation-controlee) : seuls les Shorts qui passent le contrôle d'aujourd'hui
                if qualite.controler(v)[0]: continue
                prets.append((f.parent, v))
        if len(prets) < minimum: print(f"{cid} : {len(prets)}/{minimum} vidéos qui passent le contrôle, pas encore de compilation"); continue
        lot = sorted(prets, key=lambda x: -indice.get(x[1]["id"], 0))[:12]
        ident = f"{maintenant.date().isoformat()}-compilation-{cid}"
        dossier = VIDEOS / ident; dossier.mkdir(parents=True, exist_ok=True)
        fichiers = []
        for d, v in lot:
            mp4 = d / "video.mp4"
            if not mp4.exists():
                subprocess.run(["gh", "release", "download", v["id"], "-p", "video.mp4", "-D", str(d)], check=False)
            if mp4.exists(): fichiers.append((v, mp4))
        if len(fichiers) < minimum: print(f"{cid} : vidéos introuvables ({len(fichiers)})"); continue
        th = (c.get("theme_detail") or {}).get("nom") or c.get("theme", "")
        titre = f"{len(fichiers)} histoires qui rendent fou · {c.get('nom', cid)} (compilation)"
        compiler(cid, f"{len(fichiers)} histoires qui rendent fou", [(v["titre"], m) for v, m in fichiers],
                 dossier / "video.mp4", dossier / "travail", sous=f"La semaine de {c.get('nom', cid)}")
        miniature(cid, f"{len(fichiers)} histoires", f"La semaine de {c.get('nom', cid)}", [m for _, m in fichiers],
                  dossier / "miniature.jpg")
        # chapitres YouTube : 00:00 en premier, ≥ 3 chapitres de ≥ 10 s
        t, chap = 3.5, ["00:00 Ouverture"]
        for i, (v, m) in enumerate(fichiers, 1):
            chap.append(f"{int(t // 60):02d}:{int(t % 60):02d} {i}. {v['titre'][:80]}"); t += 2.0 + duree(m)
        sources = sorted({s for v, _ in fichiers for s in (v.get("sources") or []) if isinstance(s, str)})[:30]
        desc = (f"Les {len(fichiers)} histoires de la semaine sur {c.get('nom', cid)} ({th}), à la suite.\n\n"
                + "\n".join(chap) + ("\n\nSources :\n" + "\n".join(sources) if sources else ""))
        (dossier / "video.json").write_text(json.dumps({
            "id": ident, "compte": cid, "theme": c.get("theme"), "type": "compilation", "format": "long", "titre": titre[:100],
            "description": desc, "reseaux": ["youtube"], "statut": "prete", "relue": True,
            "date_prevue": f"{maintenant.date().isoformat()} 15:00", "miniature": "miniature.jpg", "contenu": [v["id"] for v, _ in fichiers],
            "duree_s": round(t)}, ensure_ascii=False, indent=1) + "\n")
        for v, _ in fichiers:
            v["compilee"] = ident; (VIDEOS / v["id"] / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
        print(f"{cid} : compilation {ident} ({len(fichiers)} histoires, {round(t) // 60} min)")


def main(a):
    cmd = a[0] if a else "aide"
    if cmd == "verifier":
        from .qualite import tout_controler
        pb = config.problemes() + tout_controler()
        print("\n".join(pb) if pb else f"OK : {len(config.comptes())} comptes, {len(config.themes())} thèmes.")
        sys.exit(1 if pb else 0)
    elif cmd == "decision":
        from .decision import decider
        decider(a[1], a[2])
    elif cmd == "viraux":
        from .decortiquer import viraux
        viraux(int(a[1]) if len(a) > 1 else 7)
    elif cmd == "curiosite":                        # 09/12 : le bot fouille GitHub à partir de ce qui le bloque
        from .curiosite import tourner
        tourner()
    elif cmd == "veille-outils":                    # 07/12 : nouveautés des outils qu'on utilise (modèles Google, 𝕏)
        from .veille_outils import tourner
        tourner()
    elif cmd == "entraineur":                       # 07/12 : directives par chaîne tirées des vidéos ratées et réussies
        from .entraineur import tourner
        tourner()
    elif cmd == "lyria":                            # 07/12 : musiques originales par chaîne (Lyria + écoute Gemini)
        from .lyria import remplir
        remplir(int(a[1]) if len(a) > 1 else 4)
    elif cmd == "montage-viral":
        from .montage_viral import bible
        bible(int(a[1]) if len(a) > 1 else 10)
    elif cmd == "decortiquer":
        from .decortiquer import decortiquer
        decortiquer(a[1])
    elif cmd == "kaggle-voix":
        from . import kaggle_voix
        getattr(kaggle_voix, a[1])(a[2])
    elif cmd == "drama-h3":                         # drama en vrais clips H3 : preparer|monter <id> <dossier> [plans,…]
        from . import drama_h3
        if a[1] == "preparer": drama_h3.preparer(a[2], a[3], a[4].split(",") if len(a) > 4 and a[4] else None,
                                                 a[5] if len(a) > 5 and a[5] else "fl2va")
        else: drama_h3.monter(a[2], a[3])
    elif cmd == "passerelle":                       # passerelle ecrire "<texte>" | passerelle lire
        from . import passerelle
        if a[1] == "ecrire": passerelle.ecrire(" ".join(a[2:]))
        if a[1] == "rapport": passerelle.rapport()
        if a[1] == "verifier": raise SystemExit(1 if passerelle.verifier_relais(a[2], a[3]) else 0)
        if a[1] == "recolter": passerelle.recolter()
        if a[1] == "tour": passerelle.tour()
        if a[1] == "veille": passerelle.veille()
        if a[1] == "fichiers": passerelle.fichiers()
        if a[1] == "diagnostic": passerelle.diagnostic()
        if a[1] == "purger": print("boîte du relais :", passerelle.purger_boite(), "fichier(s) retiré(s)")
        # 13/12 (leçon journal-public-sans-doc) : ce dépôt est PUBLIC et ses journaux d'atelier aussi. Après « ecrire »,
        # « rapport », « recolter » ou « verifier », le Doc entier (consignes, titres, scripts, liens Drive des vidéos pas
        # encore publiées) partait dans le journal. Il ne s'affiche plus que sur demande (« lire »), hors d'un atelier.
        elif a[1] == "lire":
            if os.environ.get("GITHUB_ACTIONS") == "true":
                t = passerelle.lire()
                print(f"Doc Passerelle : {len(t)} caractères, {t.count('[BOT ')} message(s) du bot (contenu jamais affiché ici)")
            else: print(passerelle.lire())
    elif cmd == "nuancier":                         # 12/12 : planches de titres déposées + question groupée à Gemini
        from . import nuancier
        nuancier.envoyer()
    elif cmd == "express":                          # 08/12 : moment fort sur 𝕏 → vidéo publiée en moins de 2 h
        from .express import lancer
        lancer()
    elif cmd == "palmares":                         # tableau + leçons IA de chaque chaîne
        from . import palmares
        par = palmares.palmares()
        for cid in par: palmares.lecons(cid, par, forcer="--forcer" in a)
        from . import affinage                      # consigne qui s'améliore seule (garde ou annule selon les vues)
        for cid, c in __import__("squabot.config", fromlist=["comptes"]).comptes().items():
            if c.get("actif", True): affinage.affiner(cid, par, forcer="--forcer" in a)
    elif cmd == "diagnostic":                       # 05/12 : pourquoi une chaîne floppe (trafic, blocages, pays)
        from .analyste import diagnostic
        diagnostic(forcer="--forcer" in a)
    elif cmd == "repondre":                         # 07/12 : réponses aux commentaires (--essai : sans envoyer)
        from .repondre import repondre
        repondre(essai="--essai" in a)
    elif cmd == "analyser":
        from .analyste import analyser
        analyser()        # posts communauté : arrêtés (le créateur ne les publie pas, l'API YouTube ne le permet pas)
    elif cmd == "etat-public":
        from .public import publier
        sortie = a[1] if len(a) > 1 else "etat.chiffre"
        ok = publier(sortie)      # 17/12 : état ET médias chiffrés (noms opaques)
        sys.exit(0 if ok else 1)
    elif cmd == "drama":                            # pilote Frigodrama : drama tour | drama ecrire <chaîne> <créneau> | drama dessiner <id>
        from . import drama
        if sys.argv[2] == "tour": print(drama.tour())
        elif sys.argv[2] == "ecrire": print(drama.ecrire(sys.argv[3], sys.argv[4]))
        elif sys.argv[2] == "dessiner": print(drama.dessiner(sys.argv[3]))
        elif sys.argv[2] == "consigne": print(drama.consigne_claude(sys.argv[3]))
        elif sys.argv[2] == "deposer": print(drama.deposer(sys.argv[3], sys.argv[4]))
    elif cmd == "calcul":                          # répartiteur GPU : calcul decider <noyau> "<statut kaggle>" "<lancé UTC>"
        from . import calcul
        d = calcul.decider(sys.argv[4], sys.argv[5], None, *(sys.argv[6:8]))
        if d != "attendre": calcul.noter(sys.argv[3], d, sys.argv[4], sys.argv[5])
        print(d)
    elif cmd == "eleve":                           # ce que le petit modèle maison a appris du gros œil (10/12)
        from . import eleve
        eleve.apprendre(); print(eleve.bilan())
    elif cmd == "bilan":                           # taux de rejet par chaîne et motifs (refonte 04/12)
        from .bilan import bilan
        print(bilan(int(sys.argv[2]) if len(sys.argv) > 2 else 3))
    elif cmd == "articles-essai":                   # 12/12 : Bing et GDELT trouvent-ils des articles lisibles ?
        from . import redacteur as r
        for sujet in a[1:] or ["La Villa des Cœurs Brisés saison 11", "Squeezie GP Explorer", "Kylian Mbappé Real Madrid",
                               "Booba Kaaris", "Lady Gaga Witcher"]:
            b = r._articles_bing(sujet, 3); g = r._articles_gdelt(sujet, 3)
            print(f"{sujet} : Bing {len(b)}, GDELT {len(g)}", flush=True)
            for x in b + g: print("   ", (x.get("titre") or "")[:90], "—", urllib.parse.urlparse(x["lien"]).netloc, flush=True)
    elif cmd == "outils-essai":                     # boîte à outils : Steam et archives répondent-ils ?
        from . import outils
        for jeu in sys.argv[2:] or ["Enshrouded", "Red Dead Redemption 2", "Counter-Strike 2"]: print("Steam :", outils.steam(jeu))
        for q in ["Mona Lisa theft 1911", "Eiffel tower construction"]: print("Archives :", q, outils.archives(q, 3))
        for club in ["PSG", "OM", "Real Madrid"]:      # 14/12 : couleurs et logo des équipes (duel de chiffres)
            e = outils.equipe(club)
            print("Équipe :", club, "→", None if e is None else {"c1": e["c1"], "c2": e["c2"], "logo": f"{len(e['logo'])} car." if e.get("logo") else "aucun"})
    elif cmd == "niche-revu":                      # 12/12 : « niche-revu <chaîne> <réglage>… [--note texte] [--par qui] »
        from . import niche                        # tamponne des réglages revus pour la niche actuelle de la chaîne
        a = sys.argv[2:]
        def opt(nom, defaut=""):
            if nom in a: i = a.index(nom); v = a[i + 1] if i + 1 < len(a) else defaut; del a[i:i + 2]; return v
            return defaut
        note, par = opt("--note"), opt("--par", "claude")
        if len(a) < 2: sys.exit("usage : niche-revu <chaîne> <réglage>… — réglages à revoir : " + str({c: niche.a_revoir(c) for c in config.comptes()}))
        print("revus :", niche.marquer(a[0], a[1:], par=par, note=note), "— reste :", niche.a_revoir(a[0]))
    elif cmd == "lecons-geler":                    # 04/12 : leçons réglées → registre gelé (jamais supprimées)
        from .lecons import geler
        print("gelées :", geler())
    elif cmd == "garantie":                        # 04/12 : code 3 s'il manque une vidéo aujourd'hui/demain sur une chaîne
        from .publier import garantie
        sys.exit(3 if garantie() else 0)
    elif cmd == "doublons":                        # 04/12 : même vidéo envoyée 2 fois → la moins vue repasse en privé
        from .publier import doublons, jetees, separer_creneaux
        doublons(); jetees(); separer_creneaux()      # 14/12 : jamais deux Shorts à la même minute (R-CRENEAU-DOUBLE)
    elif cmd == "sans-tags":
        from .publier import sans_tags
        sans_tags()
    elif cmd == "bienvenue-ntfy":                  # une seule fois : message d'accueil sur le canal de notifications
        from .notif import envoyer
        f = config.RACINE / "data" / "ntfy-ok"
        if not f.exists() and envoyer("Squabot est connecté ✅", "Tu recevras ici les vidéos programmées et les alertes.", 3, "robot"):
            f.write_text("ok\n"); print("notification d'accueil envoyée")
    elif cmd == "effets-apprendre":                 # 08/12 : l'atelier adapte des effets du catalogue HyperFrames
        from .atelier_effets import apprendre, inventer, adopter_gemini, rejuger
        print("gardés :", apprendre(int(a[1]) if len(a) > 1 else 3), "inventés :", inventer(int(a[2]) if len(a) > 2 else 2),
              "de Gemini :", adopter_gemini(), "revus :", rejuger())
    elif cmd == "vision-sonder":                    # 10/12 : le bot cherche et vérifie ses IA de vision (distantes + locale)
        from . import yeux
        yeux.sonder(local="--sans-locale" not in a)
        print(yeux.bilan())
    elif cmd == "vision-preuve":                    # 10/12 : preuve que l'appel RÉEL de vision obtient une réponse juste
        from . import yeux
        sys.exit(0 if yeux.preuve() else 1)
    elif cmd == "reference":                        # 10/12 : étudier une vidéo de référence sans Gemini (rythme + planches)
        from .reference import etudier
        etudier(a[1], int(a[2]) if len(a) > 2 else 150)
    elif cmd == "plume":                            # 11/12 : étudier la plume des créateurs nommés par chaque chaîne
        from .plume import passage
        passage((a[1] if len(a) > 1 and a[1] != "tous" else None), int(a[2]) if len(a) > 2 else 2)   # « plume tous 6 » : rattrapage
    elif cmd == "ia-sonde":                         # 11/12 : qui répond vraiment parmi les IA de texte
        from .llm import sonde
        sonde()
    elif cmd == "reseaux":                          # 12/12 : veille TikTok / Instagram sans compte (Monid gratuit)
        from . import reseaux
        if a[1:2] == ["essai"]: reseaux.suivre(); reseaux.essai()
        elif a[1:2] == ["fils-x"]:                  # 12/12 : quelles portes publiques, sans compte, listent les posts d'un compte 𝕏
            from . import x
            x.essai_fils(a[2:] or None)
        elif a[1:2] == ["essai-x"]:                  # 12/12 : clips 𝕏 téléchargés sans compte (adresse publique, intégration)
            from . import x
            x.essai_sans_compte()
        else:
            reseaux.suivre()
            try:                                    # 18/12 : clips Twitch des chaînes listées, à chaque passage
                from . import twitch; twitch.suivre()
            except Exception as e: print(f"veille Twitch indisponible ({type(e).__name__})", flush=True)
    elif cmd == "relais-vu":                        # 13/12 : un relais vivant signale son passage (leçon relais-fantome)
        from . import passerelle
        print(passerelle.relais_vu())
    elif cmd == "effaceur-essai":                   # 13/12 : effaceur de sous-titres sur la carte Modal, clip réel
        from . import effaceur_gpu
        effaceur_gpu.essai(a[1] if len(a) > 1 else "")
    elif cmd == "restauration-essai":               # 14/12 : agrandissement natif des rushes sur la carte, vidéo réelle
        from . import restauration_gpu
        sys.exit(0 if restauration_gpu.essai(a[1], *(a[2:3] or ["compact,rrdb"])) else 1)
    elif cmd == "monid-essai":                      # 11/12 : premier contact avec Monid (lectures publiques gratuites)
        from .monid import inventaire, tiktok_chercher
        if len(a) > 1 and a[1].strip():             # 13/12 : essai réel de la recherche TikTok par mots (journal : forme seule)
            r = tiktok_chercher(a[1])
            for p in r[:10]:
                print(f"  vidéo : {p.get('date', '')[:16]}, {p.get('likes')} j'aime, {p['medias'][0].get('duree')} s", flush=True)
        else:
            inventaire()
    elif cmd == "reference-drive":                  # 10/12 : planches d'une vidéo déposée par le créateur dans le Drive
        from .reference import depuis_drive
        depuis_drive()
    elif cmd == "restauration-essai":               # 10/12 : comparer les chaînes de restauration sur de vrais clips
        from .restauration import essai
        essai(a[1:])
    elif cmd == "vision-bilan":
        from . import yeux
        print(yeux.bilan())
    elif cmd == "rediger":
        from .redacteur import rediger, preparer
        jours = int(a[a.index("--jours") + 1]) if "--jours" in a else 3
        mx = int(a[a.index("--max") + 1]) if "--max" in a else 3
        if "--preparer" in a:                 # 12/12 : tâches communes + chaînes à écrire (JSON sur la dernière ligne)
            print(json.dumps(preparer(jours)))
        else:
            comptes = [c for c in a[a.index("--compte") + 1].split(",") if c] if "--compte" in a else None
            print("écrites :", rediger(jours, mx, comptes))
    elif cmd == "controler":
        from . import controle
        if a[1:2] == ["--publiees"]: print(controle.publiees())
        else:
            d = config.RACINE / "data" / "videos" / a[1]; v = json.loads((d / "video.json").read_text())
            mp4 = a[2] if len(a) > 2 else d / "video.mp4"
            c = controle.controler(v, mp4, ia="--ia" in a); print(controle.resume(c)); print(json.dumps(c["mesures"]))
    elif cmd == "refaire":
        from .redacteur import refaire
        refaire(a[1], a[2] if len(a) > 2 else "v2")
    elif cmd in ("fabriquer", "planche"):
        from .fabrique import fabriquer
        from .voix import VoixAttendue, QuotaVoix
        try:
            fabriquer(a[1], planche_seule=cmd == "planche")
        except (VoixAttendue, QuotaVoix) as erreur:
            quota = erreur if isinstance(erreur, QuotaVoix) else erreur.__cause__
            if cmd != "fabriquer" or not isinstance(quota, QuotaVoix):
                raise
            from .fabrique import lire, ecrire
            from .file_fabrication import prochaine_voix
            dossier = Path(a[1])
            v = lire(dossier)
            if v.get("statut") != "a_fabriquer":
                raise
            v["voix_reessayer_apres"] = prochaine_voix(quota.quotidienne).isoformat()
            ecrire(dossier, v)
            print("Fabrication différée : quota de voix, voix de la chaîne inchangée.", flush=True)
    elif cmd == "a-fabriquer":
        for f in sorted(VIDEOS.glob("*/video.json")):
            if json.loads(f.read_text()).get("statut") == "a_fabriquer": print(f.parent)
    elif cmd == "synchroniser":
        from .synchro import synchroniser
        for cid, (st, raison) in synchroniser(a[1]).items(): print(cid, st, raison)
    elif cmd == "connecter":
        from .connecter import main as connecter
        connecter(a[1:])
    elif cmd == "compilations":
        compilations(int(a[1]) if len(a) > 1 else 8)
    elif cmd == "variete":
        from .variete import par_chaine
        for cid, (score, d, n) in par_chaine().items():
            etat = "sain" if score < 35 else "à surveiller" if score < 60 else "DANGER"
            print(f"{cid:30s} risque {score:3d}/100 ({etat}) sur {n} vidéos  {d}")
    elif cmd == "tendances":
        from .tendances import tout as tendances
        tendances(a[1:] or None)
    elif cmd == "veille":
        from .veille import tout_veiller
        tout_veiller()
    elif cmd == "registre-actu":                 # 13/12 (M1-21b) : dates réelles des matchs terminés → data/actu/registre.json
        from . import registre_actu
        print("registre des événements :", registre_actu.alimenter(config.RACINE), "événements", flush=True)
    elif cmd == "calendrier":                    # 11/12 : calendrier des matchs (rafraîchi 2 fois par jour au plus)
        from . import calendrier
        calendrier.rafraichir_si_vieux()
        for l in calendrier.programme(): print("  à suivre :", l, flush=True)
    elif cmd == "x":
        from . import x
        if a[1:2] == ["telecharger"]: print("\n".join(x.telecharger(a[2], a[3])))
        elif a[1:2] == ["candidats"]: x.candidats(regarder_max=int(a[2]) if a[2:3] else None)
        elif a[1:2] == ["tendances"]: x.tendances_x()
        elif a[1:2] == ["fils"]: x.fils()           # 12/12 : veille 𝕏 sans compte (flux publics des médias)
        elif a[1:2] == ["regarder"]:
            for u in a[2:]: x.regarder(u)
        else: x.suivre()
    elif cmd == "publier":
        from .publier import publier
        publier()
    elif cmd == "dessin":
        from .dessin import lot
        lot(a[1], a[2])
    elif cmd == "mesures":                          # 13/12 : organisation/MESURES.md rempli seul (M1-14)
        from . import mesures
        print(mesures.ecrire())
    elif cmd == "atelier":                          # 13/12 : livraisons chat/* testées dans le dépôt privé (M1-13)
        from . import atelier
        atelier.lancer()
    elif cmd == "coord":                            # 18/12 : coordinateur en ombre (COORD-OMBRE-1812@1), annuaire des membres
        from . import coord
        # --veiller N : veille N secondes (un passage dès qu'un guichet ou le registre change) ; sinon un passage
        d = int(sys.argv[sys.argv.index("--veiller") + 1]) if "--veiller" in sys.argv else 0
        r = coord.veille_github(d)
        if r: print(f"annuaire : {len(r['resultat']['membres'])} membres, {len(r['resultat']['propositions'])} proposition(s)"
                    + (", écrit" if r["ecrit"] else ", inchangé"))
    elif cmd == "route":                            # 12/12 : feuille de route commune Claude + Chat (dépôt privé)
        from . import route as feuille
        taches, erreurs = feuille.rendre()
        p = feuille.prochaine(taches, (a[1:2] or ["claude"])[0])
        print(f"{len(taches)} tâches, {len(erreurs)} erreur(s)" + "".join(f"\n  ⚠ {e}" for e in erreurs)
              + (f"\nprochaine : [{p['priorite']}] {p['titre']}" if p else "\nrien à faire"))
    elif cmd == "etat":
        from .etat import main as etat_main
        etat_main()
    elif cmd == "etat-recalcul":            # 19/12 : vue d'état refaite sur les fichiers présents, sans appel réseau
        from .etat import recalculer
        recalculer()
    elif cmd == "index":
        index()
    else:
        print(__doc__)


main(sys.argv[1:])
