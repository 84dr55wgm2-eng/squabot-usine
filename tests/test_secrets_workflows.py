"""19/12 (alerte de Dot) : aucun atelier du dépôt public ne reçoit le contexte complet des secrets."""
import pathlib, re

def test_aucun_contexte_complet_des_secrets():
    fautifs = [p.name for p in pathlib.Path(".github/workflows").glob("*.y*ml")
               if re.search(r"toJSON\(\s*secrets\s*\)", p.read_text())]
    assert not fautifs, f"contexte complet des secrets exposé dans : {fautifs}"


def test_aucun_morceau_de_secret_affiche():
    """19/12 (Chat, PR n° 4 #7859312085 : mcp-cloudflare.yml affichait la longueur et les 11 premiers caractères du
    jeton) : aucun atelier n'imprime la longueur (${#X}), une tranche (${X:0:n}, [0:n]) ni un découpage (cut -c, head -c)
    d'une variable qui vient d'un secret."""
    fautifs = []
    for p in pathlib.Path(".github/workflows").glob("*.y*ml"):
        t = p.read_text()
        for var in set(re.findall(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*\$\{\{\s*secrets\.", t, re.M)):
            v = re.escape(var)
            motifs = [rf"\$\{{#{v}\}}", rf"\$\{{{v}:\s*-?\d", rf"\${{?{v}\}}?\"?\s*\|\s*(cut|head)\s+-c",
                      rf"environ\[\W{v}\W\]\s*\[\s*\d*\s*:\s*\d+\s*\]"]
            if any(re.search(m, t) for m in motifs): fautifs.append(f"{p.name}:{var}")
    assert not fautifs, f"morceau de secret affiché : {fautifs}"
