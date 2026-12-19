"""Réponses aux commentaires YouTube (créateur, 07/12 : « un ton jeune, positif, bienveillant, constructif, dans le sens de la
personne, qui donne envie de discuter », sur toutes les chaînes et toutes les vidéos).
Les commentaires sont relevés par l'analyste (data/analyse/commentaires.json). Chaque commentaire reçoit au plus une réponse,
écrite par l'IA selon la recette privée repondre.CONSIGNE, puis relue par des garde-fous ici même avant l'envoi."""
import json, re, urllib.request
from . import config, recette

MAX_PAR_TOUR = 15                       # peu à la fois : YouTube repère les rafales de réponses automatiques
LONGUEUR_MAX = 220
INTERDITS = re.compile(r"https?://|www\.|#\w|abonne|abonnez|lien en bio|clique|merci pour votre retour|n'hésitez pas|"
                       r"absolument !|tout à fait !|excellente (remarque|question)|en tant qu'(ia|assistant)|"
                       # 07/12 (créateur) : personne ne doit deviner que la chaîne est automatisée
                       r"\bia\b|\bi\.a\.|intelligence artificielle|chat ?gpt|gemini|claude|\brobot|\bbots?\b|automati|algorithme|"
                       r"on teste|on a test|des tests?\b|quel (genre de )?(ton|style|voix)|tu préférerais quel", re.I)


def verifier(reponse):
    """Garde-fous avant envoi. Renvoie la liste des défauts (vide = envoyable)."""
    r = (reponse or "").strip()
    pb = []
    if not r: pb.append("vide")
    if len(r) > LONGUEUR_MAX: pb.append(f"trop longue ({len(r)} car.)")
    if INTERDITS.search(r): pb.append(f"tournure interdite : {INTERDITS.search(r).group(0)}")
    if sum(1 for ch in r if ord(ch) > 0x2600 and not ch.isalpha()) > 2: pb.append("trop d'émojis")
    if re.search(r"\b(vous|votre|vos)\b", r, re.I): pb.append("vouvoiement")
    # 07/12 (créateur) : le compte répond comme UNE personne, le créateur (« je »), jamais « on / nous / l'équipe »
    # « on » interdit même au sens général (créateur : « je lâche rien » plutôt que « on ne lâche rien »)
    m = re.search(r"\b(nous|notre|nos|l'équipe|la chaîne|on|qu'on|l'on)\b", r, re.I) or _nom_de_chaine(r)
    if m: pb.append(f"pas à la 1re personne : « {m.group(0)} »")
    return pb


def _nom_de_chaine(r):
    """12/12 : les noms de chaîne viennent des fiches (nom + anciens_noms ; le nom de la chaîne foot manquait à la liste écrite à la
    main). Un nom qui commence par un article (« LE … ») n'est reconnu qu'écrit comme lui : la même expression en minuscules est permise."""
    from . import niche
    for n in niche.noms_de_chaines():
        art = bool(re.match(r"(?i)(le|la|les|l')\b", n))
        m = re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", r, 0 if art else re.I)
        if m: return m
    return None


def _contexte(c):
    v = next((json.loads(f.read_text()) for f in (config.RACINE / "data" / "videos").glob("*/video.json")
              if json.loads(f.read_text()).get("youtube_id") == c.get("video")), {})
    suivi = json.loads((config.RACINE / "data" / "analyse" / "suivi.json").read_text()) \
        if (config.RACINE / "data" / "analyse" / "suivi.json").exists() else {}
    s = suivi.get(c.get("video"), {})
    ctx = {"titre": v.get("titre") or c.get("titre"), "script": (v.get("script") or "")[:1200],
           "vues": s.get("vues"), "likes": s.get("likes"), "date": v.get("date_prevue")}
    # 12/12 (créateur : « donner des ressources au bot pour mieux répondre ») : de quoi répondre comme quelqu'un qui connaît
    # le sujet — ce que dit la description, si l'histoire est vérifiée, et ce que le public du clip d'origine en pense
    if v.get("description"): ctx["description"] = str(v["description"])[:500]
    ctx["_theme"] = v.get("theme")          # 12/12 : le caractère de la réponse suit le thème de la vidéo commentée
    if v.get("verite"): ctx["verification"] = {"virale-non-verifiee": "histoire virale, non vérifiée : ne rien affirmer de plus",
                                               "vraie": "histoire vraie, sources lues"}.get(v["verite"], v["verite"])
    try:
        from . import reseaux
        source = next((u for u in (v.get("sources") or []) if reseaux._sorte(u)), None)
        cs = reseaux.commentaires(source, n=6) if source else []
        if cs: ctx["public_du_clip_d_origine"] = [x["texte"][:140] for x in cs]
    except Exception as e: print("  commentaires du clip :", str(e)[:80], flush=True)
    return ctx


