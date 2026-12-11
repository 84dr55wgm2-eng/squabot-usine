"""Les yeux du bot (10/12, créateur : « qu'est-ce qui l'empêche de chercher des IA de vision gratuites ? il se
l'installe et il n'est plus aveugle »).

Avant : en vision, le bot n'essayait que 2 ou 3 modèles aux noms écrits en dur ; un nom retiré ou un quota plein et il
devenait aveugle (1 198 effets refusés faute de juge). Maintenant :

1. SONDE : il lit lui-même le catalogue de chaque fournisseur gratuit dont il a la clé, repère les modèles qui voient,
   leur fait passer une ÉPREUVE (5 images fabriquées dont il connaît la réponse) et garde ceux qui réussissent
   (data/analyse/vision_etat.json). `llm.fournisseurs(vision=True)` les ajoute tout seul.
2. LOCALE : si aucune IA distante ne répond, il s'installe un modèle de vision libre sur la machine de l'atelier
   (Ollama, sans clé ni quota) et s'en sert. Il n'est donc JAMAIS aveugle.
Rien n'est payant, aucun compte n'est piloté, aucune clé nouvelle.
(vision.py, du 07/12, reste le regard local plan par plan de la vidéo finie ; ici, ce sont les yeux de TOUS les appels
`llm.demander(vision=True)` : juge d'effets, contrôle, compréhension des clips, audit.)"""
import base64, io, json, os, re, shutil, subprocess, time, urllib.request
from pathlib import Path
from . import config

ETAT = lambda: config.RACINE / "data" / "analyse" / "vision_etat.json"
POLICE = Path(__file__).resolve().parent / "polices" / "InterDisplay-Black.otf"

# fournisseur → (catalogue, adresse d'appel, variables de clé)
SOURCES = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/models",
               "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", ("GEMINI_API_KEY", "GOOGLE_API_KEY")),
    "github": ("https://models.github.ai/catalog/models", "https://models.github.ai/inference/chat/completions", ("GITHUB_TOKEN",)),
    "groq": ("https://api.groq.com/openai/v1/models", "https://api.groq.com/openai/v1/chat/completions", ("GROQ_API_KEY",)),
    "mistral": ("https://api.mistral.ai/v1/models", "https://api.mistral.ai/v1/chat/completions", ("MISTRAL_API_KEY",)),
    "nvidia": ("https://integrate.api.nvidia.com/v1/models", "https://integrate.api.nvidia.com/v1/chat/completions", ("NVIDIA_API_KEY",)),
    "sambanova": ("https://api.sambanova.ai/v1/models", "https://api.sambanova.ai/v1/chat/completions", ("SAMBANOVA_API_KEY",)),
    # 11/12 (créateur : « on va aussi ajouter Z ») : Z.ai, UN SEUL modèle gratuit qui voit (GLM-4.6V-Flash). Aucun catalogue
    # documenté : candidat connu essayé, et jamais un modèle payant (filtre « v-flash » dans catalogue()).
    "zai": ("https://api.z.ai/api/paas/v4/models", "https://api.z.ai/api/paas/v4/chat/completions", ("ZAI_API_KEY",)),
    "openrouter": ("https://openrouter.ai/api/v1/models", "https://openrouter.ai/api/v1/chat/completions", ("OPENROUTER_API_KEY",)),
}
VOIT = re.compile(r"(vision|[-_/.:]vl\b|vl[-_]|pixtral|llava|scout|maverick|gemma-[34]|gemma[34]|gemini|gpt-4|gpt-5|multimodal|"
                  r"minicpm|internvl|molmo|moondream|smolvlm|qwen.*vl|mistral-(small|medium)|llama-4|phi-[34].*(vision|multi)|kimi|grok)", re.I)
AVEUGLE = re.compile(r"(embed|guard|rerank|whisper|tts|audio|speech|flux|diffusion|imagen|veo|lyria|moderation|coder|realtime|"
                     r"transcri|aqa|robotics|computer-use|native-audio|live|image-generation|-image\b|nano-banana|deep-research|safety)", re.I)
LOCAUX = ("gemma3:4b", "qwen3-vl:4b", "minicpm-v:8b", "qwen2.5vl:3b")     # essayés dans cet ordre, le meilleur est gardé
OLLAMA = "http://127.0.0.1:11434"
PAR_FOURNISSEUR = 5        # modèles essayés par fournisseur et par sonde (ménage les quotas gratuits)
SEUIL = 4                  # points sur 5 pour servir de juge


