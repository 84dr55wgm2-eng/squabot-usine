"""Calendrier des matchs (11/12, créateur : « on connaît déjà les horaires des matchs qui nous intéressent »).

Au lieu d'attendre qu'un moment explose par hasard, le bot sait QUAND regarder : il lit le calendrier (base libre
openfootball, domaine public : Ligue 1, Premier League, Liga, Serie A, Bundesliga ; plus `sources/matchs.yaml` pour ce
qu'elle n'a pas : coupes d'Europe, sélections), note chaque affiche, et ne suit que les 3 meilleures du jour.

Pendant un match suivi :
- la veille 𝕏 lit D'ABORD les comptes qui postent des clips de foot (même nombre de lectures qu'avant : on ne lit pas
  plus, on lit mieux, pour ménager le compte) ;
- l'express regarde les posts qui citent une des deux équipes, postés après le coup d'envoi :
  avant la fin du match, seule une action énorme part tout de suite (seuil fort) ; après le coup de sifflet final et
  pendant 2 h, le meilleur moment du match suffit avec un seuil bas (« ce match mérite-t-il une vidéo ? ») ;
- un match = une vidéo, sauf deuxième moment vraiment hors norme.
Sans match qui vaille : rien ne change, le créneau sert à une autre vidéo.
"""
import datetime as dt, json, re, unicodedata, urllib.request
from zoneinfo import ZoneInfo
from . import config

PARIS = ZoneInfo("Europe/Paris")
LIGUES = {"fr.1": ("Ligue 1", "Europe/Paris", 1.0), "en.1": ("Premier League", "Europe/London", 0.9),
          "es.1": ("Liga", "Europe/Madrid", 0.9), "it.1": ("Serie A", "Europe/Rome", 0.7), "de.1": ("Bundesliga", "Europe/Berlin", 0.7)}
SOURCE = "https://raw.githubusercontent.com/openfootball/football.json/master/{saison}/{ligue}.json"
DUREE_MATCH = 115                # minutes du coup d'envoi au coup de sifflet final (mi-temps et arrêts de jeu compris)
MI_TEMPS = (47, 64)              # minutes après le coup d'envoi
APRES = 120                      # on juge encore le match 2 h après la fin
SUIVIS_PAR_JOUR, NOTE_MINI = 3, 4.5
SEUIL_FORT, SEUIL_FIN, SEUIL_DEUXIEME = 1500, 500, 4500

# Ce que notre audience (France, 18-34 ans) regarde : poids de départ, corrigé par nos propres vues (voir `poids_appris`).
GROS = {"paris saint germain": 5, "marseille": 4.5, "real madrid": 5, "barcelona": 5, "manchester city": 3.5, "arsenal": 3.5,
        "liverpool": 3.5, "manchester united": 3.5, "chelsea": 3, "bayern": 3.5, "juventus": 2.5, "inter": 2.5, "milan": 2.5,
        "lyon": 3, "monaco": 2.5, "lens": 2, "lille": 2, "atletico": 2.5, "tottenham": 2, "dortmund": 2.5, "napoli": 2,
        "nice": 1.5, "rennes": 1.5, "paris fc": 2, "saint etienne": 2, "newcastle": 1.5, "aston villa": 1.5}
ALIAS = {"paris saint germain": ["psg", "paris sg", "paris saint-germain"], "marseille": ["om", "marseille"],
         "real madrid": ["real madrid", "real", "madrid"], "barcelona": ["barça", "barca", "barcelone", "barcelona"],
         "manchester city": ["manchester city", "man city", "city"], "manchester united": ["manchester united", "man united", "mufc"],
         "bayern": ["bayern"], "juventus": ["juventus", "juve"], "inter": ["inter milan", "inter"], "milan": ["ac milan", "milan"],
         "lyon": ["lyon", "ol"], "atletico": ["atlético", "atletico"], "tottenham": ["tottenham", "spurs"],
         "dortmund": ["dortmund", "bvb"], "napoli": ["naples", "napoli"], "saint etienne": ["saint-étienne", "asse"],
         "paris fc": ["paris fc", "pfc"]}
JURIDIQUE = re.compile(r"\b(fc|cf|afc|ac|as|sc|ssc|rc|rcd|ogc|sco|es|ud|ca|cd|sv|vfb|vfl|tsg|bsc|1901|1899|1909|29|04|05|club|de|olympique|stade|racing)\b")
DERBYS = [{"paris saint germain", "marseille"}, {"real madrid", "barcelona"}, {"manchester city", "manchester united"},
          {"arsenal", "tottenham"}, {"inter", "milan"}, {"lyon", "saint etienne"}, {"liverpool", "manchester united"},
          {"paris saint germain", "paris fc"}, {"real madrid", "atletico"}, {"bayern", "dortmund"}]


def _plat(s):
    s = unicodedata.normalize("NFD", str(s).lower()); s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s)).strip()


