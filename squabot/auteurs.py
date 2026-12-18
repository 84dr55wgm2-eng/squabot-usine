"""18/12 (leçon auteur-du-clip-trie-a-la-source ; règle du créateur du 17/12 : nos vidéos utilisent les images ORIGINALES
du moment, jamais le montage, le visage, l'écran partagé ou les textes d'un autre créateur) : la veille et la recherche de
clips regardaient CE QUE montre un post, jamais QUI l'a publié. Les pages de reprise (lnstantFoot, Foodienest…) passaient
donc et leurs bandeaux, montages et sous-titres finissaient dans nos Shorts.

Tri par auteur, listes dans le dépôt PRIVÉ (`sources/auteurs.yaml`, jamais en dur ici) :
- `refuses` (pseudos) et `motifs_refuses` (expressions sur le pseudo) : pages de reprise, agrégateurs, comptes de créateurs ;
- `acceptes` : comptes officiels, diffuseurs, ligues, clubs, joueurs ; les comptes suivis par la veille (`sources/x.yaml`,
  `sources/reseaux.yaml`) le sont aussi, sauf s'ils sont refusés (un média suivi pour ses sujets peut être une page de reprise) ;
- tout autre auteur peut être un témoin (spectateur qui filme l'action) : gardé, mais après les officiels.
Ordre : ayant droit bloquant (compte ou événement) > refusé nommément > accepté nommément > motif refusé > suivi > témoin.

18/12 (vidéo bloquée dans le monde entier le 17/12 par le Content ID de la Fédération Française de Tennis) :
`ayants_droit_bloquants` = [{nom, comptes, evenements}] : leurs comptes ET leurs événements (expressions lues dans le texte
du post ou le titre et le script d'une vidéo de clips) sont refusés, même chez un diffuseur accepté."""
import re

import yaml

from . import config

FICHIER = ("sources", "auteurs.yaml")
_CACHE = {}

_URL = re.compile(r"(?:x|twitter)\.com/@?([A-Za-z0-9_]+)/status|tiktok\.com/@([^/?#]+)|instagram\.com/(?!reel/|reels/|p/|tv/|stories/)([^/?#]+)")


def pseudo(x):
    """Pseudo de l'auteur, en minuscules, sans « @ », depuis un post (son adresse d'abord : `compte` peut être un nom
    affiché, « Instant Foot »), une adresse ou un pseudo."""
    if isinstance(x, dict):
        return pseudo(str(x.get("url") or "")) or pseudo(x.get("compte") or x.get("auteur") or "")
    s = str(x or "").strip()
    if "/" in s:
        m = _URL.search(s)
        s = next((g for g in m.groups() if g), "") if m else ""
    return s.lstrip("@").strip().lower()


def _suivis(racine):
    out = set()
    def ajouter(v):
        if isinstance(v, str): out.add(pseudo(v))
        elif isinstance(v, (list, tuple)):
            for e in v: ajouter(e)
        elif isinstance(v, dict):
            for k, e in v.items():
                if k in ("tiktok", "instagram", "x", "comptes") or isinstance(e, (list, dict)): ajouter(e)
    for nom in ("x.yaml", "reseaux.yaml"):
        f = racine / "sources" / nom
        if not f.exists(): continue
        try: d = yaml.safe_load(f.read_text()) or {}
        except Exception: continue
        for k, v in d.items():
            if k != "compte_bot": ajouter(v)
    out.discard("")
    return out