def _cle(nom):
    for v in SOURCES[nom][2]:
        if os.environ.get(v): return os.environ[v]
    return ""


# ── l'épreuve : 5 images dont le bot connaît la réponse ─────────────────────────────────────────────────────────────
def epreuve():
    """→ [(nom, jpeg, question, vérifie(réponse) → bool)]. Fabriquée à chaque fois, aucune image téléchargée."""
    from PIL import Image, ImageDraw, ImageFont
    def police(t): return ImageFont.truetype(str(POLICE), t)
    def fond(): im = Image.new("RGB", (540, 960), (12, 14, 28)); return im, ImageDraw.Draw(im)
    def jpg(im): b = io.BytesIO(); im.save(b, "JPEG", quality=88); return b.getvalue()
    out = []
    im, d = fond(); d.text((270, 430), "VERDICT", font=police(92), fill="white", anchor="mm"); d.text((270, 560), "54", font=police(150), fill=(255, 214, 10), anchor="mm")
    out.append(("lecture", jpg(im), "Recopie exactement le texte visible sur l'image.", lambda r: "54" in r and "VERDICT" in r.upper()))
    q = ("Cette image est une vignette de vidéo verticale. Réponds par UN seul mot parmi : PROPRE (texte entier et lisible), "
         "COUPE (un mot est tronqué par le bord de l'image), SUPERPOSE (deux textes se chevauchent et deviennent illisibles).")
    def mot(r): return re.sub(r"[^A-Z]", "", r.upper().replace("É", "E"))
    out.append(("propre", jpg(im), q, lambda r: mot(r).startswith("PROPRE")))
    im, d = fond(); d.text((380, 480), "INCROYABLE", font=police(120), fill="white", anchor="lm")
    out.append(("coupe", jpg(im), q, lambda r: mot(r).startswith("COUPE")))
    im, d = fond(); d.text((270, 470), "RECORD BATTU", font=police(58), fill="white", anchor="mm"); d.text((270, 488), "FINALE CE SOIR", font=police(58), fill=(255, 80, 120), anchor="mm")
    out.append(("superpose", jpg(im), q, lambda r: mot(r).startswith("SUPERPOSE")))
    im, d = fond(); d.ellipse((60, 380, 240, 560), fill=(230, 30, 40)); d.rectangle((310, 380, 490, 560), fill=(40, 90, 240))
    out.append(("scene", jpg(im), "Deux formes sont dessinées. Laquelle est ROUGE : le cercle ou le carré ? Réponds par un seul mot.",
                lambda r: bool(re.search(r"cercle|rond|circle", r.lower())) and not re.search(r"carr|square", r.lower())))
    return out


# candidats essayés quand un catalogue est illisible (un identifiant disparu coûte un refus immédiat, rien de plus)
SECOURS = {"github": ("openai/gpt-4.1", "openai/gpt-4.1-mini", "openai/gpt-4o", "openai/gpt-4o-mini", "openai/gpt-5-mini",
                      "meta/llama-4-maverick-17b-128e-instruct-fp8", "microsoft/phi-4-multimodal-instruct",
                      "mistral-ai/mistral-small-2503", "mistral-ai/mistral-medium-2505"),
           "zai": ("glm-4.6v-flash",),
           "mistral": ("pixtral-12b-latest", "pixtral-large-latest", "mistral-small-latest")}
PASSAGER = re.compile(r"HTTP (408|409|425|429|5\d\d)|timed out|timeout|temporar|Connection|reset", re.I)   # à retenter demain
SANS_ISSUE = re.compile(r"HTTP (400|401|402|403|404|410|422)")                                              # payant, retiré, interdit


def _appel(url, cle, modele, jpeg, question, delai=120):
    # 10/12 (1re sonde : 0/5 sans erreur pour 3 modèles) : un modèle « qui réfléchit » dépensait ses 60 jetons à penser
    # et rendait une réponse vide → 1500 jetons, et on lit aussi le champ de réflexion si la réponse est vide
    corps = {"model": modele, "temperature": 0, "max_tokens": 1500, "messages": [{"role": "user", "content": [
        {"type": "text", "text": question},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}]}]}
    h = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "squabot"}
    if cle: h["Authorization"] = f"Bearer {cle}"
    with urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(corps).encode(), headers=h, method="POST"), timeout=delai) as r:
        brut = r.read().decode("utf-8", "replace")
    try: d = json.loads(brut)
    except ValueError: raise ValueError(f"réponse illisible ({len(brut)} caractères) : {brut[:120]!r}")     # 10/12 : GitHub rendait « Expecting value » sans qu'on sache quoi
    m = (d.get("choices") or [{}])[0].get("message") or {}
    c = m.get("content") or ""
    if isinstance(c, list): c = " ".join(str(x.get("text") or "") for x in c if isinstance(x, dict))
    c = re.sub(r"<think>.*?</think>", "", c, flags=re.S).strip()
    return c or str(m.get("reasoning_content") or m.get("reasoning") or "")


