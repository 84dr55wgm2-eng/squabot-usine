"""Squabot comprend le clip (08/12, créateur : « le bot est aveugle… il doit savoir ce qu'il dit »).

Gemini regarde la vidéo source EN ENTIER (image + son, en vidéo native, pas une planche) et rend un découpage minuté :
qui est qui, chaque action, où elle se passe dans l'image, les répliques traduites, les passages à faire entendre (VO
façon MTV), les ralentis d'origine, ce qu'il ne faut pas couper. Le rédacteur écrit dessus, le monteur cadre avec.
La consigne vit dans le dépôt privé (recettes/comprendre.CONSIGNE)."""
import base64, json, os, subprocess, tempfile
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


def clip(mp4, paroles=None, contexte="", chaine=""):
    """→ dict du découpage, ou {"erreur": …}. Coûte un appel Gemini vidéo (clé payante en repli, comptée au budget)."""
    try: f = _leger(mp4)
    except Exception as e: return {"erreur": f"réduction : {e}"[:200]}
    if f.stat().st_size > MAX_INLINE: return {"erreur": "vidéo trop lourde"}
    pa = " ".join(f"{p.get('de')}-{p.get('a')}s « {p.get('texte')} »" for p in (paroles or []) if p.get("texte"))[:3000]
    consigne = recette.texte("comprendre.CONSIGNE").format(chaine=chaine or "?", contexte=str(contexte)[:800] or "?",
                                                         paroles=pa or "aucune")
    corps = {"contents": [{"parts": [{"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(f.read_bytes()).decode()}},
                                     {"text": consigne}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2, "maxOutputTokens": 16000}}
    # clé payante d'abord : comprendre le clip est vital (créateur 08/12) ; la gratuite sature vite en vidéo (429)
    cles = [c for c in ((os.environ.get("GEMINI_CLE_PRO") or "").strip(), (os.environ.get("GEMINI_API_KEY") or "").strip()) if c]
    print(f"  comprendre : {len(cles)} clé(s), {f.stat().st_size // 1024} ko", flush=True)
    err = "pas de clé Gemini"
    import time
    for m in MODELES:
        for cle in cles:
          for essai in range(2):
            try:
                from . import budget
                r = budget.gemini(cle, m, corps, 300, vital=True)
                t = "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"])
                d = json.loads(t[t.find("{"): t.rfind("}") + 1]); d["modele"] = m
                return d
            except Exception as e:
                corps_err = ""
                try: corps_err = e.read().decode()[:300]
                except Exception: pass
                err = f"{m} : {str(e)[:120]} {corps_err}"; print("  comprendre", err, flush=True)
                if "429" in str(e) and essai < 1: time.sleep(40 * (essai + 1)); continue
                break
    return {"erreur": err}


def resume(c, n_max=40):
    """Texte donné au rédacteur : la compréhension complète, l'ordre à raconter, chaque moment minuté."""
    if not c or c.get("erreur"): return ""
    L = ["CE QUE SQUABOT A COMPRIS DU CLIP (Gemini l'a regardé en entier avec le son) — écris DESSUS, dans cet ordre :",
         f"Compréhension : {c.get('comprehension', '')}"]
    if c.get("jeu_ou_univers"): L.append(f"Univers : {c['jeu_ou_univers']}")
    for p in c.get("personnages") or []:
        if isinstance(p, dict): L.append(f"- {p.get('nom')} : {p.get('reconnaitre', '')} ({p.get('role', '')})")
    if c.get("ordre_a_raconter"): L.append("Ordre à raconter : " + " → ".join(map(str, c["ordre_a_raconter"])))
    for m in (c.get("moments") or [])[:n_max]:
        if not isinstance(m, dict): continue
        s = f"{m.get('de')}-{m.get('a')} s [{m.get('importance', '?')}/5] {m.get('quoi', '')}"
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
