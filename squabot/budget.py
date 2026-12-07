"""07/12 (créateur : « avec mes 2 abonnements mensuels j'ai rien à payer en plus ») : la clé Gemini payante ne doit jamais
dépasser les crédits mensuels de l'abonnement Google AI Pro (14,25 $ CA ≈ 10 $ US). Chaque appel payant est compté
(jetons réels renvoyés par Google × prix prudent) dans la consommation du jour ; passé le plafond du mois, la clé payante
n'est plus utilisée (repli sur les gratuites) jusqu'au 1er du mois suivant.

Prix volontairement surestimés (US$ par million de jetons, entrée / sortie ; Lyria : par morceau) pour rester sous le
crédit réel. Plafond : BUDGET_PRO_USD (9 $ par défaut, marge sous les 10 $)."""
import datetime, json, os, urllib.error, urllib.request

from . import conso

PLAFOND = float(os.environ.get("BUDGET_PRO_USD", "9"))
PAYANT_NON_VITAL = os.environ.get("SQUABOT_PAYANT_NON_VITAL") == "1"   # 07/12 : coupé par défaut
PRIX = {"gemini-4-carbon": (4, 24), "gemini-4-neon": (2.5, 15), "gemini-4-argon": (5, 30), "gemini-4-hydrogen": (0.6, 4),
        "gemini-3.8-flash": (0.6, 4), "tts": (1, 25), "lyria": 0.08, "defaut": (5, 30)}


def est_pro(cle):
    return bool(cle) and cle == (os.environ.get("GEMINI_CLE_PRO") or "").strip()


def cout(modele, usage):
    """usage : usageMetadata (natif) ou usage (OpenAI). → US$."""
    if modele.startswith("lyria"): return PRIX["lyria"]
    p = PRIX["tts"] if "tts" in modele else PRIX.get(modele, PRIX["defaut"])
    u = usage or {}
    e = u.get("promptTokenCount", u.get("prompt_tokens", 0)) or 0
    s = (u.get("candidatesTokenCount", u.get("completion_tokens", 0)) or 0) + (u.get("thoughtsTokenCount", 0) or 0)
    if not u: e, s = 20000, 2000                      # réponse sans compte de jetons : on compte large
    return e / 1e6 * p[0] + s / 1e6 * p[1]


def noter(modele, usage):
    conso.evenement("pro:" + modele, round(cout(modele, usage) * 1e6))     # en micro-dollars


def depense_du_mois(racine=None, maintenant=None):
    """US$ dépensés ce mois-ci sur la clé payante (tous les ateliers + ce processus)."""
    from . import config
    racine = racine or config.RACINE
    mois = (maintenant or datetime.datetime.now(conso.PARIS)).strftime("%Y-%m")
    total = 0
    for f in (racine / "data" / "analyse" / "conso").glob(f"{mois}-*/*.json"):
        try: d = json.loads(f.read_text())
        except Exception: continue
        total += sum(v.get("ok", 0) for k, v in d.items() if k.startswith("pro:"))
    total += sum(v.get("ok", 0) for k, v in conso._C.items() if k.startswith("pro:"))
    return total / 1e6


def rythme(maintenant=None):
    """Dépense permise à ce jour du mois (étalée : le monteur du 7 ne doit pas manger la voix du 25)."""
    import calendar
    m = maintenant or datetime.datetime.now(conso.PARIS)
    return PLAFOND * m.day / calendar.monthrange(m.year, m.month)[1] + 0.5


def autorise(cle, vital=False):
    """False si la clé est la payante et que : le plafond du mois est atteint (tout) ou la dépense est en avance sur le
    rythme du mois (sauf usage vital : voix, écriture de secours, qui gardent jusqu'au plafond)."""
    if not est_pro(cle): return True
    try:
        d = depense_du_mois()
        # 07/12 (créateur : « Gemini Pro ne m'aide pas », il analyse lui-même les vidéos) : la clé payante ne sert plus
        # qu'aux usages vitaux (voix, écriture de secours) ; regarder, réaliser, musique = clé gratuite seulement.
        ok = d < PLAFOND and (vital or (PAYANT_NON_VITAL and d < rythme()))
    except Exception: ok = True
    if not ok: conso.noter("pro:plafond", refus=True, jour=True)
    return ok


class PlafondAtteint(RuntimeError):
    pass


def gemini(cle, modele, corps, timeout=300, vital=False):
    """generateContent natif, compté si la clé est payante ; lève PlafondAtteint passé le plafond (ou le rythme) du mois."""
    if not autorise(cle, vital):     # non vital : souvent juste en avance sur le rythme du mois (budget étalé)
        raise PlafondAtteint(f"clé payante en pause : plafond ({PLAFOND} $) ou rythme du mois dépassé")
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                                 data=json.dumps(corps).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": cle})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        # modèle qui ne connaît pas les niveaux de réflexion : même demande sans eux
        if e.code == 400 and (corps.get("generationConfig") or {}).get("thinkingConfig"):
            c2 = json.loads(json.dumps(corps)); c2["generationConfig"].pop("thinkingConfig")
            return gemini(cle, modele, c2, timeout, vital)
        raise
    if est_pro(cle): noter(modele, d.get("usageMetadata"))
    return d