def passer(url, cle, modele, delai=120, eclair=True):
    """Fait passer l'épreuve à un modèle. → {"score": 0-5, "s": secondes par image, "rate": [...], "erreur": ""}"""
    score, rate, t0, n = 0, [], time.time(), 0
    for nom, jpeg, question, ok in epreuve():
        try:
            rep = _appel(url, cle, modele, jpeg, question, delai); n += 1
            if ok(rep): score += 1
            else:
                rate.append(nom)
                if n == 1 and eclair: return {"score": 0, "s": round(time.time() - t0, 1), "rate": ["lecture (essai éclair)"], "erreur": ""}
        except urllib.error.HTTPError as e:
            return {"score": score, "s": 0, "rate": rate, "erreur": f"HTTP {e.code} {e.read().decode(errors='replace')[:120]}"}
        except Exception as e:
            return {"score": score, "s": 0, "rate": rate, "erreur": str(e)[:120]}
        time.sleep(1.5)
    return {"score": score, "s": round((time.time() - t0) / max(n, 1), 1), "rate": rate, "erreur": ""}


# ── la sonde : le bot lit les catalogues et trouve ses yeux tout seul ───────────────────────────────────────────────
def catalogue(nom):
    """Modèles du fournisseur qui acceptent une image, les plus prometteurs d'abord."""
    url, _, _ = SOURCES[nom]; cle = _cle(nom)
    h = {"User-Agent": "squabot", "Accept": "application/vnd.github+json" if nom == "github" else "application/json"}
    if nom == "github": h["X-GitHub-Api-Version"] = "2022-11-28"
    if cle: h["Authorization"] = f"Bearer {cle}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
            brut = r.read().decode("utf-8", "replace")
        d = json.loads(brut)
    except Exception as e:
        if nom not in SECOURS: raise
        print(f"  {nom} : catalogue illisible ({str(e)[:60]}), candidats connus essayés", flush=True)
        return list(SECOURS[nom])
    lignes = d if isinstance(d, list) else d.get("data", [])
    ids = []
    for m in lignes:
        i = str(m.get("id") or "").removeprefix("models/")
        if not i or AVEUGLE.search(i): continue
        entrees = [str(x).lower() for x in (m.get("supported_input_modalities") or (m.get("architecture") or {}).get("input_modalities") or [])]
        declare = "image" in entrees or bool((m.get("capabilities") or {}).get("vision")) if isinstance(m.get("capabilities"), dict) else "image" in entrees
        if nom == "openrouter" and not i.endswith(":free"): continue          # jamais un modèle payant
        if nom == "zai" and not re.search(r"v-flash$", i, re.I): continue     # jamais un modèle payant : seul le « V-Flash » est gratuit
        if declare or VOIT.search(i): ids.append((not declare, i))
        elif nom in ("groq", "sambanova") and re.search(r"(llama|qwen|gemma|mistral|gpt|kimi)", i, re.I): ids.append((True, i))   # à l'essai éclair
    def rang(x):          # déclaré « voit » d'abord, puis les familles récentes et grandes
        t = x[1].lower()
        return (x[0], -sum(k in t for k in ("4.1", "gpt-5", "maverick", "scout", "pixtral", "small", "90b", "72b", "hydrogen", "flash", "qwen3", "gemma-4", "llama-4")),
                "magistral" in t or "medium" in t or "preview" in t, t)
    return [i for _, i in sorted(set(ids), key=rang)] + [i for i in SECOURS.get(nom, ()) if i not in {x[1] for x in ids}]


def charger():
    try: return json.loads(ETAT().read_text())
    except Exception: return {"le": "", "ok": [], "ko": {}, "local": {}}