def ecrire(c, chaine, deja=()):
    from .llm import demander, extraire_json
    ctx = _contexte(c)
    th_video = ctx.pop("_theme", None)
    consigne = recette.texte("repondre.CONSIGNE", compte=c.get("compte"), theme=th_video).replace("{chaine}", chaine)
    if consigne.startswith("[recette privée absente"): raise RuntimeError("consigne privée repondre.CONSIGNE absente")
    # 09/12 (créateur : « je veux que Gemini développe ça ») : règles de réponse écrites par le conseiller Gemini dans le Doc
    # Passerelle, lignes « [GEMINI-RÈGLE] COMMENTAIRES | <chaîne ou TOUTES> | règle ».
    g = config.RACINE / "data" / "analyse" / "gemini_passerelle.md"
    if g.exists():
        regles = [l.split("|", 2)[2].strip() for l in g.read_text().splitlines()
                  if "COMMENTAIRES" in l and "[GEMINI-R" in l and l.count("|") >= 2
                  and (chaine.lower() in l.split("|")[1].lower() or "toutes" in l.split("|")[1].lower())]
        if regles:
            consigne += "\n\nRÈGLES DU CONSEILLER (prioritaires sur le style, jamais sur les interdits) :\n- " + "\n- ".join(dict.fromkeys(regles[-40:]))
    msg = (f"VIDÉO : {json.dumps(ctx, ensure_ascii=False)}\n\nCOMMENTAIRE de {c.get('auteur')} "
           f"({c.get('likes', 0)} like(s)) :\n{c.get('texte')}")
    if deja: msg += ("\n\nRÉPONSES DÉJÀ ÉCRITES SOUS CETTE VIDÉO (ne reprends ni leur début, ni leur question, ni leurs mots) :\n- "
                     + "\n- ".join(deja))
    for essai in range(2):
        rep, qui = demander([{"role": "system", "content": consigne}, {"role": "user", "content": msg}],
                            json_attendu=True, temperature=0.9, max_tokens=600, gros=True)
        d = extraire_json(rep)
        if not d.get("repondre"): return None, d.get("pourquoi") or "pas de réponse", qui
        pb = verifier(d.get("reponse"))
        if not pb: return d["reponse"].strip(), "", qui
        msg += f"\n\nTa réponse précédente est refusée ({', '.join(pb)}). Réécris-la."
    return None, "garde-fous : " + ", ".join(pb), qui


def envoyer(jeton, fil, texte):
    corps = json.dumps({"snippet": {"parentId": fil, "textOriginal": texte}}).encode()
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/comments?part=snippet", corps,
                                 {"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r: return json.load(r).get("id")


PERMISSION = "https://www.googleapis.com/auth/youtube.force-ssl"
_PORTEES = {}


def peut_commenter(compte, jetons):
    """La connexion YouTube de la chaîne permet-elle de répondre ? (une vérification par chaîne et par passage)"""
    if compte in _PORTEES: return _PORTEES[compte]
    from . import publier
    try:
        if compte not in jetons: jetons[compte] = publier._jeton(compte)
        with urllib.request.urlopen("https://oauth2.googleapis.com/tokeninfo?access_token=" + jetons[compte], timeout=20) as r:
            ok = PERMISSION in json.load(r).get("scope", "").split()
    except Exception as e:
        print(f"  {compte} : permissions illisibles ({str(e)[:80]})", flush=True); ok = True
    if not ok: print(f"::warning title=réponses::{compte} : reconnecter la chaîne YouTube (permission « commentaires » manquante)", flush=True)
    _PORTEES[compte] = ok
    return ok


def repondre(essai=False):
    """essai=True : écrit les réponses sans les envoyer (affichées seulement)."""
    from . import publier
    f = config.RACINE / "data" / "analyse" / "commentaires.json"
    if not f.exists(): print("::warning::aucun commentaire relevé" if essai else "aucun commentaire relevé"); return
    coms = json.loads(f.read_text())
    if essai: print(f"::notice title=commentaires::{len(coms)} relevés, {sum(1 for c in coms.values() if not isinstance(c.get('reponse'), dict))} sans réponse")
    jetons, faits = {}, 0
    for fil, c in coms.items():
        if faits >= MAX_PAR_TOUR: break
        from . import conso                            # 19/12 : une réponse = 50 unités ; la réserve du quota va aux retraits
        if not essai and not conso.lecture_youtube_permise(config.RACINE):
            print("réponses suspendues : la moitié du quota YouTube du jour est dépensée", flush=True); break
        # une « reponse » en simple texte = brouillon de la tournée de nuit, jamais envoyé (avant le 07/12) : on la réécrit
        if isinstance(c.get("reponse"), dict) or c.get("sans_reponse") or c.get("de_la_chaine"): continue
        compte = c.get("compte")
        chaine = (config.compte(compte) or {}).get("nom", compte)
        # 07/12 (403 « insufficient authentication scopes » à chaque passage, 6 réponses écrites pour rien) : la connexion
        # YouTube de la chaîne doit avoir la permission « commentaires » (youtube.force-ssl) ; sinon on n'écrit rien.
        if not essai and not peut_commenter(compte, jetons): continue
        try:
            deja = [x["reponse"]["texte"] if isinstance(x.get("reponse"), dict) else x.get("_essai", "")
                    for x in coms.values() if x.get("video") == c.get("video") and x is not c]
            texte, pourquoi, qui = ecrire(c, chaine, [d for d in deja if d])
            if essai and texte: c["_essai"] = texte
        except Exception as e:
            print(("::warning title=réponse::" if essai else "  ") + f"réponse {fil} : {str(e)[:160]}", flush=True); continue
        ligne = f"[{chaine}] « {c.get('texte', '')[:90]} » → {texte or '(pas de réponse : ' + pourquoi + ')'}  ({qui})"
        print(("::notice title=réponse::" if essai else "  ") + ligne.replace("\n", " "), flush=True)
        if essai: continue
        if not texte:
            c["sans_reponse"] = pourquoi; continue
        try:
            if compte not in jetons: jetons[compte] = publier._jeton(compte)
            c["reponse"] = {"texte": texte, "id": envoyer(jetons[compte], fil, texte), "par": qui}
            faits += 1
        except Exception as e:
            corps = e.read().decode(errors="replace")[:200] if hasattr(e, "read") else ""
            print(f"  envoi {fil} : {e} {corps}", flush=True)
        f.write_text(json.dumps(coms, ensure_ascii=False, indent=1))
    f.write_text(json.dumps(coms, ensure_ascii=False, indent=1))
    print(f"réponses aux commentaires : {faits} envoyée(s)", flush=True)
