"""IA de texte (et d'image) gratuites, plusieurs fournisseurs en relais : si l'un refuse (quota, panne), on passe au suivant.

Ordre : notre IA sur le TPU Kaggle quand elle tourne (Qwen3.8-27B, workflow ia-tpu.yml) → Gemini (clé GEMINI_API_KEY, gratuite) → OVHcloud et Kilo (gratuits, sans clé ni compte)
→ Groq (GROQ_API_KEY) → NVIDIA NIM (NVIDIA_API_KEY) → OpenRouter (:free, OPENROUTER_API_KEY) → Cloudflare Workers AI
(clé déjà utilisée pour les dessins). Tous parlent le format « OpenAI chat/completions » sauf Cloudflare.

    from squabot.llm import demander
    texte, qui = demander([{"role": "system", "content": "…"}, {"role": "user", "content": "…"}], json_attendu=True)
"""
import json, os, re, time, urllib.error, urllib.request

ECHECS = {}          # fournisseur:modèle → heure de l'échec (on ne le réessaie pas pendant 10 min)


def _env(*noms):
    for n in noms:
        v = (os.environ.get(n) or "").strip()
        if v: return v
    return ""


def tpu_ids():
    """Sujet ntfy et clé de NOTRE IA sur le TPU Kaggle, dérivés du secret KAGGLE_API_TOKEN (personne d'autre ne les devine)."""
    import hashlib
    t = _env("KAGGLE_API_TOKEN")
    if not t: return None, None
    h = hashlib.sha256(("squabot-tpu:" + t).encode()).hexdigest()
    return "sqb-" + h[:24], "sk-" + h[24:56]


_TPU = {}


def tpu_adresse():
    """Adresse de l'IA du TPU si elle tourne en ce moment (dernier événement « ready » sur ntfy, sans arrêt après)."""
    if "url" in _TPU and time.time() - _TPU["le"] < 600: return _TPU["url"]
    topic, _ = tpu_ids(); url = None
    if topic:
        try:
            with urllib.request.urlopen(f"https://ntfy.sh/{topic}/json?poll=1&since=12h", timeout=15) as r:
                for ligne in r.read().decode().splitlines():
                    try: ev = json.loads(json.loads(ligne).get("message") or "{}")
                    except Exception: continue
                    if ev.get("phase") == "ready" and ev.get("endpoint"): url = ev["endpoint"].rstrip("/") + "/chat/completions"
                    elif ev.get("phase") in ("auto-shutdown", "failed", "tunnel-failed", "stopped"): url = None
        except Exception as e:
            print("  TPU : ntfy illisible :", str(e)[:80], flush=True)
    _TPU.update(url=url, le=time.time())
    return url


_CATALOGUES = {}
# 05/12 (meta/llama-3.3-70b-instruct retiré par NVIDIA le 26/08 : HTTP 410 à chaque appel) : on ne fige plus le nom du
# modèle, on lit le catalogue du fournisseur (une fois par passe) et on prend le premier préféré qui existe encore.
PREFERES = {
    "nvidia": ("deepseek-ai/deepseek-v3", "qwen/qwen3", "moonshotai/kimi-k2", "mistralai/mistral-large",
               "meta/llama-4-maverick", "nvidia/llama-3.3-nemotron-super", "meta/llama-3.3-70b-instruct"),
    "groq": ("openai/gpt-oss-120b", "moonshotai/kimi-k2", "meta-llama/llama-4", "llama-4", "qwen/qwen3", "deepseek", "llama-3.3-70b", "llama-3.1"),
    "openrouter": ("deepseek/deepseek-chat", "deepseek/deepseek-v3", "qwen/qwen3", "moonshotai/kimi-k2",
                   "meta-llama/llama-4-maverick", "meta-llama/llama-3.3-70b-instruct"),
}