def sonder(local=True):
    """Passe en revue tous les fournisseurs (+ les modèles locaux), écrit vision_etat.json. → l'état."""
    import datetime as dt
    avant = charger()
    etat = {"le": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "ok": [], "ko": {}, "local": avant.get("local", {})}
    deja_ko = {k for k, v in avant.get("ko", {}).items() if SANS_ISSUE.search(v)}       # inutile de les retenter chaque jour
    for nom in SOURCES:
        if not _cle(nom) or (nom == "github" and not os.environ.get("GITHUB_ACTIONS")):
            print(f"  {nom} : pas de clé ici", flush=True); continue
        try: ids = catalogue(nom)
        except Exception as e:
            print(f"  {nom} : catalogue illisible ({str(e)[:80]})", flush=True); continue
        connus = [x["modele"] for x in avant.get("ok", []) if x["nom"] == nom]
        candidats = connus + [i for i in ids if i not in connus and f"{nom}/{i}" not in deja_ko]
        print(f"  {nom} : {len(ids)} candidats au catalogue", flush=True)
        complets = refus = bons = 0
        for i in candidats:
            if complets >= PAR_FOURNISSEUR or refus >= 14 or bons >= 2: break       # 2 bons yeux par fournisseur suffisent
            r = passer(SOURCES[nom][1], _cle(nom), i)
            for attente in ((40, 90) if nom == "zai" else ()):           # 11/12 : le modèle gratuit de Z.ai répond souvent « surchargé » (429)
                if not (r["erreur"] and PASSAGER.search(r["erreur"])): break
                time.sleep(attente); r = passer(SOURCES[nom][1], _cle(nom), i)
            print(f"    {nom}/{i} : {r['score']}/5 en {r['s']} s/image {('— ' + r['erreur']) if r['erreur'] else ''} {('raté : ' + ', '.join(r['rate'])) if r['rate'] else ''}", flush=True)
            if r["score"] >= SEUIL and not r["erreur"]:
                etat["ok"].append({"nom": nom, "modele": i, "score": r["score"], "s": r["s"]}); bons += 1; complets += 1
            elif r["erreur"] and PASSAGER.search(r["erreur"]):
                etat.setdefault("plus_tard", {})[f"{nom}/{i}"] = r["erreur"][:80]; refus += 1     # saturé aujourd'hui : pas condamné
                if i in connus: etat["ok"].append(next(x for x in avant["ok"] if x["nom"] == nom and x["modele"] == i))   # reste connu
            elif r["erreur"] and SANS_ISSUE.search(r["erreur"]):
                etat["ko"][f"{nom}/{i}"] = r["erreur"]; refus += 1
            else:
                etat["ko"][f"{nom}/{i}"] = r["erreur"] or f"{r['score']}/5 (raté : {', '.join(r['rate'])})"; complets += 1
        for k in deja_ko:
            if k.startswith(nom + "/"): etat["ko"].setdefault(k, avant["ko"][k])
    etat["ok"].sort(key=lambda x: (-x["score"], x["s"]))
    if local:
        try: etat["local"] = sonder_locale() or etat["local"]
        except Exception as e: print("  vision locale : essai impossible ici :", str(e)[:120], flush=True)
    ETAT().parent.mkdir(parents=True, exist_ok=True)
    ETAT().write_text(json.dumps(etat, ensure_ascii=False, indent=1))
    print(f"  yeux du bot : {len(etat['ok'])} IA distantes qui voient bien, locale : {etat['local'].get('modele') or 'aucune'}", flush=True)
    return etat


def verifies():
    """→ [(nom, url, clé, modèle)] des IA distantes qui ont réussi l'épreuve (pour llm.fournisseurs)."""
    return [(x["nom"], SOURCES[x["nom"]][1], _cle(x["nom"]), x["modele"]) for x in charger().get("ok", [])
            if x.get("nom") in SOURCES and _cle(x["nom"])]


def morts():
    """Identifiants à ne plus essayer en vision (retirés du catalogue ou aveugles à l'épreuve)."""
    return set(charger().get("ko", {}))


# ── la vision locale : un modèle libre installé sur la machine de l'atelier ─────────────────────────────────────────
def _ollama_repond():
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=3) as r: return json.loads(r.read())
    except Exception: return None