def club(nom):
    """Nom d'équipe de la base → clé courte (« Paris Saint-Germain FC » → « paris saint germain »)."""
    p = _plat(nom)
    if "espanyol" in p: return "espanyol"                          # « Espanyol de Barcelona » n'est pas le Barça
    for motif, k in (("lyonnais", "lyon"), ("internazionale", "inter"), ("stade rennais", "rennes"), ("borussia dortmund", "dortmund")):
        if motif in p: return k
    for k in sorted(GROS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(k)}\b", p): return k
    return JURIDIQUE.sub(" ", p).strip() or p


def noms(cle):
    """Les façons dont on écrit cette équipe dans un post (pour reconnaître les clips du match)."""
    return [_plat(a) for a in ALIAS.get(cle, [cle])] + ([cle] if cle not in ALIAS else [])


def saison(jour):
    a = jour.year if jour.month >= 7 else jour.year - 1
    return f"{a}-{str(a + 1)[2:]}"


def _dossier(): return config.RACINE / "data" / "calendrier"


def rafraichir(jour=None):
    """Télécharge les calendriers (une fois par jour suffit). → nombre de ligues à jour."""
    jour = jour or dt.date.today(); d = _dossier(); d.mkdir(parents=True, exist_ok=True); n = 0
    for lg in LIGUES:
        try:
            brut = urllib.request.urlopen(SOURCE.format(saison=saison(jour), ligue=lg), timeout=30).read()
            json.loads(brut); (d / f"{lg}.json").write_bytes(brut); n += 1
        except Exception as e: print(f"  calendrier {lg} : {str(e)[:80]}", flush=True)
    return n


def rafraichir_si_vieux(heures=12):
    import time
    f = _dossier() / "fr.1.json"
    if f.exists() and time.time() - f.stat().st_mtime < heures * 3600 and (_dossier() / "maj.txt").exists(): return 0
    n = rafraichir()
    if n: (_dossier() / "maj.txt").write_text(dt.datetime.now(PARIS).isoformat(timespec="minutes"))
    return n


