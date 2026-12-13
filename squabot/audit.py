"""Audit quotidien des vidéos pas encore sorties (créateur, 09/12).

GitHub Models (gratuit, voit les images) relit la planche-contact de chaque vidéo prête ou programmée contre les règles
de Gemini ([GEMINI-RÈGLE] de la passerelle). Ses refus :
- toujours un SEUL court message « AUDIT À VÉRIFIER » (Doc de Gemini ou boîte du relais) ; on confirme par
  « [GEMINI] VERDICT id=… : À CORRIGER » (passerelle.verdicts jette) ou laisse passer.
Chaque règle enfreinte est comptée dans data/analyse/audit_regles.json : les plus fréquentes deviennent des
vérifications en code (Claude), pour qu'une règle ne reste pas que du texte."""
import base64, datetime, json, re
from zoneinfo import ZoneInfo
from . import config

GARDE = ("pret", "prete", "programmee", "envoyee", "a_publier")


def regles(n=60):
    from .passerelle import contredit_createur, decisions_createur
    f = config.RACINE / "data" / "analyse" / "gemini_passerelle.md"
    vues, out, ds = set(), [], decisions_createur()
    for l in (f.read_text() if f.exists() else "").splitlines():
        l = l.strip()
        if not l.startswith("[GEMINI-RÈGLE]") or "COMMENTAIRES" in l[:40]: continue
        if contredit_createur(l, ds): continue            # 12/12 : une décision du créateur passe avant Gemini
        t = re.sub(r"^\[GEMINI-RÈGLE\]\s*(REMPLACE\s*)?", "", l)[:240]
        k = t[:60].lower()
        if k in vues: continue
        vues.add(k); out.append(t)
    return out[-n:]


def a_auditer():
    maintenant = datetime.datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d %H:%M")
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json")):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("statut") not in GARDE or str(v.get("date_prevue", "")) < maintenant: continue
        if v.get("audit_le"): continue
        p = f.parent / "planche.jpg"
        if p.exists(): yield f, v, p


def juger(v, planche, rs):
    from .llm import demander, extraire_json
    img = "data:image/jpeg;base64," + base64.b64encode(planche.read_bytes()).decode()
    consigne = ("Tu audites un YouTube Short AVANT publication, à partir de sa planche-contact (images minutées). "
                f"Titre : « {v.get('titre')} ». Texte dit : « {str(v.get('script', ''))[:900]} ».\n"
                "Règles à faire respecter (numérotées) :\n" + "\n".join(f"{i + 1}. {r}" for i, r in enumerate(rs)) +
                "\n\nNe signale QUE ce que tu vois vraiment sur les images ou lis dans le texte. Réponds en JSON : "
                '{"verdict": "PUBLIER" ou "JETER", "defauts": [{"regle": numéro, "ou": "x s", "preuve": "ce qu\'on voit"}]}. '
                "JETER seulement pour un défaut grave et certain (image illisible, bandes noires, écran vide, hors sujet, "
                "texte coupé, mauvaise langue). Ces vidéos parlent d'actualités plus récentes que ta formation : ne juge JAMAIS "
                "un fait vrai ou faux avec ta mémoire (un match, un transfert ou un record que tu ne connais pas n'est pas "
                "faux) ; « fait faux » seulement si le texte se contredit lui-même ou contredit ce que montrent les images.")
    t, qui = demander([{"role": "user", "content": [{"type": "text", "text": consigne},
                                                     {"type": "image_url", "image_url": {"url": img, "detail": "high"}}]}],
                      json_attendu=True, vision=True, seulement=("github/",), forts_seulement=False, temperature=0.1)
    d = extraire_json(t); d["par"] = qui
    return d


def tour(maxi=8):
    from . import passerelle
    rs = regles()
    if not rs: print("audit : aucune règle de Gemini"); return
    stats_f = config.RACINE / "data" / "analyse" / "audit_regles.json"
    stats = json.loads(stats_f.read_text()) if stats_f.exists() else {}
    a_verifier = []
    for n, (f, v, p) in enumerate(a_auditer()):
        if n >= maxi: break
        try: d = juger(v, p, rs)
        except Exception as e: print("  audit", v["id"], ":", str(e)[:150]); continue
        v["audit_le"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes"); v["audit"] = d
        defauts = [x for x in d.get("defauts") or [] if isinstance(x, dict)]
        for x in defauts:
            try: r = rs[int(x.get("regle")) - 1][:120]
            except Exception: continue
            stats[r] = stats.get(r, 0) + 1
        resume = "; ".join(f"{x.get('ou')} {x.get('preuve')}" for x in defauts)[:300]
        print(f"  audit {v['id']} : {d.get('verdict')} ({d.get('par')}) {resume[:150]}", flush=True)
        if str(d.get("verdict")).upper() == "JETER":
            # 13/12 (leçon audit-sans-memoire, règle de Chat demande 43) : l'audit seul ne jette plus rien, même
            # Gemini saturé ; son avis part à la vérification (Doc ou boîte du relais), qui juge sur les sources.
            a_verifier.append(f"id={v['id']} « {v.get('titre')} » : {resume}")
        f.write_text(json.dumps(v, ensure_ascii=False, indent=1))
    stats_f.write_text(json.dumps(dict(sorted(stats.items(), key=lambda x: -x[1])), ensure_ascii=False, indent=1))
    if a_verifier:
        passerelle.ecrire("AUDIT À VÉRIFIER (GitHub Models a vu ces défauts sur la planche ; confirme ou corrige, une ligne "
                          "par vidéo : « [GEMINI] VERDICT id=… : À CORRIGER : raison » ou « [GEMINI] VERDICT id=… : PUBLIER ») :\n"
                          + "\n".join(a_verifier))


if __name__ == "__main__":
    tour()
