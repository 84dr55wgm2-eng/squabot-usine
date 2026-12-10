"""Squabot comprend le clip (08/12, créateur : « le bot est aveugle… il doit savoir ce qu'il dit »).

Gemini regarde la vidéo source EN ENTIER (image + son, en vidéo native, pas une planche) et rend un découpage minuté :
qui est qui, chaque action, où elle se passe dans l'image, les répliques traduites, les passages à faire entendre (VO
façon MTV), les ralentis d'origine, ce qu'il ne faut pas couper. Le rédacteur écrit dessus, le monteur cadre avec.
La consigne vit dans le dépôt privé (recettes/comprendre.CONSIGNE)."""
import base64, json, os, re, subprocess, tempfile
from pathlib import Path
from . import recette

MODELES = ("gemini-4-carbon", "gemini-4-neon", "gemini-3.8-flash")
MAX_INLINE = 18 * 1024 * 1024


def _leger(mp4):
    """Vidéo envoyée en ligne : ≤ 18 Mo (480p, son mono) — Gemini échantillonne lui-même les images."""
    if Path(mp4).stat().st_size <= MAX_INLINE: return Path(mp4)
    out = Path(tempfile.mkdtemp()) / "leger.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(mp4), "-vf", "scale=-2:480", "-c:v", "libx264",
                    "-crf", "30", "-preset", "veryfast", "-c:a", "aac", "-ac", "1", "-b:a", "64k", str(out)],
                   check=True, timeout=300)
    return out


MORTES = set()      # 09/12 : clé au plafond du mois ou au quota du jour → plus essayée de tout le passage (2 h perdues)