def poids_appris():
    """Nos propres vues corrigent les poids : une équipe dont nos vidéos dépassent la médiane de la chaîne monte (jusqu'à
    +1,5), une équipe qui fait moins que la médiane descend (jusqu'à −1). Sans assez de vidéos (3 par équipe) : rien."""
    try: pal = json.loads((config.RACINE / "data" / "analyse" / "palmares.json").read_text())
    except Exception: return {}
    vids = []
    for ch in pal.values() if isinstance(pal, dict) else []:
        for v in (ch.get("videos") if isinstance(ch, dict) else ch) or []:
            if isinstance(v, dict) and isinstance(v.get("vues"), (int, float)) and v.get("titre"): vids.append((_plat(v["titre"]), v["vues"]))
    if len(vids) < 10: return {}
    med = sorted(x[1] for x in vids)[len(vids) // 2] or 1
    out = {}
    for k in GROS:
        l = [vu for t, vu in vids if any(re.search(rf"\b{re.escape(a)}\b", t) for a in noms(k))]
        if len(l) >= 3:
            r = sorted(l)[len(l) // 2] / med
            out[k] = max(-1.0, min(1.5, (r - 1) * 1.0))
    return out


def note(a, b, ligue="fr.1", appris=None):
    """Note d'une affiche : poids des deux équipes, bonus de derby, poids du championnat."""
    appris = appris or {}
    pa, pb = GROS.get(a, 0.5) + appris.get(a, 0), GROS.get(b, 0.5) + appris.get(b, 0)
    n = (max(pa, pb) + 0.6 * min(pa, pb)) * LIGUES.get(ligue, ("", "", 0.8))[2]
    if {a, b} in DERBYS: n += 2.5
    return round(n, 2)


def matchs(jour=None, appris=None):
    """Les matchs d'un jour (date de Paris), les mieux notés d'abord. `debut` : heure de Paris, ou None si inconnue."""
    jour = jour or dt.datetime.now(PARIS).date(); appris = poids_appris() if appris is None else appris; out = []
    for lg, (nom, fuseau, _) in LIGUES.items():
        f = _dossier() / f"{lg}.json"
        if not f.exists(): continue
        try: ms = json.loads(f.read_text()).get("matches", [])
        except Exception: continue
        for m in ms:
            if not (str(jour - dt.timedelta(days=1)) <= str(m.get("date")) <= str(jour + dt.timedelta(days=1))): continue
            debut = None
            if m.get("time"):
                try: debut = dt.datetime.fromisoformat(f"{m['date']}T{m['time']}").replace(tzinfo=ZoneInfo(fuseau)).astimezone(PARIS)
                except ValueError: debut = None
            if (debut.date() if debut else dt.date.fromisoformat(m["date"])) != jour: continue
            a, b = club(m["team1"]), club(m["team2"])
            out.append({"id": f"{m['date']}-{a}-{b}".replace(" ", "-"), "ligue": nom, "a": a, "b": b, "noms": (m["team1"], m["team2"]),
                        "debut": debut, "note": note(a, b, lg, appris), "fini": bool((m.get("score") or {}).get("ft"))})
    f = config.RACINE / "sources" / "matchs.yaml"                 # ajouts à la main : coupes d'Europe, sélections
    if f.exists():
        import yaml
        for m in yaml.safe_load(f.read_text()) or []:
            try: debut = dt.datetime.fromisoformat(str(m["debut"])).replace(tzinfo=PARIS)
            except Exception: continue
            if debut.date() != jour: continue
            a, b = club(m["a"]), club(m["b"])
            out.append({"id": f"{jour}-{a}-{b}".replace(" ", "-"), "ligue": m.get("ligue", "Coupe"), "a": a, "b": b, "noms": (m["a"], m["b"]),
                        "debut": debut, "note": float(m.get("note") or note(a, b, "fr.1", appris) + 1.5), "fini": False})
    return sorted(out, key=lambda m: -m["note"])


def phase(m, maintenant):
    """Où en est le match : « avant », « premiere », « mi-temps », « seconde », « fini » (jusqu'à 2 h après), « loin ».
    Heure inconnue : « jour » de 13 h à 23 h 30 (on ne sait pas où on en est, on applique le seuil fort)."""
    if not m.get("debut"):
        return "jour" if dt.time(13, 0) <= maintenant.timetz().replace(tzinfo=None) <= dt.time(23, 30) else "loin"
    t = (maintenant - m["debut"]).total_seconds() / 60
    if t < -30 or t > DUREE_MATCH + APRES: return "loin"
    if t < 0: return "avant"
    if t < MI_TEMPS[0]: return "premiere"
    if t < MI_TEMPS[1]: return "mi-temps"
    if t < DUREE_MATCH: return "seconde"
    return "fini"


def suivis(maintenant=None):
    """Les matchs du jour qu'on suit (3 au plus, note ≥ 4,5) avec leur phase ; ceux qui sont « loin » sont retirés."""
    maintenant = maintenant or dt.datetime.now(PARIS)
    out = []
    for m in [x for x in matchs(maintenant.date()) if x["note"] >= NOTE_MINI][:SUIVIS_PAR_JOUR]:
        p = phase(m, maintenant)
        if p != "loin": out.append({**m, "phase": p})
    return out


def du_match(post, m):
    """Ce post parle-t-il de ce match ? Il cite une des deux équipes, et il a été posté après le coup d'envoi."""
    t = " " + _plat(post.get("texte") or "") + " "
    if not any(f" {a} " in t for k in (m["a"], m["b"]) for a in noms(k)): return False
    if m.get("debut") and post.get("date"):
        try:
            quand = dt.datetime.fromisoformat(str(post["date"]).replace("Z", "+00:00"))
            if quand.tzinfo is None: quand = quand.replace(tzinfo=dt.timezone.utc)
            if quand < m["debut"] - dt.timedelta(minutes=5): return False
        except ValueError: pass
    return True


def moments(posts, vids=(), maintenant=None):
    """Les moments de match à traiter maintenant : → liste de (post, match), le plus fort d'abord.
    Pendant le match : buzz ≥ 1500 seulement. Après (2 h) : buzz ≥ 500. Un match déjà traité aujourd'hui (vidéo portant
    `match`) n'est repris que pour un moment hors norme (buzz ≥ 4500)."""
    maintenant = maintenant or dt.datetime.now(PARIS)
    faits = {v.get("match") for v in vids if v.get("match")}
    out = []
    for m in suivis(maintenant):
        if m["phase"] == "avant": continue
        seuil = SEUIL_FIN if m["phase"] == "fini" else SEUIL_FORT
        if m["id"] in faits: seuil = SEUIL_DEUXIEME
        for p in posts:
            if p.get("buzz", 0) >= seuil and du_match(p, m): out.append((p, m))
    return sorted(out, key=lambda x: -x[0].get("buzz", 0))


def en_cours(maintenant=None):
    """Un match suivi est-il en train de se jouer ou vient-il de finir ? (la veille lit alors d'abord les comptes de foot)"""
    return [m for m in suivis(maintenant) if m["phase"] != "avant"]


def programme(maintenant=None):
    """Texte court du jour, pour les journaux et le rédacteur."""
    maintenant = maintenant or dt.datetime.now(PARIS)
    l = [f"{m['noms'][0]} – {m['noms'][1]} ({m['ligue']}, {m['debut'].strftime('%H:%M') if m['debut'] else 'heure inconnue'}, note {m['note']})"
         for m in matchs(maintenant.date()) if m["note"] >= NOTE_MINI][:SUIVIS_PAR_JOUR]
    return l