def demarrer_locale(modele=None):
    """Installe (si besoin) et lance le serveur local, télécharge le modèle. → ("local", url, "", modèle) ou None.
    Seulement sur une machine d'atelier GitHub (jamais sur le poste de quelqu'un sans le dire)."""
    if os.environ.get("SQUABOT_SANS_VISION_LOCALE"): return None
    modele = modele or charger().get("local", {}).get("modele") or LOCAUX[1]
    if _ollama_repond() is None:
        if not os.environ.get("GITHUB_ACTIONS") and not shutil.which("ollama"): return None
        if not shutil.which("ollama"):
            print("  vision locale : installation du serveur (Ollama, libre)…", flush=True)
            r = subprocess.run("curl -fsSL https://ollama.com/install.sh | sh", shell=True, capture_output=True, text=True, timeout=600)
            if not shutil.which("ollama"):
                print("  vision locale : installation ratée :", (r.stderr or r.stdout)[-200:], flush=True); return None
        if _ollama_repond() is None:
            subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(40):
            if _ollama_repond() is not None: break
            time.sleep(1.5)
        else: return None
    presents = [m.get("name", "") for m in (_ollama_repond() or {}).get("models", [])]
    if modele not in presents:
        print(f"  vision locale : téléchargement de {modele}…", flush=True)
        r = subprocess.run(["ollama", "pull", modele], capture_output=True, text=True, timeout=1800)
        if r.returncode != 0:
            print("  vision locale : modèle indisponible :", (r.stderr or r.stdout)[-160:].strip(), flush=True); return None
    return ("local", OLLAMA + "/v1/chat/completions", "", modele)


def locale_si_prete():
    """Sans rien installer : le serveur local tourne-t-il déjà avec un modèle ? (appelé à chaque liste de fournisseurs)"""
    if os.environ.get("SQUABOT_SANS_VISION_LOCALE") or not os.environ.get("SQUABOT_VISION_LOCALE_PRETE"): return None
    return ("local", OLLAMA + "/v1/chat/completions", "", os.environ["SQUABOT_VISION_LOCALE_PRETE"])


def sonder_locale():
    """Essaie les modèles locaux candidats, garde le meilleur (score, puis vitesse). → {"modele", "score", "s", "essais"}"""
    essais, meilleur = {}, None
    for m in LOCAUX:
        f = demarrer_locale(m)
        if not f: essais[m] = "indisponible"; continue
        r = passer(f[1], "", m, delai=600)
        essais[m] = r["erreur"] or f"{r['score']}/5 en {r['s']} s/image" + (f" (raté : {', '.join(r['rate'])})" if r["rate"] else "")
        print(f"    local/{m} : {essais[m]}", flush=True)
        if not r["erreur"] and (meilleur is None or (r["score"], -r["s"]) > (meilleur["score"], -meilleur["s"])):
            meilleur = {"modele": m, "score": r["score"], "s": r["s"]}
        if meilleur and meilleur["modele"] != m: subprocess.run(["ollama", "rm", m], capture_output=True)      # place disque
        if meilleur and meilleur["score"] == 5 and meilleur["s"] < 40: break                                    # assez bon : on s'arrête
    return {**meilleur, "essais": essais} if meilleur else {"essais": essais}


def bilan():
    """Une phrase pour les journaux et l'appli."""
    e = charger()
    return (f"yeux du bot au {e.get('le') or 'jamais sondé'} : {len(e.get('ok', []))} IA distantes vérifiées "
            f"({', '.join(x['nom'] + '/' + x['modele'] for x in e.get('ok', [])[:6]) or 'aucune'}) ; "
            f"locale : {e.get('local', {}).get('modele') or 'aucune'}")


def preuve():
    """Passe 3 images de l'épreuve par le VRAI chemin de production (llm.demander, vision=True) et dit quelle IA a
    répondu et si elle a vu juste. → vrai si au moins 2 réponses justes viennent d'une IA distante."""
    from .llm import demander
    bons = 0
    for nom, jpeg, question, ok in epreuve()[:3]:
        try:
            t, qui = demander([{"role": "user", "content": [{"type": "text", "text": question}, {"type": "image_url", "image_url": {
                "url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}]}], vision=True, temperature=0, max_tokens=300)
            juste = ok(t); distant = not qui.startswith("local")
            print(f"  preuve « {nom} » : {qui} → {'juste' if juste else 'faux'}{'' if distant else ' (œil local)'}", flush=True)
            bons += juste and distant
        except Exception as e:
            print(f"  preuve « {nom} » : aucune IA n'a répondu ({str(e)[:100]})", flush=True)
    print(f"  preuve : {bons}/3 réponses justes par une IA distante", flush=True)
    return bons >= 2
