"""Registre local de preuves : cite le texte lu ; ne prend pas une ressemblance pour un fait."""
from dataclasses import asdict, dataclass
from functools import lru_cache
from hashlib import sha256
import json
import re
import unicodedata
from urllib.parse import urlsplit


ETABLI, CONTREDIT, INCONNU = "etaye", "contredit", "non_etabli"
MOIS = "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre"
DATE = r"(?:\d{1,2}(?:er)? (?:" + MOIS.replace(" ", "|") + r")(?: \d{4})?)"
SEP = re.compile(r"(?:[!?;…]+(?=\s|$)|(?<!\d)\.(?=\s|$)|\.(?=\s+[A-ZÀ-Ö])(?!\d)|\n+)")
MODAL = re.compile(r"\b(?:aurait|pourrait|serait|devrait|rumeur|allegue|hypothese|selon|si|auront)\b")
NON_FACTUEL = re.compile(r"(?:abonne[ -]toi(?: pour la suite)?|dis[ -]moi en commentaire|et toi|wow|incroyable)")
TERME = r"[\w]+(?:[ '-][\w]+){0,6}?"
ANCRE_FAIBLE = re.compile(r"^(?:il|elle|ils|elles|on|je|tu|nous|vous|qui|ce|celui|celle|ces|son|sa|ses)\b")
NEG = re.compile(r"\b(?:pas|jamais|aucun|aucune|sans|dement|nie|not|never|no)\b")
COMMENCE = r"(?:a battu|bat|a vaincu|vainc|beat|beats|defeated|defeats)"
PERD = r"(?:a perdu contre|perd contre|s est incline contre|s incline contre|lost to|loses to)"
PASSIF = r"(?:a ete battu(?:e)? par|est battu(?:e)? par|was defeated by)"
SCORE = r"(?P<score>[0-9]{1,3}\s*[-:]\s*[0-9]{1,3})"
MATCH = re.compile(rf"(?P<s>{TERME}) (?P<r>{COMMENCE}|{PERD}|{PASSIF}) (?P<o>{TERME})(?: (?:sur le score de )?{SCORE})?$")
STAT = re.compile(rf"(?P<s>{TERME}) (?P<r>a marque|marque|a inscrit|inscrit|scored|scores|a joue|joue|a dispute|"
                  rf"dispute|played|a remporte|remporte|won) (?P<n>[\w -]{{1,42}}?) "
                  r"(?P<u>buts?|goals?|points?|match(?:s|es)?|titres?|trophies|titles?)$")
CASTING = re.compile(rf"^(?:the series stars|the series has cast|la serie met en vedette) (?P<actor>{TERME}) (?:as|dans le role de|in the role of) (?P<role>{TERME})(?: ,|$)")
ROLE = re.compile(rf"(?P<s>{TERME}) (?P<r>incarne|joue le role de|interprete|jouera|incarnera|will play|plays) (?P<o>{TERME})$")
FIN_DATE = re.compile(rf",?\s+(?:le|on)\s+({DATE})$")
DATE_SEULE = re.compile(rf"^(?:le|on)\s+({DATE}),\s*")
NUM = re.compile(r"^[0-9]{1,6}$")
TEMPS = {"buts": "but", "goal": "but", "goals": "but", "points": "point", "matchs": "match",
         "matches": "match", "titres": "titre", "titles": "titre", "title": "titre", "trophies": "trophee"}


@dataclass(frozen=True)
class Source:
    lien: str
    texte: str

    @property
    def identifiant(self):
        return sha256(self.lien.encode()).hexdigest()[:16]

    @property
    def empreinte(self):
        return sha256(self.texte.encode()).hexdigest()


@dataclass(frozen=True)
class Fragment:
    debut: int
    fin: int
    texte: str


@dataclass(frozen=True)
class Relation:
    sujet: str
    lien: str
    objet: str = ""
    date: str = ""
    nombre: tuple = ()


@dataclass(frozen=True)
class Citation:
    source_id: str
    revision: str
    debut: int
    fin: int
    texte: str


def _norm(t):
    s = str(t).lower().replace("œ", "oe").replace("æ", "ae")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = s.replace("’", "'").replace("–", "-").replace("—", "-")
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)
    s = re.sub(r"[^\w\s',:.-]", " ", s)
    return " ".join(s.strip(" ,'").split())


def _relation_texte(t):
    return _norm(t).replace("'", " ").replace(",", " ,")


def _ok_entite(x):
    if not x or ANCRE_FAIBLE.search(x) or NEG.search(x):
        return False
    return not re.search(r"\b(?:et|mais|ou|dans|avec|qui|que|contre|pour|the|and|in)\b", x)