def clip(mp4, paroles=None, contexte="", chaine="", coupes=None, indices="", preuve=None, gros_oeil=None):
    """→ dict du découpage, ou {"erreur": …}. Coûte un appel Gemini vidéo (clé payante en repli, comptée au budget)."""
    try: f = _leger(mp4)
    except Exception as e: return {"erreur": f"réduction : {e}"[:200]}
    if f.stat().st_size > MAX_INLINE: return {"erreur": "vidéo trop lourde"}
    pa = " ".join(f"{p.get('de')}-{p.get('a')}s « {p.get('texte')} »" for p in (paroles or []) if p.get("texte"))[:3000]
    consigne = recette.texte("comprendre.CONSIGNE").format(chaine=chaine or "?", contexte=str(contexte)[:800] or "?",
                                                         paroles=pa or "aucune")
    # 10/12 (créateur : « chacun voit un bout, personne n'assemble ») : les mesures du bot (plans, temps morts, ballon,
    # position de l'action) sont données à l'IA comme des faits, puis son découpage est corrigé et vérifié par deux yeux.
    from . import perception
    try: mes = perception.mesurer(mp4, coupes, preuve=preuve)
    except Exception as e: mes = {}; print("  perception : mesure impossible", str(e)[:100], flush=True)
    if True:
        consigne += "\n\n" + recette.texte("perception.FAITS").format(faits="\n".join("- " + f for f in mes.get("faits", [])) or "aucun",
                                                                     indices=str(indices)[:1200] or "aucun",
                                                                     erreurs="\n".join("- " + e for e in perception.erreurs_passees()) or "aucune")
    corps = {"contents": [{"parts": [{"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(f.read_bytes()).decode()}},
                                     {"text": consigne}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2, "maxOutputTokens": 16000}}
    # clé payante d'abord : comprendre le clip est vital (créateur 08/12) ; la gratuite sature vite en vidéo (429)
    cles = [c for c in ((os.environ.get("GEMINI_CLE_PRO") or "").strip(), (os.environ.get("GEMINI_API_KEY") or "").strip()) if c]
    print(f"  comprendre : {len(cles)} clé(s), {f.stat().st_size // 1024} ko", flush=True)
    err = "pas de clé Gemini"
    import time
    # gros_oeil : None = dans la chaîne (après Gemini vidéo) ; False = jamais (clip seulement candidat : la carte est comptée) ;
    # "seul" = lui uniquement (clip retenu pour un script, déjà compris une première fois par les yeux gratuits)
    if os.environ.get("SQUABOT_OEIL_FORCE") == "gpu" or gros_oeil == "seul": cles = []
    for m in MODELES:
        for cle in cles:
          if cle in MORTES: continue
          for essai in range(2):
            try:
                from . import budget
                r = budget.gemini(cle, m, corps, 300, vital=True)
                t = "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"])
                d = json.loads(t[t.find("{"): t.rfind("}") + 1]); d["modele"] = m
                return perception.assembler(mp4, d, mes)
            except Exception as e:
                corps_err = ""
                try: corps_err = e.read().decode()[:300]
                except Exception: pass
                err = f"{m} : {str(e)[:120]} {corps_err}"; print("  comprendre", err, flush=True)
                if re.search(r"spending cap|per ?day|daily|exceeded your current quota", corps_err, re.I):
                    MORTES.add(cle); break
                if "429" in str(e) and essai < 1: time.sleep(40 * (essai + 1)); continue
                break
    # 08/12 (créateur : « quelque chose qui prend le relais quand Gemini est plein ») : planches d'images minutées
    # (méthode de claude-real-video : images serrées + transcription) envoyées aux autres IA de vision gratuites
    # 10/12 : avant les planches de vignettes, le gros œil sur carte graphique (Modal) regarde les images du clip lui-même
    from . import oeil_gpu
    g = oeil_gpu.decouper(f, consigne, mes, contexte, cle=Path(mp4).stem) if gros_oeil is not False else None
    if g:
        g = perception.assembler(mp4, g, mes)
        if not g.get("erreur"): return g          # un découpage faux (minutage au-delà du clip) laisse la main au suivant
    if gros_oeil == "seul": return {"erreur": "gros œil indisponible"}
    try:                                                      # sans carte : ce que l'élève a appris du gros œil sert de faits
        from . import eleve
        consigne += eleve.faits(mp4, mes)
    except Exception as e: print("  élève : muet", str(e)[:100], flush=True)
    r = relais(mp4, consigne)
    if r and not r.get("erreur"): r = perception.assembler(mp4, r, mes)
    if r and not r.get("erreur"): return r
    return {"erreur": err + (f" ; relais : {r.get('erreur')}" if r else "")}


def planches(mp4, pas=0.5, par_planche=16, cote=360):
    """Images de la vidéo toutes les `pas` s, minutées, en planches de 4×4 (JPEG base64) — au plus 3 planches."""
    import cv2, io
    from PIL import Image, ImageDraw
    cap = cv2.VideoCapture(str(mp4)); fps = cap.get(cv2.CAP_PROP_FPS) or 30
    duree = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / fps
    pas = max(pas, duree / (par_planche * 3)) if duree else pas
    vign, t = [], 0.0
    while t < duree:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
        if not ok: break
        im = Image.fromarray(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)); im.thumbnail((cote, cote))
        c = Image.new("RGB", (cote, cote + 30)); c.paste(im, ((cote - im.width) // 2, 30))
        ImageDraw.Draw(c).text((6, 6), f"{t:.1f} s", fill=(255, 230, 0)); vign.append(c); t += pas
    cap.release()
    out = []
    for i in range(0, len(vign), par_planche):
        lot = vign[i:i + par_planche]; P = Image.new("RGB", (cote * 4, (cote + 30) * (-(-len(lot) // 4))))
        for k, v in enumerate(lot): P.paste(v, ((k % 4) * cote, (k // 4) * (cote + 30)))
        b = io.BytesIO(); P.save(b, "JPEG", quality=70)
        out.append("data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode())
    return out


def relais(mp4, consigne):
    try:
        from .llm import demander, extraire_json
        imgs = planches(mp4)
        if not imgs: return {"erreur": "aucune image"}
        contenu = [{"type": "text", "text": consigne + "\n\nTu ne vois pas la vidéo mais ses images dans l'ordre, minutées en "
                    "jaune (planches de 4×4, lecture ligne par ligne). Sers-toi des minutages pour « de »/« a » et de la "
                    "transcription pour les répliques."}] + [{"type": "image_url", "image_url": {"url": u, "detail": "high"}} for u in imgs]
        rep, qui = demander([{"role": "user", "content": contenu}], json_attendu=True, vision=True, temperature=0.2, max_tokens=8000)
        d = extraire_json(rep)
        if not isinstance(d, dict) or not d.get("moments"): return {"erreur": f"relais {qui} : réponse vide"}
        d["modele"] = f"relais {qui}"
        return d
    except Exception as e:
        return {"erreur": f"relais : {str(e)[:150]}"}


def minutage_faux(c, duree):
    """Le découpage enregistré dépasse-t-il la durée du clip ? (stock : découpages faits avant le garde-fou du 10/12)"""
    try:
        fins = [float(m.get("a") or m.get("de") or 0) for m in (c or {}).get("moments") or [] if isinstance(m, dict)]
        return bool(fins) and float(duree or 0) > 0 and max(fins) > float(duree) * 1.15 + 1
    except (TypeError, ValueError):
        return False


def resume(c, n_max=40, duree=None):
    """Texte donné au rédacteur : la compréhension complète, l'ordre à raconter, chaque moment minuté."""
    if not c or c.get("erreur") or minutage_faux(c, duree): return ""
    L = [("CE QUE SQUABOT A COMPRIS DU CLIP (Gemini l'a regardé en entier avec le son) — écris DESSUS, dans cet ordre :"
          if str(c.get("modele", "")).startswith("gemini") else
          "CE QUE SQUABOT A COMPRIS DU CLIP (lu sur des images minutées, sans le mouvement : vérifie chaque seconde sur la planche) — écris DESSUS, dans cet ordre :"),
         f"Compréhension : {c.get('comprehension', '')}"]
    if c.get("jeu_ou_univers"): L.append(f"Univers : {c['jeu_ou_univers']}")
    for p in c.get("personnages") or []:
        if isinstance(p, dict): L.append(f"- {p.get('nom')} : {p.get('reconnaitre', '')} ({p.get('role', '')})")
    if c.get("ordre_a_raconter"): L.append("Ordre à raconter : " + " → ".join(map(str, c["ordre_a_raconter"])))
    for f in ((c.get("mesures") or {}).get("faits") or [])[:30]: L.append(f"MESURÉ (sûr) : {f}")
    for m in (c.get("moments") or [])[:n_max]:
        if not isinstance(m, dict): continue
        s = f"{m.get('de')}-{m.get('a')} s [{m.get('importance', '?')}/5] {m.get('quoi', '')}"
        if m.get("temps_mort"): s += " — TEMPS MORT, NE PAS MONTRER"
        if m.get("verifie") == "confirme": s += " — VU PAR DEUX YEUX"
        elif m.get("verifie") == "conteste": s += " — CONTESTÉ : ne raconte que ce qui est écrit ici"
        if m.get("non_vu"): s += f" — NE SE VOIT PAS À L'IMAGE : {m['non_vu']} (ne le dis pas comme si on le voyait)"
        if m.get("qui"): s += f" — {m['qui']}"
        if m.get("ou_x") is not None: s += f" — action à x={m['ou_x']} ({m.get('cadre', '')})"
        if m.get("replique"): s += f" — dit « {m['replique']} »" + (f" = « {m['traduction']} »" if m.get("traduction") else "")
        if m.get("vo"): s += " — À FAIRE ENTENDRE (VO)"
        if m.get("ralenti"): s += " — ralenti d'origine, ne pas accélérer"
        if m.get("ne_pas_couper"): s += " — NE PAS COUPER"
        L.append(s)
    if c.get("vannes"): L.append("Vannes possibles : " + " | ".join(map(str, c["vannes"][:10])))
    if c.get("pieges"): L.append("Pièges à éviter : " + " | ".join(map(str, c["pieges"][:8])))
    if c.get("duree_minimale"): L.append(f"Durée minimale pour comprendre : {c['duree_minimale']} s")
    return "\n".join(L)
