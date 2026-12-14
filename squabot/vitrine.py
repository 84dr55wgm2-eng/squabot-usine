"""Vitrine des chaînes YouTube : bannière, description, mots-clés de chaîne et tags des vidéos.

14/12 (créateur : « photo de profil, bannière, description, tags… je te laisse faire » ; « aucune mention de Squabot ni du
fait qu'une IA tourne : chaque chaîne doit bâtir sa commu »). Les textes et les images vivent dans le dépôt privé
(organisation/vitrine/chaines.yaml et rendus/) ; ce module ne contient aucun nom de chaîne.
La photo de profil et le nom ne se changent pas par l'API YouTube : le créateur les pose à la main.
Usage : python -m squabot.vitrine appliquer <compte>   (bannière + description + mots-clés)
"""
import json, re, sys, unicodedata, urllib.request

import yaml

from . import config

INTERDITS = re.compile(r"\b(ia|i\.a\.|intelligence artificielle|bot|robot|squabot|automatis\w*|g[ée]n[ée]r[ée]e? par)\b", re.I)


def fiche(cid):
    f = config.RACINE / "organisation" / "vitrine" / "chaines.yaml"
    try: return (yaml.safe_load(f.read_text()) or {}).get(cid) or {}
    except Exception: return {}


def interdit(texte):
    """Vrai si le texte trahit l'outil (IA, bot, Squabot…) : jamais sur une chaîne."""
    return bool(INTERDITS.search(texte or ""))


def mots_cles(liste, limite=500):
    """Mots-clés de chaîne au format YouTube : séparés par des espaces, mots composés entre guillemets."""
    out = ""
    for m in liste:
        m = m.strip().replace('"', "")
        if not m: continue
        x = f'"{m}"' if " " in m else m
        if len(out) + len(x) + 1 > limite: break
        out = f"{out} {x}".strip()
    return out


def _plat(t):
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()


def tags_video(v, limite=450):
    """Tags d'une vidéo : ceux du sujet (écrits par le rédacteur) d'abord, puis les tags de la chaîne dont tous les mots sont dans le
    sujet (règle de Chat : pas de « NBA » sur une vidéo de F1), puis les tags toujours valables. Sans doublon, ≤ limite."""
    f = fiche(v.get("compte"))
    texte = _plat(" ".join([v.get("titre") or "", v.get("description") or "", str(v.get("script") or "")]
                           + [str(t) for t in v.get("tags") or []] + [str(t) for t in v.get("mots_cles") or []]))
    mots = set(re.findall(r"[a-z0-9]+", texte))
    lies = [t for t in f.get("tags_base") or []
            if all(m in mots for m in re.findall(r"[a-z0-9]+", _plat(t)) if len(m) >= 2 and m not in {"de", "la", "le", "des", "du"})]
    out, vus = [], set()
    for t in list(v.get("tags") or []) + lies + list(f.get("tags_toujours") or []):
        t = str(t).strip().replace('"', "").replace(",", " ")
        if not t or t.lower() in vus or interdit(t): continue
        if len(",".join(out + [t])) > limite: break
        out.append(t); vus.add(t.lower())
    return out


def _appel(url, jeton, corps=None, methode="GET", type_contenu="application/json"):
    req = urllib.request.Request(url, data=corps, method=methode,
                                 headers={"Authorization": f"Bearer {jeton}", **({"Content-Type": type_contenu} if corps is not None else {})})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def appliquer(cid):
    """Pose la bannière, la description et les mots-clés de la chaîne. Renvoie un compte rendu court (journal public :
    rien de privé n'y est écrit, la description est de toute façon publique sur YouTube)."""
    from .publier import _jeton
    f = fiche(cid)
    if not f: return f"{cid} : pas de fiche vitrine"
    if interdit(f.get("description")): return f"{cid} : description refusée (mention de l'outil)"
    jeton = _jeton(cid)
    image = (config.RACINE / f["banniere"]).read_bytes()
    url = _appel("https://www.googleapis.com/upload/youtube/v3/channelBanners/insert?uploadType=media", jeton,
                 image, "POST", "image/png")["url"]
    ch = _appel("https://www.googleapis.com/youtube/v3/channels?part=brandingSettings&mine=true", jeton)["items"][0]
    b = ch.get("brandingSettings") or {}
    b.setdefault("channel", {})
    b["channel"]["description"] = f["description"]
    b["channel"]["keywords"] = mots_cles(f["mots_cles"])
    b["channel"]["defaultLanguage"] = "fr"
    b["channel"]["country"] = b["channel"].get("country") or "FR"
    b.setdefault("image", {})["bannerExternalUrl"] = url
    _appel("https://www.googleapis.com/youtube/v3/channels?part=brandingSettings", jeton,
           json.dumps({"id": ch["id"], "brandingSettings": b}).encode(), "PUT")
    return f"{cid} : bannière, description ({len(f['description'])} car.) et {len(f['mots_cles'])} mots-clés posés"


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "appliquer":
        ok = True
        for c in sys.argv[2:]:
            try: print(appliquer(c), flush=True)
            except Exception as e:
                ok = False; print(f"{c} : échec ({type(e).__name__} {getattr(e, 'code', '')})", flush=True)
        sys.exit(0 if ok else 1)
    print(__doc__)