def choisir_modele(nom, url_modeles, cle, defaut, gratuit=False):
    """Premier modèle préféré présent au catalogue du fournisseur (le plus récent si plusieurs) ; `defaut` si illisible."""
    if nom not in _CATALOGUES:
        ids = []
        try:
            req = urllib.request.Request(url_modeles, headers={"Authorization": f"Bearer {cle}", "User-Agent": "squabot"})
            with urllib.request.urlopen(req, timeout=20) as r:
                ids = [m.get("id", "") for m in json.loads(r.read()).get("data", [])]
        except Exception as e:
            print(f"  {nom} : catalogue illisible ({str(e)[:80]})", flush=True)
        _CATALOGUES[nom] = ids
    ids = [i for i in _CATALOGUES[nom] if not gratuit or i.endswith(":free")]
    for pref in PREFERES.get(nom, ()):
        trouves = sorted((i for i in ids if i.startswith(pref) and not re.search(r"(vl|vision|embed|guard|reward|coder)", i)), reverse=True)
        if trouves: return trouves[0]
    return defaut


# 11/12, mesuré par la sonde et confirmé par le créateur : ces IA ne répondent pas sans payer (ou répondent vide). On ne perd
# plus de temps à les appeler ; la sonde (`ia-sonde.yml`) continue de les essayer pour voir si ça change.
HORS_SERVICE = {"mistral": "API réservée au paiement à l'usage depuis 12/2026", "sambanova": "paiement requis (402)",
                "github": "répond « OK » sans contenu, cause non trouvée"}


GEMINI_GRATUIT = "gemini-4-hydrogen"
GEMINI_PRO = "gemini-4-carbon"


def secours_gemini(texte):
    """Le secours Studio ne peut engager les crédits Pro qu'après un vrai 429 gratuit."""
    from . import budget
    gratuite = _env("GEMINI_API_KEY", "GOOGLE_API_KEY")
    pro = _env("GEMINI_CLE_PRO")
    if not gratuite or gratuite == pro: return None
    corps = {"contents": [{"role": "user", "parts": [{"text": texte}]}],
             "systemInstruction": {"parts": [{"text": "Renvoie le script demandé en JSON avec son id, ou un objet JSON avec id et refus motivé."}]},
             "generationConfig": {"responseMimeType": "application/json"}}
    try:
        rep = budget.gemini(gratuite, GEMINI_GRATUIT, corps)
    except urllib.error.HTTPError as exc:
        if exc.code != 429 or not pro: raise
        rep = budget.gemini(pro, GEMINI_PRO, corps, vital=True)
    parts = rep["candidates"][0]["content"]["parts"]
    return extraire_json("".join(p.get("text", "") for p in parts if not p.get("thought")))