def listes():
    """{acceptes, refuses, motifs, suivis} lus dans le dépôt privé (relus si le fichier change)."""
    racine = config.RACINE
    f = racine.joinpath(*FICHIER)
    cle = (str(racine), f.stat().st_mtime if f.exists() else None)
    if _CACHE.get("cle") == cle: return _CACHE["listes"]
    try: d = (yaml.safe_load(f.read_text()) or {}) if f.exists() else {}
    except Exception as e:
        print(f"  {'/'.join(FICHIER)} illisible ({str(e)[:80]}) : tri par auteur sans liste", flush=True); d = {}
    motifs = []
    for m in d.get("motifs_refuses") or []:
        try: motifs.append(re.compile(str(m), re.I))
        except re.error: print("  un motif d'auteur invalide est ignoré (sources/auteurs.yaml)", flush=True)
    bloquants, evenements = {}, []
    for a in d.get("ayants_droit_bloquants") or []:
        if not isinstance(a, dict): continue
        nom = str(a.get("nom") or "ayant droit")
        for c in a.get("comptes") or []:
            if pseudo(c): bloquants[pseudo(c)] = nom
        for m in a.get("evenements") or []:
            try: evenements.append((re.compile(str(m), re.I), nom))
            except re.error: print("  un événement d'ayant droit invalide est ignoré (sources/auteurs.yaml)", flush=True)
    l = {"bloquants": bloquants, "evenements": evenements,
         "acceptes": {pseudo(p) for p in d.get("acceptes") or []} - {""},
         "refuses": {pseudo(p) for p in d.get("refuses") or []} - {""},
         "motifs": motifs, "suivis": _suivis(racine)}
    _CACHE.update(cle=cle, listes=l)
    return l


def verdict(x):
    """→ ("refuse" | "officiel" | "temoin", raison). `x` : post, adresse ou pseudo."""
    p = pseudo(x)
    l = listes()
    nom = l["bloquants"].get(p) or bloquant_dans(x.get("texte") if isinstance(x, dict) else "")
    if nom: return "refuse", f"source d'un ayant droit qui bloque dans le monde entier ({nom}, Content ID) : droits d'auteur"
    if not p: return "temoin", "auteur inconnu"
    if p in l["refuses"]: return "refuse", f"page de reprise ou compte de créateur (@{p}, liste des refusés)"
    if p in l["acceptes"]: return "officiel", f"@{p} : compte officiel, diffuseur, club ou joueur"
    m = next((r.pattern for r in l["motifs"] if r.search(p)), None)
    if m: return "refuse", f"page de reprise ou compte de créateur (@{p}, motif « {m} »)"
    if p in l["suivis"]: return "officiel", f"@{p} : compte suivi par la veille"
    return "temoin", f"@{p} : auteur inconnu, témoin possible"


def bloquant_dans(texte):
    """Nom de l'ayant droit bloquant dont un événement est cité dans `texte`, ou ""."""
    t = str(texte or "")
    return next((nom for r, nom in listes()["evenements"] if r.search(t)), "") if t else ""


def refus(x):
    """Raison de refuser le clip à cause de son auteur, ou ""."""
    v, r = verdict(x)
    return r if v == "refuse" else ""


def rang(x):
    """0 pour un officiel, 1 pour un témoin (tri : l'image originale du diffuseur passe avant celle d'un spectateur)."""
    return 0 if verdict(x)[0] == "officiel" else 1


def filtrer(posts, ecart=None, quoi="clips"):
    """Les posts dont l'auteur n'est pas refusé. `ecart` (dict) compte les refusés sous « auteur refusé »."""
    garde, refuses = [], []
    for p in posts:
        r = refus(p)
        if r: refuses.append(pseudo(p))
        else: garde.append(p)
    if refuses:
        if ecart is not None: ecart["auteur refusé"] = ecart.get("auteur refusé", 0) + len(refuses)
        # le journal d'atelier est public : le nombre seulement, jamais les pseudos de la liste privée
        print(f"    {quoi} : {len(refuses)} écarté(s) par l'auteur (page de reprise ou créateur)", flush=True)
    return garde


def clips_refuses(v):
    """Adresses de clips d'une vidéo (plans, puis sources) dont l'auteur est refusé → [(adresse, raison)]."""
    urls = [str((w or {}).get("x") or "") for p in v.get("plans") or [] for w in (p.get("visuels") or [])]
    urls += [str(s) for s in v.get("sources") or [] if isinstance(s, str)]
    out, vus = [], set()
    nom = bloquant_dans(f"{v.get('titre') or ''}\n{v.get('script') or ''}")
    clips = [u for u in urls if _URL.search(u)]
    if nom and clips:          # une vidéo de clips sur l'événement d'un ayant droit bloquant : ses images officielles
        out.append((clips[0], f"source d'un ayant droit qui bloque dans le monde entier ({nom}, Content ID) : droits d'auteur"))
        vus.add(clips[0])
    for u in urls:
        if not u or u in vus or not _URL.search(u): continue
        vus.add(u)
        r = refus(u)
        if r: out.append((u, r))
    return out
