"""19/12 (alerte de Dot) : aucun atelier du dépôt public ne reçoit le contexte complet des secrets."""
import pathlib, re

def test_aucun_contexte_complet_des_secrets():
    fautifs = [p.name for p in pathlib.Path(".github/workflows").glob("*.y*ml")
               if re.search(r"toJSON\(\s*secrets\s*\)", p.read_text())]
    assert not fautifs, f"contexte complet des secrets exposé dans : {fautifs}"