@lru_cache(maxsize=512)
def _nombre(n):
    if NUM.fullmatch(n):
        return int(n)
    # Même prononciation française que le moteur, sans règle floue de proximité.
    from .oral import nombre_fr
    n = n.replace("-", " ")
    return next((i for i in range(200) if _norm(nombre_fr(i)).replace("-", " ") == n), None)


def relation(texte):
    t = _relation_texte(texte)
    if MODAL.search(t) or NEG.search(t) or re.search(r"\b(?:depuis|avant|apres|environ|pres de|plus de|moins de)\b", t):
        return None
    date = ""
    dat = DATE_SEULE.search(t)
    if dat:
        date = dat[1].replace("1er ", "1 ")
        t = t[dat.end():].strip()
    dat = FIN_DATE.search(t)
    if dat:
        if date:
            return None
        date = dat[1].replace("1er ", "1 ")
        t = t[:dat.start()].strip(" ,")
    m = MATCH.fullmatch(t)
    if m and _ok_entite(m["s"]) and _ok_entite(m["o"]):
        s, o = m["s"], m["o"]
        score = tuple(map(int, re.split(r"\s*[-:]\s*", m["score"]))) if m["score"] else ()
        if re.fullmatch(rf"{PERD}|{PASSIF}", m["r"]):
            s, o = o, s
            if score:
                return None  # orientation d'un score après un passif : ne pas l'inférer
        if s == o or score and score[0] <= score[1]:
            return None
        return Relation(s, "gagne", o, date, score)
    m = CASTING.match(t)
    if m and _ok_entite(m["actor"]) and _ok_entite(m["role"]):
        return Relation(m["actor"], "incarne", m["role"], date)
    m = ROLE.fullmatch(t)
    if m and _ok_entite(m["s"]) and _ok_entite(m["o"]):
        lien = "casting_annonce" if m["r"] in {"jouera", "incarnera", "will play"} else "incarne"
        return Relation(m["s"], lien, m["o"], date)
    m = STAT.fullmatch(t)
    if m and _ok_entite(m["s"]):
        n = _nombre(m["n"])
        unite = TEMPS.get(m["u"], m["u"])
        if m["r"] in {"a marque", "marque", "a inscrit", "inscrit", "scored", "scores"}:
            genre = "score_total" if unite in {"but", "point"} else None
        elif m["r"] in {"a joue", "joue", "a dispute", "dispute", "played"}:
            genre = "matchs_joues" if unite == "match" else None
        else:
            genre = "palmares" if unite in {"titre", "trophee"} else None
        if n is not None and genre:
            return Relation(m["s"], genre, unite, date, (n,))
    return None


def _fragment(t, a, b):
    while a < b and t[a].isspace():
        a += 1
    while b > a and t[b-1].isspace():
        b -= 1
    return Fragment(a, b, t[a:b])


def fragments(texte):
    t, debut = str(texte or ""), 0
    for sep in SEP.finditer(t):
        # Protège les initiales et les abréviations usuelles (mais pas la date entière).
        avant = re.search(r"(\w+)$", t[:sep.start()]) if sep[0] == "." else None
        if avant and (len(avant[1]) == 1 or avant[1].lower() in {"dr", "mr", "mme", "prof", "jr"}):
            continue
        fin = sep.end()
        f = _fragment(t, debut, fin)
        if f.texte:
            yield f
        debut = fin
    f = _fragment(t, debut, len(t))
    if f.texte:
        yield f


def affirmations(texte):
    t = str(texte or "")
    for f in fragments(t):
        # On ne coupe une coordination que si chaque côté est une assertion autonome.
        for m in re.finditer(r"\s+(?:et|mais)\s+", f.texte, flags=re.I):
            a = _fragment(t, f.debut, f.debut + m.start())
            b = _fragment(t, f.debut + m.end(), f.fin)
            if relation(a.texte) and relation(b.texte):
                yield a
                yield b
                break
        else:
            yield f


def sources_lues(matiere):
    """Seuls les corps identifiés comme lus directement par le collecteur sont admissibles."""
    sorties, vus = [], set()
    for a in (matiere or {}).get("articles") or []:
        if not isinstance(a, dict) or a.get("origine_preuve") != "page_lue":
            continue
        u, t = str(a.get("lien") or ""), a.get("texte")
        try:
            url = urlsplit(u)
            if url.scheme not in ("https", "http") or not url.hostname or url.username or url.password:
                continue
        except ValueError:
            continue
        if isinstance(t, str) and t.strip():
            s = Source(u, t[:8000])
            cle = (s.lien, s.empreinte)
            if cle not in vus:
                sorties.append(s)
                vus.add(cle)
        if len(sorties) >= 8:
            break
    return sorties


def citer(s, f):
    return Citation(s.identifiant, s.empreinte, f.debut, f.fin, s.texte[f.debut:f.fin])


