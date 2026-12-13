"""Fusion à trois versions des registres protégés par pousser.sh."""
from collections import Counter
from pathlib import Path
import sys

ABSENT = object()


def _charger_yaml(texte):
    import yaml

    class SansDoublon(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            self.flatten_mapping(node)
            keys = [self.construct_object(k, deep=deep) for k, _ in node.value]
            if len(keys) != len(set(keys)):
                raise ValueError("clé YAML répétée")
            return super().construct_mapping(node, deep=deep)

    doc = yaml.load(texte, Loader=SansDoublon) if texte else {"lecons": []}
    if not isinstance(doc, dict) or not isinstance(doc.get("lecons"), list):
        raise ValueError("registre YAML invalide")
    lignes = {}
    for l in doc["lecons"]:
        if not isinstance(l, dict) or not isinstance(l.get("id"), str) or not l["id"] or l["id"] in lignes:
            raise ValueError("ID de leçon manquant ou répété")
        lignes[l["id"]] = l
    return {k: v for k, v in doc.items() if k != "lecons"}, lignes


def _champs(ancien, distant, local, *, garder=False):
    resultat = {}
    for k in dict.fromkeys([*distant, *local, *ancien]):
        b, d, l = (x.get(k, ABSENT) for x in (ancien, distant, local))
        if garder:
            if d is ABSENT:
                d = b
            if l is ABSENT:
                l = b
        if l == b or l == d:
            valeur = d
        elif d == b:
            valeur = l
        elif garder and k == "statut" and "reglee" in (l, d):
            valeur = "reglee"
        else:
            raise ValueError("modifications incompatibles sur un même champ")
        if valeur is not ABSENT:
            resultat[k] = valeur
    return resultat


def fusion_lecons(base, cible, nous):
    import yaml

    b_autres, b = _charger_yaml(base)
    d_autres, d = _charger_yaml(cible)
    l_autres, l = _charger_yaml(nous)
    meta = _champs(b_autres, d_autres, l_autres, garder=True)
    lecons = []
    for lid in dict.fromkeys([*d, *l, *b]):
        ancien = b.get(lid, {})
        distant, local = d.get(lid, ancien), l.get(lid, ancien)
        entree = _champs(ancien, distant, local, garder=True)
        reglees = [x for x in (distant, local, ancien) if x.get("statut") == "reglee"]
        if reglees:
            entree["statut"] = "reglee"
            for k in ("regle", "garde", "etape", "motif"):
                # Une version moins avancée ne remplace pas le texte d'une règle acquise.
                courant = [x[k] for x in reglees if x.get(k)]
                if courant and entree.get(k) not in courant:
                    entree[k] = courant[0]
        lecons.append(entree)
    if cible and meta == d_autres and lecons == list(d.values()):
        return cible   # le distant reste byte-à-byte si le changement n'apporte rien
    return yaml.safe_dump({**meta, "lecons": lecons}, allow_unicode=True, sort_keys=False, width=120)


def fusion_journal(base, cible, nous):
    """Conserve les ajouts entiers ; ne tente pas de fusionner une réécriture."""
    b, d, l = (x.splitlines() for x in (base, cible, nous))
    n = len(b)
    if d[:n] != b or l[:n] != b:
        raise ValueError("journal en ajout seul réécrit")
    deja = Counter(d[n:])
    reste = []
    for ligne in l[n:]:
        if deja[ligne]:
            deja[ligne] -= 1
        else:
            reste.append(ligne)
    if not reste:
        return cible
    return (cible + ("\n" if cible and not cible.endswith("\n") else "") + "\n".join(reste) + "\n")


def main():
    mode, base, cible, nous, sortie = sys.argv[1:]
    try:
        f = {"lecons": fusion_lecons, "journal": fusion_journal}[mode]
        textes = [Path(p).read_text(encoding="utf-8") for p in (base, cible, nous)]
        Path(sortie).write_text(f(*textes), encoding="utf-8")
    except ImportError:
        print("fusion protégée refusée : dépendance PyYAML indisponible", file=sys.stderr)
        return 2
    except Exception:
        # Pas de contenu du registre privé dans les journaux d'un atelier public.
        print("fusion protégée refusée : format invalide ou changement incompatible", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
