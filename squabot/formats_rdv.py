"""Formats « rendez-vous » par chaîne (créateur, 12/12 : « comme les gros youtubeurs, plusieurs formats, chacun avec sa DA
cohérente avec celle de la chaîne », adaptés aux périodes de compétition).

Le thème déclare ses formats (données privées, jamais en dur ici) :

    formats:
      - id: but-du-jour
        nom: Le but du jour
        consigne: un seul but, raconté du contrôle à la célébration, chiffre fort à la fin
        modes: [clip]            # facultatif : actu, clip
        jours: [0, 1, 2, 3, 4]   # facultatif : 0 = lundi
        mots: [ligue des champions, coupe du monde]   # facultatif : seulement si le sujet en parle

Pour chaque créneau, le rédacteur prend le format permis le moins utilisé ces 7 derniers jours sur la chaîne :
la consigne part au script, le nom devient l'étiquette à l'écran.
"""
import datetime as dt
import unicodedata


def _n(t):
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()


def permis(theme, creneau, mode=None, sujet=""):
    try: jour = dt.date.fromisoformat(str(creneau)[:10]).weekday()
    except ValueError: jour = None
    out = []
    for f in (theme or {}).get("formats") or []:
        if not isinstance(f, dict) or not f.get("id") or not f.get("consigne"): continue
        if f.get("modes") and mode and mode not in f["modes"]: continue
        if f.get("jours") and jour is not None and jour not in f["jours"]: continue
        if f.get("mots") and not any(_n(m) in _n(sujet) for m in f["mots"]): continue
        out.append(f)
    return out


def choisir(cid, theme, creneau, vids, mode=None, sujet=""):
    fs = permis(theme, creneau, mode, sujet)
    if not fs: return None
    try: debut = (dt.date.fromisoformat(str(creneau)[:10]) - dt.timedelta(days=7)).isoformat()
    except ValueError: debut = ""
    compte = {f["id"]: 0 for f in fs}
    for v in vids or []:
        if v.get("compte") == cid and v.get("format_rdv") in compte and str(v.get("date_prevue") or "")[:10] >= debut:
            compte[v["format_rdv"]] += 1
    # à égalité, un format lié à l'actualité (mots) passe devant : c'est le rendez-vous de la période
    return min(fs, key=lambda f: (compte[f["id"]], 0 if f.get("mots") else 1, fs.index(f)))


def consigne(f):
    return (f"FORMAT DE CE CRÉNEAU : « {f.get('nom') or f['id']} » (rendez-vous régulier de la chaîne). "
            f"{f['consigne']}. Le titre peut reprendre le nom du format.")


def marquer(v, f):
    if f:
        v["format_rdv"] = f["id"]
        v["format_nom"] = f.get("nom") or f["id"]
    return v