def citation_valide(s, c):
    return (c.source_id == s.identifiant and c.revision == s.empreinte
            and 0 <= c.debut < c.fin <= len(s.texte) and s.texte[c.debut:c.fin] == c.texte)


def _implication(fait, extrait):
    if not fait or not extrait or fait.lien != extrait.lien:
        return INCONNU
    if fait.date and fait.date != extrait.date:
        return INCONNU
    meme_ancre = bool(fait.date and fait.date == extrait.date)
    if fait.lien == "gagne" and (fait.sujet, fait.objet) == (extrait.objet, extrait.sujet):
        return CONTREDIT if meme_ancre else INCONNU
    if (fait.sujet, fait.objet) != (extrait.sujet, extrait.objet):
        return INCONNU
    if fait.nombre and fait.nombre != extrait.nombre:
        return CONTREDIT if meme_ancre and extrait.nombre else INCONNU
    return ETABLI


def evaluer(script, sources):
    """Résultats auditables ; les cas non couverts ne reçoivent jamais une validation fictive."""
    preuves = []
    for s in sources:
        for extrait in affirmations(s.texte):
            if extrait.fin == len(s.texte.rstrip()) and not extrait.texte.endswith((".", "!", "?", "…", ";")):
                continue
            if extrait.texte.endswith("?"):
                continue
            preuves.append((s, extrait, relation(extrait.texte)))
    out = []
    for f in affirmations(script):
        t = _norm(f.texte)
        fait = relation(f.texte)
        etaye, contredit = [], []
        if NON_FACTUEL.fullmatch(t):
            out.append(dict(**asdict(f), statut="hors_faits", relation=None, citations=[]))
            continue
        for s, p, lu in preuves:
            # Une hypothèse reste une hypothèse même quand elle est répétée mot pour mot dans une source.
            if f.texte.endswith("?") or MODAL.search(t) or MODAL.search(_norm(p.texte)):
                continue
            if t == _norm(p.texte):
                statut = ETABLI
            else:
                statut = _implication(fait, lu)
            if statut == ETABLI:
                etaye.append(citer(s,p))
            elif statut == CONTREDIT:
                contredit.append(citer(s,p))
        conflit = bool(etaye and contredit)
        statut = INCONNU if conflit else CONTREDIT if contredit else ETABLI if etaye else INCONNU
        out.append(dict(**asdict(f), statut=statut, relation=asdict(fait) if fait else None, conflit=conflit,
                        citations=[asdict(c) for c in (etaye + contredit)[:4]]))
    return out


def appliquer(script, resultat, edits, sources):
    """Applique uniquement les plages non établies prévues ; vérifie chaque remplacement avant d'écrire."""
    permis = {(x["debut"], x["fin"]): x for x in resultat if x["statut"] in (INCONNU, CONTREDIT)}
    zones = []
    for debut, fin, nouveau in edits:
        r = permis.get((debut, fin))
        if not r or script[debut:fin] != r["texte"]:
            raise ValueError("zone de réparation périmée ou non autorisée")
        controles = evaluer(nouveau, sources) if nouveau.strip() else []
        if nouveau.strip() and (not controles or any(x["statut"] != ETABLI for x in controles)):
            raise ValueError("remplacement sans preuve")
        if controles:
            origine = r.get("relation")
            suivant = controles[0].get("relation") if len(controles) == 1 else None
            if not origine or not suivant or origine["lien"] != suivant["lien"]:
                raise ValueError("remplacement hors du fait ciblé")
            meme = ((origine["sujet"], origine["objet"]) == (suivant["sujet"], suivant["objet"])
                    or origine["lien"] == "gagne"
                    and {origine["sujet"], origine["objet"]} == {suivant["sujet"], suivant["objet"]})
            if not meme:
                raise ValueError("remplacement hors du fait ciblé")
        zones.append((debut, fin, nouveau))
    for a, b in zip(sorted(zones), sorted(zones)[1:]):
        if a[1] > b[0]:
            raise ValueError("zones qui se chevauchent")
    for debut, fin, s in sorted(zones, reverse=True):
        script = script[:debut] + s + script[fin:]
    return script


def verdict_accusation(quoi, script, sources):
    """Une alerte doit désigner exactement une affirmation, pas seulement un nom ou un nombre."""
    audit = evaluer(script, sources)
    cites = [_norm(x) for groupes in re.findall(r'«([^»]+)»|“([^”]+)”|"([^"]+)"', str(quoi))
             for x in groupes if x]
    cibles = [x for x in audit if _norm(x["texte"]) in cites]
    return cibles[0]["statut"] if len(cibles) == 1 else INCONNU


def charger(dossier):
    try:
        doc = json.loads((dossier / "sources.json").read_text())
        if doc.get("version_preuves") != 2:
            return [], False
        corpus = [Source(x["lien"], x["texte"]) for x in doc["preuves_atomiques"]]
        return corpus, True
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return [], False
