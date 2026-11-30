"""IA de texte (et d'image) gratuites, plusieurs fournisseurs en relais : si l'un refuse (quota, panne), on passe au suivant.

Ordre : Gemini (clé GEMINI_API_KEY, gratuite) → OVHcloud et Kilo (gratuits, sans clé ni compte)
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


def fournisseurs(vision=False):
    """Liste (nom, url, clé, modèle) dans l'ordre d'essai. Les modèles « vision » acceptent une image."""
    l = []
    g = _env("GEMINI_API_KEY", "GOOGLE_API_KEY")
    if g:
        for m in ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemma-4-31b-it"):   # Flash : ~20 requêtes/jour gratuites, Lite et Gemma : bien plus
            l.append(("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", g, m))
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
        l.append(("groq", "https://api.groq.com/openai/v1/chat/completions", k, "llama-3.3-70b-versatile"))
    k = _env("NVIDIA_API_KEY")
    if k and not vision:
        l.append(("nvidia", "https://integrate.api.nvidia.com/v1/chat/completions", k, "meta/llama-3.3-70b-instruct"))
    k = _env("OPENROUTER_API_KEY")
    if k and not vision:
        l.append(("openrouter", "https://openrouter.ai/api/v1/chat/completions", k, "deepseek/deepseek-chat-v3-0324:free"))
    cf, compte = _env("CLOUDFLARE_API_TOKEN"), _env("CLOUDFLARE_ACCOUNT_ID")
    m = re.search(r"Bearer\s+([A-Za-z0-9_.\-]+)", cf)
    if m: cf = m.group(1)
    if cf and compte and not vision:
        l.append(("cloudflare", f"https://api.cloudflare.com/client/v4/accounts/{compte}/ai/v1/chat/completions", cf,
                  "@cf/meta/llama-3.3-70b-instruct-fp8-fast"))
    return l


def _sans_images(messages):
    out = []
    for m in messages:
        c = m["content"]
        if isinstance(c, list): c = "\n".join(p.get("text", "") for p in c if p.get("type") == "text")
        out.append({"role": m["role"], "content": c})
    return out


FORTS = ("gemini", "groq", "openrouter", "nvidia", "ovh/Qwen3.5-397B-A17B", "kilo/nvidia/nemotron-3-ultra")


def demander(messages, json_attendu=False, temperature=0.8, max_tokens=3500, vision=False, forts_seulement=True):
    """Renvoie (texte, "fournisseur/modèle"). Lève RuntimeError si tous ont échoué."""
    erreurs = []
    liste = fournisseurs(vision=vision) + ([] if not vision else [f for f in fournisseurs(False) if f not in fournisseurs(True)])
    for nom, url, cle, modele in liste:
        ident = f"{nom}/{modele}"
        if forts_seulement and not ident.startswith(FORTS): continue      # un texte médiocre vaut moins que pas de texte
        if time.time() - ECHECS.get(ident, 0) < 600: continue
        accepte_image = vision and f"{nom}/{modele}" in {f"{a}/{d}" for a, _, _, d in fournisseurs(True)}
        corps = {"model": modele, "messages": messages if accepte_image else _sans_images(messages),
                 "temperature": temperature, "max_tokens": max_tokens}
        if json_attendu and nom in ("groq", "gemini", "openrouter", "ovh"):
            corps["response_format"] = {"type": "json_object"}
        entetes = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "squabot"}
        if cle: entetes["Authorization"] = f"Bearer {cle}"
        req = urllib.request.Request(url, data=json.dumps(corps).encode(), method="POST", headers=entetes)
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                brut = r.read().decode("utf-8", "replace")
            try: d = json.loads(brut)
            except json.JSONDecodeError: raise RuntimeError(f"réponse illisible ({len(brut)} car.) : {brut[:200]!r}")
            texte = (d.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            if not texte.strip(): raise RuntimeError("réponse vide")
            return texte, ident
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:200]
            erreurs.append(f"{ident} : HTTP {e.code} {msg}")
        except Exception as e:
            erreurs.append(f"{ident} : {str(e)[:200]}")
        ECHECS[ident] = time.time()
        print("  IA indisponible :", erreurs[-1], flush=True)
    raise RuntimeError("aucune IA n'a répondu : " + " | ".join(erreurs)[:1500])


def extraire_json(texte):
    """Le premier objet JSON d'une réponse (tolère ```json … ``` et du texte autour)."""
    t = texte.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", t, re.S)
    if m: t = m.group(1)
    else:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a: t = t[a:b + 1]
    return json.loads(t)