def fournisseurs(vision=False):
    """Liste (nom, url, clé, modèle) dans l'ordre d'essai. Les modèles « vision » acceptent une image."""
    l = []
    u = tpu_adresse()
    if u: l.append(("tpu", u, tpu_ids()[1], "qwen3.8-27b"))     # notre IA (Kaggle TPU, gratuite, voit les images)
    g = _env("GEMINI_API_KEY", "GOOGLE_API_KEY")
    if g:
        # 07/12 (créateur : « maximise ce que tu peux ») : chaque modèle a SON quota gratuit du jour → tous les modèles
        # d'écriture ouverts à la clé gratuite (inventaire-google), Gemini 4 Hydrogen (le plus récent, 2,5× plus rapide) en tête.
        for m in (GEMINI_GRATUIT, "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash",
                  "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemma-4-31b-it", "gemma-4-26b-a4b-it"):
            l.append(("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", g, m))
    # 09/12 (créateur : clé Gemini payante au plafond) : GitHub Models, gratuit avec le jeton des ateliers (permission
    # « models: read »), sans clé à créer. Quotas modestes par jour : renfort d'écriture, pas fournisseur principal.
    k = _env("GITHUB_TOKEN")
    if k and os.environ.get("GITHUB_ACTIONS"):
        for m in ("openai/gpt-4.1", "deepseek/deepseek-v3-0324", "openai/gpt-4.1-mini"):
            if vision and "deepseek" in m: continue
            l.append(("github", "https://models.github.ai/inference/chat/completions", k, m))
    # Sans clé ni compte : OVHcloud (France/UE, 2 requêtes/min par modèle) et la passerelle gratuite de Kilo.
    ovh = "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions"
    kilo = "https://api.kilo.ai/api/gateway/chat/completions"
    l.append(("ovh", ovh, "", "Qwen3.5-397B-A17B"))
    l.append(("kilo", kilo, "", "nvidia/nemotron-3.5-super-vl:free"))
    if not vision:
        l.append(("kilo", kilo, "", "nvidia/nemotron-3-ultra-550b-a55b:free"))
        l.append(("ovh", ovh, "", "gpt-oss-120b"))
    l.append(("ovh", ovh, "", "Qwen3.6-27B"))
    k = _env("GROQ_API_KEY")
    if k and not vision:
        # 11/12 : le modèle en dur n'existait plus (HTTP 404 à chaque appel, Groq n'avait jamais répondu) : lu au catalogue
        l.append(("groq", "https://api.groq.com/openai/v1/chat/completions", k,
                  choisir_modele("groq", "https://api.groq.com/openai/v1/models", k, "llama-3.3-70b-versatile")))
    k = _env("CEREBRAS_API_KEY")          # 03/12 : très rapide, gros quota quotidien gratuit (inactif sans clé)
    if k and not vision:
        l.append(("cerebras", "https://api.cerebras.ai/v1/chat/completions", k, "gpt-oss-120b"))
        l.append(("cerebras", "https://api.cerebras.ai/v1/chat/completions", k, "llama-3.3-70b"))
    k = _env("MISTRAL_API_KEY")           # 03/12 : offre gratuite « Experiment », français natif (inactif sans clé)
    if k:
        l.append(("mistral", "https://api.mistral.ai/v1/chat/completions", k, "mistral-medium-latest" if vision else "mistral-large-latest"))
    k = _env("NVIDIA_API_KEY")
    if k and not vision:
        l.append(("nvidia", "https://integrate.api.nvidia.com/v1/chat/completions", k,
                  choisir_modele("nvidia", "https://integrate.api.nvidia.com/v1/models", k, "meta/llama-3.3-70b-instruct")))
    # 10/12 : le modèle de vision NVIDIA écrit en dur a été retiré (HTTP 410) ; les yeux vérifiés par la sonde le remplacent.
    # 09/12 (créateur : « le maximum d'IA gratuites ») : SambaNova (gros modèles, très rapide, clé gratuite d'un an).
    # Cloudflare n'écrit plus (leçon quota-jour-memorise, gelée). Un modèle retiré (404) est mis au repos 24 h tout seul.
    k = _env("SAMBANOVA_API_KEY")
    if k:
        for m in (("Llama-4-Maverick-17B-128E-Instruct",) if vision else ("DeepSeek-V3.1", "Meta-Llama-3.3-70B-Instruct", "gpt-oss-120b")):
            l.append(("sambanova", "https://api.sambanova.ai/v1/chat/completions", k, m))
    k = _env("OPENROUTER_API_KEY")
    if k and vision:      # 08/12 : relais de vision gratuit (Qwen VL, modèle « :free » d'OpenRouter)
        l.append(("openrouter", "https://openrouter.ai/api/v1/chat/completions", k, "qwen/qwen2.5-vl-72b-instruct:free"))
    if k and not vision:
        l.append(("openrouter", "https://openrouter.ai/api/v1/chat/completions", k,
                  choisir_modele("openrouter", "https://openrouter.ai/api/v1/models", k, "deepseek/deepseek-chat-v3-0324:free", gratuit=True)))
    # 07/12 (rédacteur muet : « aucune IA n'a répondu », Story2fou sans vidéo) : en dernier recours, la clé Gemini payante
    # (crédits de l'abonnement Google AI Pro, ~0,2 centime le script) avec Gemini 4 — jamais avant les gratuites.
    k = _env("GEMINI_CLE_PRO")
    if k:
        for m in (GEMINI_PRO, "gemini-3.8-flash"):
            l.append(("geminipro", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", k, m))
    if vision:
        # 10/12 (créateur : « il se l'installe et il n'est plus aveugle ») : les yeux que le bot a trouvés et vérifiés
        # lui-même (vision.sonder, épreuve de 5 images) passent juste après Gemini ; les modèles morts ou aveugles sont
        # retirés ; en tout dernier, le modèle local de la machine (sans clé ni quota) s'il tourne.
        from . import yeux as _v
        try:
            morts = _v.morts()
            l = [f for f in l if f"{f[0]}/{f[3]}" not in morts]
            vus = [f for f in _v.verifies() if f not in l]
            i = next((n for n, f in enumerate(l) if f[0] not in ("tpu", "gemini")), len(l))
            l[i:i] = vus
            loc = _v.locale_si_prete()
            if loc: l.append(loc)
        except Exception as e:
            print("  yeux du bot : état illisible :", str(e)[:80], flush=True)
    # 05/12 (leçon quota-jour-memorise) : Cloudflare n'écrit plus. Un texte de 3 500 mots-jetons sur llama-3.3-70b coûte
    # ~700 neurons, pris sur les 10 000 du jour réservés aux dessins ; les autres IA d'écriture suffisent.
    l = [f for f in l if f[0] not in HORS_SERVICE or os.environ.get("SQUABOT_SONDE")]
    return l


def _sans_images(messages):
    out = []
    for m in messages:
        c = m["content"]
        if isinstance(c, list): c = "\n".join(p.get("text", "") for p in c if p.get("type") == "text")
        out.append({"role": m["role"], "content": c})
    return out


FORTS = ("tpu", "gemini", "geminipro", "github", "sambanova", "groq", "openrouter", "nvidia", "ovh/Qwen3.5-397B-A17B", "kilo/nvidia/nemotron-3-ultra")

# Ménager les IA gratuites (créateur, 02/12 : « évite de surcharger Gemini »), à la manière du Router de LiteLLM
# (github.com/BerriAI/litellm) : écart minimum entre deux appels au même modèle, pause imposée après un refus
# (429/503, durée lue dans la réponse), cache des réponses identiques, petites tâches envoyées aux petits modèles.
ECART = {"tpu": 0, "gemini/gemini-4-hydrogen": 7, "gemini/gemini-3.8-flash": 7, "gemini/gemini-3.7-flash": 7, "gemini/gemini-3.6-flash": 7, "gemini/gemini-3.5-flash": 7, "gemini": 3, "ovh": 31, "groq": 2, "kilo": 4}
DERNIER = {}         # modèle → heure du dernier appel
PAUSE = {}           # modèle → heure jusqu'à laquelle on ne l'appelle plus
ATTENTE_COURTE_S = 150   # repos assez court pour être attendu une fois plutôt que d'abandonner une écriture
JETONS_LONGS = 12000     # place donnée à une réponse coupée par la limite de jetons (modèles qui réfléchissent)
REFUS_SUITE = {}     # modèle → nombre de refus d'affilée (la pause s'allonge à chaque fois)
CACHE = {}           # empreinte de la demande → (texte, modèle)
LEGERS = ("gemini/gemini-3.5-flash-lite", "gemini/gemini-3.1-flash-lite", "gemini/gemma-4-31b-it", "gemini/gemma-4-26b-a4b-it", "groq", "ovh/gpt-oss-120b", "kilo/nvidia/nemotron-3-ultra")


def _attendre(ident):
    ecart = ECART.get(ident, ECART.get(ident.split("/")[0], 2))
    reste = DERNIER.get(ident, 0) + ecart - time.time()
    if 0 < reste <= 40: time.sleep(reste)
    DERNIER[ident] = time.time()


def pause_qui_s_allonge(ident, base, attente=0.0):
    """11/12 (mesuré sur un passage du rédacteur de 82 min : 20 min perdues à attendre des « 503 » de la même IA, qui
    mettait jusqu'à 3 min à refuser et qu'on rappelait 2 min plus tard). Une IA qui refuse plusieurs fois d'affilée est
    laissée de plus en plus longtemps (×2 à chaque refus, 1 h au plus) ; si elle a mis plus de 30 s à refuser, au moins
    15 min dès la première fois. Un succès remet le compteur à zéro."""
    n = REFUS_SUITE[ident] = REFUS_SUITE.get(ident, 0) + 1
    p = base * 2 ** (n - 1)
    if attente > 30: p = max(p, 900 * n)
    return min(p, 3600) if base < 3600 else base


def _pause_refus(ident, code, msg):
    """Durée pendant laquelle un modèle qui a refusé est laissé tranquille."""
    m = re.search(r'retry(?:Delay|-after)?"?\s*[:=]\s*"?(\d+(?:\.\d+)?)s?', msg, re.I) or re.search(r"try again in (\d+(?:\.\d+)?)s", msg)
    if m: return float(m.group(1)) + 2
    if code == 429: return 3600 if re.search(r"per ?day|daily|quota", msg, re.I) else 90
    if code == 503: return 120          # « high demand » : on passe au suivant au lieu d'insister
    return 600


def messages_ont_image(messages):
    return any(isinstance(m.get("content"), list) and any((b or {}).get("type") == "image_url" for b in m["content"]) for m in messages)


def _json_lisible(texte):
    try: extraire_json(texte); return True
    except Exception: return False


def demander(messages, json_attendu=False, temperature=0.8, max_tokens=3500, vision=False, forts_seulement=True, leger=False,
             gros=False, seulement=None, sans=None, _locale_essayee=False, _attente_faite=False):
    """Renvoie (texte, "fournisseur/modèle"). Lève RuntimeError si tous ont échoué.
    leger=True : petite tâche (mots-clés, tri) → petits modèles d'abord, les gros restent libres pour l'écriture."""
    import hashlib
    cle_cache = hashlib.sha1(json.dumps([messages, json_attendu, temperature, vision, leger, sans, seulement, gros, forts_seulement, max_tokens], sort_keys=True, default=str,
                                        ensure_ascii=False).encode()).hexdigest()
    if cle_cache in CACHE: return CACHE[cle_cache]
    erreurs, courts = [], {}
    voient = fournisseurs(vision=True) if vision else []
    liste = (voient + [f for f in fournisseurs(False) if f not in voient]) if vision else fournisseurs(False)
    if vision and messages_ont_image(messages):
        # 10/12 : une question sur une IMAGE n'est jamais posée à une IA qui ne voit pas (elle répondrait au hasard).
        # Si aucune IA distante ne répond, le bot allume ses yeux locaux (vision.demarrer_locale) et réessaie.
        liste = voient
    if leger: liste.sort(key=lambda f: not f"{f[0]}/{f[3]}".startswith(LEGERS))
    # gros=True (05/12, drama : 4 essais sur 5 écrits par flash-lite, histoire incohérente) : les petits modèles en dernier
    if gros: liste.sort(key=lambda f: f"{f[0]}/{f[3]}".startswith(LEGERS))
    for nom, url, cle, modele in liste:
        ident = f"{nom}/{modele}"
        if seulement and not ident.startswith(seulement): continue     # 09/12 : audit réservé à GitHub Models
        if sans and ident.startswith(tuple(sans)): continue            # 10/12 : clé Google réservée à Story2fou
        if forts_seulement and not leger and not ident.startswith(FORTS) and not (vision and (nom, url, cle, modele) in voient): continue      # un texte médiocre vaut moins que pas de texte ; en vision, tout modèle vérifié compte
        if time.time() < PAUSE.get(ident, 0):
            if PAUSE[ident] - time.time() <= ATTENTE_COURTE_S: courts[ident] = PAUSE[ident]
            continue
        if time.time() - ECHECS.get(ident, 0) < 600: continue
        if nom == "geminipro":                # 07/12 : plafonnée aux crédits mensuels de l'abonnement Google
            from . import budget
            if not budget.autorise(cle, vital=True): continue
        _attendre(ident)
        accepte_image = vision and (nom, url, cle, modele) in voient
        corps = {"model": modele, "messages": messages if accepte_image else _sans_images(messages),
                 "temperature": temperature, "max_tokens": max(max_tokens, 2000) if accepte_image else max_tokens}
        if json_attendu and nom in ("groq", "gemini", "geminipro", "openrouter", "ovh", "local"):
            corps["response_format"] = {"type": "json_object"}
        entetes = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "squabot"}
        if cle: entetes["Authorization"] = f"Bearer {cle}"
        if nom == "github":                               # 11/12 : sans ces en-têtes, GitHub Models répondait « OK » et rien d'autre
            entetes.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        req = urllib.request.Request(url, data=json.dumps(corps).encode(), method="POST", headers=entetes)
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=900 if nom == "local" else 90 if leger else 420 if max_tokens > 6000 else 180) as r:
                brut = r.read().decode("utf-8", "replace")
            try: d = json.loads(brut)
            except json.JSONDecodeError: raise RuntimeError(f"réponse illisible ({len(brut)} car.) : {brut[:200]!r}")
            if nom == "geminipro":
                from . import budget
                budget.noter(modele, d.get("usage"))
            msg = (d.get("choices") or [{}])[0].get("message") or {}
            fin = (d.get("choices") or [{}])[0].get("finish_reason")
            texte = msg.get("content") or ""
            if isinstance(texte, list): texte = " ".join(str(x.get("text") or "") for x in texte if isinstance(x, dict))
            if "<think>" in texte: texte = re.sub(r"<think>.*?</think>", "", texte, flags=re.S).strip()
            if not texte.strip() and (accepte_image or json_attendu):
                # 10/12 (créateur : « il est encore aveugle ») : en fabrication, TOUTES les IA de vision distantes rendaient
                # « réponse vide » : ces modèles réfléchissent, et leur réponse arrive dans le champ de réflexion quand les
                # jetons manquent. La sonde le lisait, pas l'appel réel → le bot retombait sur son petit œil local.
                texte = str(msg.get("reasoning_content") or msg.get("reasoning") or "")
            # 12/12 (leçon reponse-tronquee) : le rédacteur demandait 3 500 jetons ; les modèles qui réfléchissent (Nemotron)
            # les épuisaient avant d'écrire → « None » 0 mots ou « JSON illisible (12 460 car.) », et le créneau partait au
            # relais. Une réponse coupée par la limite est redemandée UNE fois au même modèle avec la place d'écrire.
            if fin == "length" and json_attendu and max_tokens < JETONS_LONGS and not _json_lisible(texte):
                print(f"  {ident} : réponse coupée à {max_tokens} jetons → redemandée avec {JETONS_LONGS}", flush=True)
                try: return demander(messages, json_attendu, temperature, JETONS_LONGS, vision, forts_seulement, leger, gros,
                                     seulement=ident, sans=sans, _locale_essayee=True, _attente_faite=True)
                except RuntimeError as e2: raise RuntimeError(f"coupée à {max_tokens} jetons, puis : {str(e2)[:150]}")
            if not texte.strip(): raise RuntimeError("réponse vide")
            if json_attendu:
                try: extraire_json(texte)
                except ValueError: raise RuntimeError(f"JSON illisible ({len(texte)} car.)")
            CACHE[cle_cache] = (texte, ident); REFUS_SUITE.pop(ident, None)
            from .conso import noter; noter("ia:" + ident)
            return texte, ident
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:1500]
            erreurs.append(f"{ident} : HTTP {e.code} {msg[:200]}")
            if e.code in (404, 410):                       # modèle retiré : on ne le redemande plus de la passe
                PAUSE[ident] = time.time() + 86400; _CATALOGUES.pop(nom, None)
            if e.code in (429, 503):
                from .conso import noter; noter("ia:" + ident, refus=True, jour=_pause_refus(ident, e.code, msg) >= 3600)
                PAUSE[ident] = time.time() + pause_qui_s_allonge(ident, _pause_refus(ident, e.code, msg), time.time() - t0)
                print(f"  {ident} saturé (HTTP {e.code}) : laissé au repos {PAUSE[ident] - time.time():.0f} s", flush=True)
                if PAUSE[ident] - time.time() <= ATTENTE_COURTE_S: courts[ident] = PAUSE[ident]
                continue
        except Exception as e:
            erreurs.append(f"{ident} : {str(e)[:200]}")
        ECHECS[ident] = time.time()
        print("  IA indisponible :", erreurs[-1], flush=True)
    # 12/12 (leçon repos-court-attendu) : Qwen (OVH) avait écrit un vrai script, la correction a pris un 429 « repos 90 s »
    # et le bot a abandonné le créneau au relais au lieu d'attendre 90 s. Pour une écriture (JSON, ni légère ni image),
    # si un modèle fort n'est au repos que pour quelques minutes, on attend UNE fois sa fin et on redemande.
    if courts and json_attendu and not leger and not vision and not _attente_faite:
        attente = max(0.0, min(courts.values()) - time.time()) + 2
        print(f"  toutes les IA ont échoué ; {min(courts, key=courts.get)} revient dans {attente:.0f} s : j'attends", flush=True)
        time.sleep(attente)
        for i in courts: PAUSE.pop(i, None)
        return demander(messages, json_attendu, temperature, max_tokens, vision, forts_seulement, leger, gros,
                        seulement=seulement, sans=sans, _locale_essayee=_locale_essayee, _attente_faite=True)
    if vision and not _locale_essayee and messages_ont_image(messages):
        from . import yeux as _v
        loc = _v.demarrer_locale()
        if loc:
            os.environ["SQUABOT_VISION_LOCALE_PRETE"] = loc[3]
            print(f"  aucune IA distante ne voit : yeux locaux allumés ({loc[3]})", flush=True)
            return demander(messages, json_attendu, temperature, max_tokens, vision, forts_seulement, leger, gros, seulement=None,
                            sans=sans, _locale_essayee=True)
    raise RuntimeError("aucune IA n'a répondu : " + " | ".join(erreurs)[:1500])


