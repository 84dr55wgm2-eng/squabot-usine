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
    assert "À corriger dans taches" in t
    r = route.resume(taches)
    assert r["nombres"]["fait"] == 2 and r["suite"][0]["titre"] == "C" and len(r["suite"]) <= 5
    assert route.lire(tmp_path / "absent.yaml") == ([], ["absent.yaml absent"])
    (tmp_path / "casse.yaml").write_text("- id: [")
    assert route.lire(tmp_path / "casse.yaml")[1][0].startswith("YAML illisible")   # jamais d'exception : l'usine continue
    assert "route.resume(" in inspect.getsource(etat.ecrire).replace("feuille.resume(", "route.resume(")


def test_feuille_visible_et_vivante(tmp_path):
    """12/12 (créateur : « je veux voir la feuille de route déjà en évolution ») : le résumé de l'appli montre ce qui est
    en cours, les idées à trier et les dernières évolutions (qui, quand) ; la page en direct l'affiche ; les vues sont
    refaites à chaque tour de la passerelle (~5 min)."""
    import pathlib
    from squabot import route
    base = {"titre": "x", "priorite": "P1", "qui": "claude", "source": "t", "depuis": "2026-12-10"}
    f = tmp_path / "feuille"
    route.ecrire_tache(dict(base, id="vieille", etat="a-faire"), f)
    route.ecrire_tache(dict(base, id="idee-de-chat", etat="idee", qui="chat"), f, par="chat-feuille")
    route.ecrire_tache(dict(base, id="en-route", etat="en-cours"), f, par="claude")
    r = route.resume(route.lire(f)[0])
    assert r["evolutions"][0]["id"] in ("idee-de-chat", "en-route") and r["evolutions"][-1]["id"] == "vieille"
    assert any(e["par"] == "chat-feuille" and "T" in e["quand"] for e in r["evolutions"])
    assert [t["id"] for t in r["idees"]] == ["idee-de-chat"] and [t["id"] for t in r["en_cours"]] == ["en-route"]
    import json; json.dumps(r)                                                   # va tel quel dans data/etat.json
    racine = pathlib.Path(__file__).resolve().parents[1]
    page = (racine / "cloudflare" / "page.html").read_text()
    assert "function feuille()" in page and "${feuille()}" in page and "Dernières évolutions" in page
    atelier = (racine / ".github" / "workflows" / "passerelle.yml").read_text()
    assert "python -m squabot route" in atelier and " feuille-de-route passerelle-chat " in atelier   # file.md + relances
