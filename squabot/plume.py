"""La plume d'un autre créateur, étudiée puis ADAPTÉE (11/12, créateur : « le bot peut analyser son écriture pour la chaîne foot
et l'adapter, pas un copier-coller ; pareil pour d'autres comptes, voire d'autres réseaux ; une écriture 2027, avec de
l'humour »). Pour chaque chaîne, `plumes:` (fiche du compte) nomme les créateurs à étudier. Le bot écoute leurs vidéos
publiques, en tire un RELEVÉ de mécaniques (types d'accroche, procédés, rythme, sur quoi porte l'humour, chute) — jamais
leurs phrases — puis une FICHE que le rédacteur lit à chaque script. Leurs tics de signature sont notés pour être ÉVITÉS.

    python -m squabot plume [compte]

Les consignes vivent dans les recettes privées (plume.RELEVE, plume.GARDE). Relevés : data/analyse/plume/<compte>/."""
import json, os, re, subprocess, tempfile, time, urllib.request
from collections import Counter
from pathlib import Path
from . import config, recette

SECONDES = 300          # ce qu'on écoute de chaque vidéo : le début, là où l'accroche et le ton se décident
PAR_PASSAGE = 2         # vidéos étudiées par passage et par créateur
CLES = ("accroches", "procedes", "phrases", "registre", "humour", "chute", "signatures")


def racine(compte):
    d = config.RACINE / "data" / "analyse" / "plume" / compte; d.mkdir(parents=True, exist_ok=True)
    return d


def recentes(youtube, n=6):
    """Les dernières vidéos publiques d'une chaîne (liste seule, aucun téléchargement) → [(id, titre)]."""
    out = []
    for onglet in ("videos", "shorts"):
        r = subprocess.run(["yt-dlp", "-q", "--no-warnings", "--flat-playlist", "--playlist-end", str(n), "--print", "%(id)s\t%(title)s",
                            f"https://www.youtube.com/{youtube}/{onglet}"], capture_output=True, text=True, timeout=120)
        out += [tuple(l.split("\t", 1)) for l in r.stdout.splitlines() if "\t" in l]
    return out


def paroles(url, secondes=SECONDES):
    """Ce qui est dit dans le début de la vidéo (son téléchargé puis transcrit ici), ou "" si YouTube refuse."""
    try:                                             # 11/12 : la transcription gratuite de Monid d'abord (YouTube refuse nos téléchargements)
        from . import monid
        dit = monid.transcription(url, "tiktok" if "tiktok.com" in url else "youtube")
        if len(dit) > 400: return dit[:secondes * 22]
    except Exception as e: print("  plume, monid :", type(e).__name__, flush=True)
    with tempfile.TemporaryDirectory() as t:
        son = Path(t) / "son.m4a"
        subprocess.run(["yt-dlp", "-q", "--no-warnings", "-f", "ba[ext=m4a]/ba/b", "--download-sections", f"*0-{secondes}", "-o", str(son), url],
                       capture_output=True, text=True, timeout=600)
        if not son.exists(): return ""
        try:
            from faster_whisper import WhisperModel
            segs, _ = WhisperModel("small", device="cpu", compute_type="int8").transcribe(str(son), language="fr", vad_filter=True)
            return " ".join(s.text.strip() for s in segs)
        except Exception as e:
            print("  plume, transcription :", str(e)[:100], flush=True); return ""


def _json(texte):
    try:
        from json_repair import loads
        r = loads(texte)
    except Exception:
        r = json.loads(texte)
    return r if isinstance(r, dict) else {}


PAUSE, REPRISE = 40, 75          # secondes entre deux vidéos regardées ; attente après un refus « trop de demandes »
ETAT = {"sature": False}
attendre = time.sleep