def extraire_json(texte):
    """Le premier objet JSON d'une réponse (tolère ```json … ``` et du texte autour)."""
    t = texte.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", t, re.S)
    if m: t = m.group(1)
    else:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a: t = t[a:b + 1]
    try:
        return json.loads(t)
    except json.JSONDecodeError as e:
        erreur = e
    # 12/12 (journaux du rédacteur : « JSON illisible (7535 car.) » trois fois par clip, 3 à 5 min perdues) : les modèles
    # qui réfléchissent à voix haute (nemotron, Qwen3.6) mettent des accolades dans leur réflexion puis le JSON à la fin.
    # On garde le plus grand objet JSON valide du texte (le dernier à taille égale).
    dec, meilleur = json.JSONDecoder(), None
    for i in [k for k, ch in enumerate(texte) if ch == "{"][:400]:
        try: obj, fin = dec.raw_decode(texte, i)
        except json.JSONDecodeError: continue
        if isinstance(obj, dict) and obj and (meilleur is None or fin - i >= meilleur[0]): meilleur = (fin - i, obj, i)
    # JSON presque bon (guillemet oublié, \escape, virgule) ou coupé par la limite de jetons : réparé par json_repair
    # (github.com/mangiucugna/json_repair). Une réponse coupée commence à la dernière accolade en début de ligne : si le
    # plus grand objet valide est DEDANS (un moment du découpage), c'est la réponse entière réparée qu'on garde.
    from json_repair import repair_json
    queues = [m.start() for m in re.finditer(r"(?m)^\s*\{", texte)]
    if queues and (meilleur is None or queues[-1] < meilleur[2]):
        r = repair_json(texte[queues[-1]:], return_objects=True)
        if isinstance(r, dict) and r and len(json.dumps(r)) > (meilleur[0] if meilleur else 0): return r
    if meilleur: return meilleur[1]
    for morceau in [t] + [texte[i:] for i in reversed(queues[-3:])]:
        r = repair_json(morceau, return_objects=True)
        if isinstance(r, dict) and len(r) >= 1 and any(v not in ("", None, [], {}) for v in r.values()): return r
    raise erreur


