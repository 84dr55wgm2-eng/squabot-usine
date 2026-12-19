"""18/12 (leçon auteur-du-clip-trie-a-la-source ; règle du créateur du 17/12 : nos vidéos utilisent les images ORIGINALES
du moment, jamais le montage, le visage, l'écran partagé ou les textes d'un autre créateur) : la veille et la recherche de
clips regardaient CE QUE montre un post, jamais QUI l'a publié. Les pages de reprise (lnstantFoot, Foodienest…) passaient
donc et leurs bandeaux, montages et sous-titres finissaient dans nos Shorts.

Tri par auteur, listes dans le dépôt PRIVÉ (`sources/auteurs.yaml`, jamais en dur ici) :
- `refuses` (pseudos) et `motifs_refuses` (expressions sur le pseudo) : pages de reprise, agrégateurs, comptes de créateurs ;
- `acceptes` : comptes officiels, diffuseurs, ligues, clubs, joueurs, nommés un par un ;
- `motifs_alerte` : expressions trop larges pour refuser (« daily » attrape TheDailyShow) : le clip passe après les témoins ;
- tout autre auteur peut être un témoin (spectateur qui filme l'action) : gardé, mais après les officiels.
18/12 (contre-avis de Dot, PR n° 2 AUTEURS-1812@1) : être suivi par la veille ne prouve aucun droit, un compte suivi n'est
plus « officiel » ; les motifs larges alertent sans refuser.
Ordre : ayant droit bloquant (compte ou événement) > refusé nommément > accepté nommément > motif refusé > motif
d'alerte > témoin.

18/12 (vidéo bloquée dans le monde entier le 17/12 par le Content ID de la Fédération Française de Tennis) :
`ayants_droit_bloquants` = [{nom, comptes, evenements}] : leurs comptes ET leurs événements (expressions lues dans le texte
du post ou le titre et le script d'une vidéo de clips) sont refusés, même chez un diffuseur accepté."""
import re, unicodedata

import yaml

from . import config

FICHIER = ("sources", "auteurs.yaml")
_CACHE = {}

# 18/12 (Claude Chef) : une adresse Reddit ne nomme pas l'auteur du clip → pseudo « reddit », refusé par la liste privée
# tant que l'auteur n'est pas lu
_URL = re.compile(r"(?:x|twitter)\.com/@?([A-Za-z0-9_]+)/status|tiktok\.com/@([^/?#]+)|instagram\.com/(?!reel/|reels/|p/|tv/|stories/)([^/?#]+)"
                  r"|(?:www\.|old\.|v\.)?(reddit)\.com/|(redd)\.it/"
                  r"|twitch\.tv/([A-Za-z0-9_]+)/clip/|clips\.twitch\.tv/()")
_TWITCH = re.compile(r"twitch\.tv/", re.I)


def pseudo(x):
    """Pseudo de l'auteur, en minuscules, sans « @ », depuis un post (son adresse d'abord : `compte` peut être un nom
    affiché, « Instant Foot »), une adresse ou un pseudo."""
    if isinstance(x, dict):
        return pseudo(str(x.get("url") or "")) or pseudo(x.get("compte") or x.get("auteur") or "")
    s = str(x or "").strip()
    if "/" in s:
        m = _URL.search(s)
        s = next((g for g in m.groups() if g), "") if m else ""
        s = "reddit" if s == "redd" else s
    return s.lstrip("@").strip().lower()


def listes():
    """{bloquants, evenements, acceptes, refuses, motifs, alertes} lus dans le dépôt privé (relus si le fichier change)."""
    racine = config.RACINE
    f = racine.joinpath(*FICHIER)
    cle = (str(racine), f.stat().st_mtime if f.exists() else None)
    if _CACHE.get("cle") == cle: return _CACHE["listes"]
    indisponible = not f.exists()
    try: d = (yaml.safe_load(f.read_text()) or {}) if f.exists() else {}
    except Exception as e:
        print(f"  {'/'.join(FICHIER)} illisible ({str(e)[:80]}) : tri par auteur sans liste", flush=True); d = {}; indisponible = True
    def motifs(cle):
        out = []
        for m in d.get(cle) or []:
            try: out.append(re.compile(str(m), re.I))
            except re.error: print("  un motif d'auteur invalide est ignoré (sources/auteurs.yaml)", flush=True)
        return out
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
         "medias": {pseudo(p) for p in d.get("medias") or []} - {""}, "motifs_medias": motifs("motifs_medias"),
         "motifs": motifs("motifs_refuses"), "alertes": motifs("motifs_alerte"), "indisponible": indisponible,
         "twitch_officiels": {pseudo(p) for p in d.get("twitch_officiels") or []} - {""},
         "twitch_noms": {pseudo(k): [str(n) for n in (v if isinstance(v, list) else [v])]
                         for k, v in (d.get("twitch_noms") or {}).items() if pseudo(k)}}
    _CACHE.update(cle=cle, listes=l)
    return l


