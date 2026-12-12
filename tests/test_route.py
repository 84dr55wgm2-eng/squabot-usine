"""12/12 (créateur : « un dossier à part que toi et Chat vous allez mettre à jour de façon commune… on sait toujours quoi
faire, ce qu'on a déjà fait, où on en est ») : la feuille de route se lit, se vérifie sans jamais bloquer l'usine, donne
la prochaine tâche dans le bon ordre et se résume pour l'appli."""
import datetime, inspect


def test_feuille_de_route_commune(tmp_path):
    from squabot import route, etat
    f = tmp_path / "taches.yaml"
    f.write_text("""
- {id: vieille-p1, titre: A, priorite: P1, etat: a-faire, qui: claude, source: x, depuis: 2026-12-01}
- {id: neuve-p0, titre: B, priorite: P0, etat: a-faire, qui: claude+chat, source: x, depuis: 2026-12-12}
- {id: en-route, titre: C, priorite: P2, etat: en-cours, qui: chat, source: x, depuis: 2026-12-12}
- {id: finie, titre: D, priorite: P1, etat: fait, qui: claude, source: x, depuis: 2026-12-10, fait_le: 2026-12-12, preuve: commit 1}
- {id: sans-preuve, titre: E, priorite: P1, etat: fait, qui: claude, source: x, depuis: 2026-12-10}
- {id: neuve-p0, titre: F, priorite: P9, etat: bof, qui: personne, source: x, depuis: 2026-12-10}
""")
    taches, erreurs = route.lire(f)
    assert len(taches) == 6                                                  # une tâche fautive reste visible
    texte = " ".join(erreurs)
    for attendu in ("sans-preuve : « fait » sans preuve", "neuve-p0 : id en double", "priorité « P9 »", "état « bof »", "« qui » inconnu"):
        assert attendu in texte
    assert route.prochaine(taches, "claude")["id"] == "neuve-p0"               # P0 avant P1, même plus récente
    assert route.prochaine(taches, "chat")["id"] == "en-route"                 # ce qui est en cours passe d'abord
    t = route.tableau(taches, erreurs, aujourd_hui=datetime.date(2026, 12, 12))
    assert t.index("## En cours") < t.index("À faire — P0") < t.index("À faire — P1") < t.index("Fait ces 14")
    assert "À corriger dans taches.yaml" in t
    r = route.resume(taches)
    assert r["nombres"]["fait"] == 2 and r["suite"][0]["titre"] == "C" and len(r["suite"]) <= 5
    assert route.lire(tmp_path / "absent.yaml") == ([], ["absent.yaml absent"])
    (tmp_path / "casse.yaml").write_text("- id: [")
    assert route.lire(tmp_path / "casse.yaml")[1][0].startswith("YAML illisible")   # jamais d'exception : l'usine continue
    assert "route.resume(" in inspect.getsource(etat.ecrire).replace("feuille.resume(", "route.resume(")