def sonde():
    """Chaque IA de texte reçoit la même petite demande : on voit qui répond vraiment (code, taille, début de réponse).
    11/12 : Groq et GitHub Models, annoncés en renfort, n'avaient jamais répondu une seule fois."""
    corps0 = {"messages": [{"role": "user", "content": 'Réponds uniquement par ce JSON : {"ok": true}'}], "temperature": 0, "max_tokens": 60}
    os.environ["SQUABOT_SONDE"] = "1"
    for nom, url, cle, modele in fournisseurs():
        if nom in ("tpu", "local", "geminipro"): continue
        entetes = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "squabot"}
        if cle: entetes["Authorization"] = f"Bearer {cle}"
        if nom == "github": entetes.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        try:
            req = urllib.request.Request(url, data=json.dumps({**corps0, "model": modele}).encode(), method="POST", headers=entetes)
            with urllib.request.urlopen(req, timeout=60) as r: code, brut = r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e: code, brut = e.code, e.read().decode("utf-8", "replace")
        except Exception as e: code, brut = -1, type(e).__name__
        print(f"  {nom}/{modele} : {code}, {len(brut)} car., {' '.join(brut.split())[:110]!r}", flush=True)
    essais = []
    k = _env("MISTRAL_API_KEY")
    for m in ("mistral-medium-latest", "mistral-small-latest", "open-mistral-nemo", "magistral-medium-latest") if k else ():
        essais.append(("mistral", "https://api.mistral.ai/v1/chat/completions", k, m, {}))
    k = _env("GITHUB_TOKEN")
    if k:
        dep = os.environ.get("GITHUB_REPOSITORY_OWNER", "")
        essais.append(("github-azure", "https://models.inference.ai.azure.com/chat/completions", k, "gpt-4.1", {}))
        essais.append(("github-org", f"https://models.github.ai/orgs/{dep}/inference/chat/completions", k, "openai/gpt-4.1", {}))
        essais.append(("github-sans-ua", "https://models.github.ai/inference/chat/completions", k, "openai/gpt-4.1", {"User-Agent": "curl/8.5.0", "Accept": "application/json"}))
    for nom, url, cle, modele, plus in essais:
        entetes = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "squabot", "Authorization": f"Bearer {cle}", **plus}
        try:
            req = urllib.request.Request(url, data=json.dumps({**corps0, "model": modele}).encode(), method="POST", headers=entetes)
            with urllib.request.urlopen(req, timeout=60) as r: code, brut = r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e: code, brut = e.code, e.read().decode("utf-8", "replace")
        except Exception as e: code, brut = -1, type(e).__name__
        print(f"  essai {nom}/{modele} : {code}, {len(brut)} car., {' '.join(brut.split())[:110]!r}", flush=True)
    for nom in ("groq",): print(f"  catalogue {nom} :", ", ".join(_CATALOGUES.get(nom, [])[:40]), flush=True)