def _plat(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", t)


def verdict(x, sujet=None):
    """→ ("refuse" | "officiel" | "temoin" | "alerte", raison). `x` : post, adresse ou pseudo. `sujet` : de qui parle la
    vidéo (sinon le champ `streamer` ou `sujet` du post) ; ne sert qu'aux clips Twitch."""
    p = pseudo(x)
    l = listes()
    nom = l["bloquants"].get(p) or bloquant_dans(x.get("texte") if isinstance(x, dict) else "")
    if nom: return "refuse", f"source d'un ayant droit qui bloque dans le monde entier ({nom}, Content ID) : droits d'auteur"
    if p in l["refuses"]: return "refuse", f"page de reprise ou compte de créateur (@{p}, liste des refusés)"
    # SOURCES-FERMEES-1912@1 (Chef, règle du créateur du 18/12) : un média (son logo, son habillage) n'est jamais officiel
    if p in l.get("medias", ()): return "media", f"@{p} : média (logo, habillage) : jamais une source officielle"
    url = str(x.get("url") or "") if isinstance(x, dict) else str(x or "")
    if _TWITCH.search(url):
        # 18/12 (Chef, glitch2fou) : la chaîne du streamer concerné (son propre live, webcam comprise) ou une chaîne
        # officielle nommée dans le privé ; la chaîne X sur un streamer Y ≠ X est une réaction ou compilation d'un tiers
        if sujet is None and isinstance(x, dict): sujet = x.get("streamer") or x.get("sujet") or ""
        if not p: return "refuse", "clip Twitch sans chaîne lisible : droits non prouvés"
        if p in l["twitch_officiels"]: return "officiel", f"{p} : chaîne Twitch officielle (éditeur, ligue, jeu)"
        noms = [p] + l["twitch_noms"].get(p, [])          # pseudo Twitch ≠ nom public (table privée twitch_noms)
        if any(len(_plat(n)) >= 3 and _plat(n) in _plat(sujet) for n in noms):
            return "officiel", f"{p} : clip du live du streamer concerné"
        return "refuse", f"clip Twitch de {p}, qui n'est pas le sujet : réaction ou compilation d'un tiers"
    if not p: return "temoin", "auteur inconnu"
    if p in l["acceptes"]: return "officiel", f"@{p} : compte officiel, diffuseur, club ou joueur"
    m = next((r.pattern for r in l["motifs"] if r.search(p)), None)
    if m: return "refuse", f"page de reprise ou compte de créateur (@{p}, motif « {m} »)"
    m = next((r.pattern for r in l.get("motifs_medias", ()) if r.search(p)), None)
    if m: return "media", f"@{p} : média (motif « {m} ») : jamais une source officielle"
    m = next((r.pattern for r in l["alertes"] if r.search(p)), None)
    if m: return "alerte", f"@{p} : reprise possible (motif d'alerte « {m} »), rangé après les témoins"
    return "temoin", f"@{p} : auteur inconnu, témoin possible"


def bloquant_dans(texte):
    """Nom de l'ayant droit bloquant dont un événement est cité dans `texte`, ou ""."""
    t = str(texte or "")
    return next((nom for r, nom in listes()["evenements"] if r.search(t)), "") if t else ""


def refus(x, sujet=None):
    """Raison de refuser le clip à cause de son auteur, ou ""."""
    v, r = verdict(x, sujet)
    return r if v == "refuse" else ""


def rang(x):
    """0 officiel, 1 témoin, 2 alerte (tri : l'image originale du diffuseur passe avant celle d'un spectateur, et une
    reprise possible en dernier)."""
    return {"officiel": 0, "alerte": 2}.get(verdict(x)[0], 1)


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
    """Adresses des clips MONTÉS dans une vidéo (plans) dont l'auteur est refusé → [(adresse, raison)]. Un post cité
    seulement en source d'information (`sources`, aucune image prise) n'est pas une copie."""
    urls = [str((w or {}).get("x") or "") for p in v.get("plans") or [] for w in (p.get("visuels") or [])]
    out, vus = [], set()
    nom = bloquant_dans(f"{v.get('titre') or ''}\n{v.get('script') or ''}")
    clips = [u for u in urls if _URL.search(u)]
    if nom and clips:          # une vidéo de clips sur l'événement d'un ayant droit bloquant : ses images officielles
        out.append((clips[0], f"source d'un ayant droit qui bloque dans le monde entier ({nom}, Content ID) : droits d'auteur"))
        vus.add(clips[0])
    for u in urls:
        if not u or u in vus or not _URL.search(u): continue
        vus.add(u)
        r = refus(u, f"{v.get('titre') or ''} {v.get('script') or ''}")
        if r: out.append((u, r))
    return out


SOURCES_ADMISES = ("officiel", "temoin")
_EXTERNE = re.compile(r"^\s*https?://", re.I)


def _clips(v):
    """Adresses externes (http) des visuels montés : chacune doit avoir un auteur lisible (SOURCES-FERMEES-1912@1)."""
    return [str(w.get("x") or "") for p in v.get("plans") or [] if isinstance(p, dict)
            for w in p.get("visuels") or [] if isinstance(w, dict) and (_URL.search(str(w.get("x") or "")) or _EXTERNE.search(str(w.get("x") or "")))]


def marquer_sources(v):
    """AUDIT-4PORTES-1812@1 : écrit le source_type de chaque clip monté (verdict de son auteur, sujet = titre + script)."""
    sujet = f"{v.get('titre') or ''} {v.get('script') or ''}"
    for p in v.get("plans") or []:
        for w in (p.get("visuels") if isinstance(p, dict) else None) or []:
            if isinstance(w, dict) and _URL.search(str(w.get("x") or "")):
                w["source_type"] = verdict(str(w["x"]), sujet)[0]
            elif isinstance(w, dict) and _EXTERNE.search(str(w.get("x") or "")):
                w["source_type"] = "sans_auteur"
    return v


def source_non_admise(v):
    """Clips montés dont le source_type (écrit au montage, sinon déduit de l'auteur pour le stock ancien) n'est ni
    « officiel » ni « temoin » → [(adresse, type)]."""
    sujet = f"{v.get('titre') or ''} {v.get('script') or ''}"
    out, vus = [], set()
    # 19/12 (Chat, PR n° 1 #7860731507) : TOUTES les étiquettes d'une même adresse comptent, pas seulement la dernière
    ecrits = {}
    for p in v.get("plans") or []:
        for w in (p.get("visuels") if isinstance(p, dict) else None) or []:
            if isinstance(w, dict) and w.get("source_type"): ecrits.setdefault(str(w.get("x") or ""), []).append(w["source_type"])
    for u in _clips(v):
        if u in vus: continue
        vus.add(u)
        # SOURCES-FERMEES-1912@1 : une adresse sans auteur lisible = échec fermé ; un « officiel » écrit avant la règle des
        # médias ne protège plus (verdict actuel « media » ou « refuse » prioritaire)
        # 19/12 (Chat, PR n° 1 #7859993993) : la vérification la plus stricte gagne ; une étiquette écrite ne lève jamais
        # une alerte actuelle, et une alerte écrite n'est jamais levée par un verdict plus doux
        if not _URL.search(u) or pseudo(u) in _SANS_AUTEUR: t = "sans_auteur"
        else:
            n = verdict(u, sujet)[0]
            rang = lambda x: {"officiel": 0, "temoin": 1}.get(x, 2)
            t = max([n] + ecrits.get(u, []), key=rang)
        if t not in SOURCES_ADMISES: out.append((u, t))
    return out


_SANS_AUTEUR = {"", "i", "status", "web", "intent", "home", "search"}


def preuve_manquante(v):
    """18/12 (RETENUE-DROITS-1812@1, échec FERMÉ) : raison pour laquelle les droits des clips MONTÉS dans `v` ne sont pas
    prouvés, ou "". Liste des auteurs absente ou illisible, clip externe sans auteur lisible, ou contrôle en panne :
    la vidéo ne sort pas (publier la met « retenue »). Une vidéo sans clip externe n'a rien à prouver ici."""
    try:
        clips = _clips(v)
        if not clips: return ""
        if listes().get("indisponible"): return "liste des auteurs absente ou illisible : droits des clips non prouvés"
        for u in clips:
            if not _URL.search(u) or pseudo(u) in _SANS_AUTEUR: return f"clip {u} sans auteur prouvé : droits non prouvés"
        return ""
    except Exception as e:
        return f"contrôle des auteurs indisponible ({type(e).__name__}) : droits non prouvés"
