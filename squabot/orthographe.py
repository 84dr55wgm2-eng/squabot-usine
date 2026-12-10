"""Mots qui n'existent pas (10/12, vidéo Mbappé de Story2fou : une petite IA a écrit « vousisseriez-vous », la voix l'a
lu et le sous-titre l'a affiché). Dictionnaires libres rangés dans squabot/dico : français de Grammalecte (MPL 2.0),
anglais SCOWL (licences dans le dossier), lus par spylls (Hunspell en Python pur, MPL 2.0). Sans spylls (atelier léger),
la vérification ne dit rien : elle sert à l'écriture, là où une correction est encore possible."""
import re
from pathlib import Path

DICO = Path(__file__).parent / "dico"
LETTRES = "a-zàâäçéèêëîïôöùûüÿœæ"
MOT = re.compile(rf"(?<![\wÀ-ÿ])([{LETTRES}áíóúñãõåøß]{{6,}})(?![\wÀ-ÿ])")          # tout en minuscules : jamais un nom propre
ELISION = re.compile(r"\b(?:[ldjmtsnc]|qu|jusqu|lorsqu|puisqu|quoiqu|presqu|quelqu)['’]", re.I)
ETRANGER = re.compile(r"[áíóúñãõåøß]")       # lettres qui ne sont pas françaises : mot abîmé (« disparaát », 06/12)
_DICOS = {}


def _dico(langue):
    if langue not in _DICOS:
        try:
            from spylls.hunspell import Dictionary
            _DICOS[langue] = Dictionary.from_files(str(DICO / langue))
        except Exception as e:
            print(f"  orthographe : dictionnaire {langue} indisponible ({str(e)[:60]})", flush=True); _DICOS[langue] = None
    return _DICOS[langue]


def connus_du_createur():
    """Mots admis une fois pour toutes (argot, cuisine, sport, jeux) : data/mots_connus.txt des données privées, un par ligne."""
    try:
        from . import config
        f = config.RACINE / "data" / "mots_connus.txt"
        return {l.strip().lower() for l in f.read_text().splitlines() if l.strip() and not l.startswith("#")} if f.exists() else set()
    except Exception: return set()


def mots_inconnus(texte, matiere=""):
    """→ mots du texte (minuscules, 6 lettres et plus) qui n'existent ni en français ni en anglais, que le créateur n'a pas
    admis et que la matière (post, source, titre) n'emploie pas elle-même. Un mot aux lettres étrangères est toujours signalé."""
    fr = _dico("fr")
    if fr is None: return []
    en, admis, vus, out = _dico("en"), connus_du_createur(), set(), []
    matiere = str(matiere or "").lower()
    propre = ELISION.sub(" ", str(texte or "").replace("aujourd'hui", " ").replace("aujourd’hui", " "))
    for m in MOT.finditer(propre):
        w = m.group(1)
        if w in vus: continue
        vus.add(w)
        if ETRANGER.search(w): out.append(w); continue
        if w in admis or w in matiere or re.fullmatch(r"(\w)\1{2,}\w*|\w*(\w)\2{2,}", w): continue      # « pffff », « lmaooo » : onomatopées
        if fr.lookup(w) or fr.lookup(w.replace("oe", "œ")) or (en is not None and en.lookup(w)): continue
        out.append(w)
    return out