def par_gemini(url, consigne, secondes=SECONDES):
    """Gemini écoute lui-même le début de la vidéo (clé GRATUITE seulement : jamais la clé payante pour une étude)."""
    cle = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not cle: return {}
    corps = {"contents": [{"parts": [{"file_data": {"file_uri": url, "mime_type": "video/*"}, "video_metadata": {"end_offset": f"{secondes}s"}},
                                     {"text": consigne}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
    if ETAT["sature"]: return {}
    for essai in (1, 2):
      refus = 0
      for modele in ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash"):
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent?key={cle}",
                                     data=json.dumps(corps).encode(), headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=600) as r: rep = json.load(r)
            t = "".join(p.get("text", "") for p in rep["candidates"][0]["content"]["parts"])
            if t.strip():
                attendre(PAUSE); return _json(t)          # une vidéo pèse lourd : on reste sous la limite par minute
        except Exception as e:
            refus += "429" in str(e)
            print(f"  plume, {modele} :", re.sub(r"key=[\w-]+", "key=…", str(e))[:80], flush=True)
      if refus < 3: return {}
      if essai == 1: attendre(REPRISE)                    # limite par minute : on laisse passer la minute, une seule fois
    ETAT["sature"] = True                                  # limite du jour : on arrête d'insister jusqu'au prochain passage
    print("  plume : Gemini gratuit saturé, étude reprise au prochain passage", flush=True)
    return {}


def propre(r, auteur, url, titre=""):
    """Un relevé ne garde que des mécaniques courtes : rien qui ressemble à une phrase recopiée (≤ 160 caractères par ligne)."""
    def court(x): return " ".join(str(x).split())[:160]
    out = {"auteur": auteur, "url": url, "titre": court(titre)}
    for k in CLES:
        v = r.get(k)
        if isinstance(v, list):
            out[k] = [({"nom": court(x.get("nom"))[:40], "comment": court(x.get("comment"))} if isinstance(x, dict) else court(x)) for x in v[:6] if x]
        elif v: out[k] = " ".join(str(v).split())[:260]
    return out if out.get("procedes") or out.get("accroches") else {}


def etudier(compte, auteur, url, titre="", demander=None, ecouter=None, regarder=None):
    """Étudie UNE vidéo → relevé rangé, ou {} si rien n'a pu être écouté."""
    vid = re.sub(r"\W+", "-", url.split("v=")[-1].split("/")[-1])[-24:]
    f = racine(compte) / f"{vid}.json"
    if f.exists(): return json.loads(f.read_text())
    consigne = recette.texte("plume.RELEVE")
    dit = (ecouter or paroles)(url)
    if len(dit) > 400:
        if demander is None:
            from .llm import demander
        try:
            rep, _ = demander([{"role": "system", "content": consigne}, {"role": "user", "content": f"CRÉATEUR : {auteur}\nTITRE : {titre}\n\nCE QU'IL DIT :\n{dit[:7000]}"}],
                              json_attendu=True, temperature=0.2, max_tokens=2600)   # 1 100 coupait le JSON en route
            r = _json(rep) if isinstance(rep, str) else rep
        except Exception as e: print("  plume, relevé :", str(e)[:100], flush=True); r = {}
    else:
        r = (regarder or par_gemini)(url, consigne + f"\n\nCRÉATEUR : {auteur}\nTITRE : {titre}")
    r = propre(r or {}, auteur, url, titre)
    if r: f.write_text(json.dumps(r, ensure_ascii=False, indent=1))
    print(f"  plume {auteur} — {titre[:50]} :", f"{len(r.get('procedes', []))} procédé(s) relevés" if r else "rien d'écoutable", flush=True)
    return r


def _plat(t):
    return re.sub(r"[^a-z0-9]", "", str(t or "").lower())


def plumes_actuelles(compte):
    """Noms des plumes que la fiche de la chaîne nomme aujourd'hui (comme `passage` les écrit dans les relevés) ;
    None si la chaîne n'a pas de fiche ou ne nomme pas de plumes (rien à filtrer)."""
    c = config.comptes().get(compte)
    if not c or "plumes" not in c: return None
    out = set()
    for pl in c.get("plumes") or []:
        out.add(_plat(pl if isinstance(pl, str) else (pl.get("nom") or pl.get("youtube"))))
    out.discard("")
    return out


def hors_plumes(compte):
    """Auteurs relevés qui ne sont plus des plumes de la chaîne (leçon niche-change-tout : ancienne niche)."""
    act, out = plumes_actuelles(compte), set()
    if act is None: return out
    for f in racine(compte).glob("*.json"):
        try: a = json.loads(f.read_text()).get("auteur")
        except Exception: continue
        if a and _plat(a) not in act: out.add(str(a))
    return out


def fiche(compte):
    """La fiche que lit le rédacteur : ce qui REVIENT d'une vidéo à l'autre (une mécanique vue une seule fois n'est pas un
    style), puis les garde-fous. "" tant qu'aucune vidéo n'a été étudiée.
    12/12 (leçon niche-change-tout) : seulement les relevés des plumes que la chaîne nomme AUJOURD'HUI."""
    act = plumes_actuelles(compte)
    rel = [json.loads(f.read_text()) for f in sorted(racine(compte).glob("*.json"))]
    rel = [r for r in rel if (r.get("procedes") or r.get("accroches")) and (act is None or _plat(r.get("auteur")) in act)]
    if not rel: return ""
    noms, comment = Counter(), {}
    for r in rel:
        for p in r.get("procedes") or []:
            if isinstance(p, dict) and p.get("nom"):
                k = p["nom"].lower().strip(); noms[k] += 1; comment.setdefault(k, p.get("comment") or "")
    seuil = 2 if len(rel) >= 3 else 1
    proc = [f"{k} ({comment[k]})" if comment[k] else k for k, n in noms.most_common(7) if n >= seuil]
    dern = rel[-1]; auteurs = ", ".join(sorted({r["auteur"] for r in rel}))
    accroches = [a for r in rel[-3:] for a in (r.get("accroches") or [])][:4]
    tics = sorted({str(s) for r in rel for s in (r.get("signatures") or [])})[:8]
    l = [f"PLUME À ADAPTER (mécaniques relevées sur {len(rel)} vidéo(s) de : {auteurs}) :"]
    if accroches: l.append("- Types d'accroche : " + " ; ".join(map(str, accroches)))
    if proc: l.append("- Procédés qui reviennent : " + " ; ".join(proc))
    for k, nom in (("phrases", "Phrases et rythme"), ("registre", "Registre"), ("humour", "Sur quoi porte l'humour"), ("chute", "La chute")):
        if dern.get(k): l.append(f"- {nom} : {dern[k]}")
    if tics: l.append("- SES tics de signature, à NE JAMAIS reprendre : " + " ; ".join(tics))
    return "\n".join(l) + "\n" + recette.texte("plume.GARDE")


def pour(compte):
    """Fiche refaite à chaque lecture (rapide) : un changement de plumes ou de niche compte tout de suite."""
    try: return fiche(compte)
    except Exception:
        f = racine(compte) / "fiche.md"
        return f.read_text() if f.exists() and not hors_plumes(compte) else ""


def passage(seul=None, combien=PAR_PASSAGE):
    """Pour chaque chaîne qui nomme des plumes : étudie jusqu'à PAR_PASSAGE vidéos nouvelles par créateur, puis refait la fiche."""
    for cid in ([seul] if seul else config.comptes()):
        c = config.compte(cid); plumes = c.get("plumes") or []
        if not plumes: continue
        for pl in plumes:
            faits = 0
            for vid, titre in (recentes(pl["youtube"], max(6, combien + 4)) if pl.get("youtube") else []):
                if faits >= combien or ETAT["sature"]: break
                if (racine(cid) / f"{vid}.json").exists(): continue
                faits += 1 if etudier(cid, pl.get("nom") or pl["youtube"], f"https://www.youtube.com/watch?v={vid}", titre) else 0
        t = fiche(cid)
        if t: (racine(cid) / "fiche.md").write_text(t); print(f"  fiche de plume {cid} : {len(t)} caractères", flush=True)
        elif (racine(cid) / "fiche.md").exists(): (racine(cid) / "fiche.md").unlink()      # fiche d'anciennes plumes
