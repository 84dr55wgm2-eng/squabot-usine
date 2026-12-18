"""18/12 (SECU-ARCHIVES-1812@1 et SECU-PUBLIC-1812@1, Claude Chef) : le dépôt de l'usine est PUBLIC.
1. Aucun atelier ne téléverse une archive lisible : tout passe par l'action archive-chiffree (tar + AES-256, clé
   SQUABOT_CLE), et se relit par archive-ouvrir. Des rushs de 166 et 114 Mo avaient été laissés téléchargeables.
2. Aucun fichier suivi ne contient une clé, une adresse e-mail autre que noreply, un identifiant Drive ou Doc en dur,
   ni le nom d'une chaîne (comparé par empreinte : aucun nom en clair ici).
3. Le veilleur du coordinateur n'écrit dans son journal public que des compteurs et des codes."""
import hashlib, os, re, subprocess, sys
from pathlib import Path
import pytest, yaml

USINE = Path(__file__).resolve().parents[1]
ACTIONS = USINE / ".github" / "actions"
ARCHIVE = ACTIONS / "archive-chiffree" / "archive.py"


def _ateliers():
    return sorted((USINE / ".github" / "workflows").glob("*.yml"))


def test_aucune_archive_en_clair_dans_les_ateliers():
    fautes = []
    for p in _ateliers():
        for i, l in enumerate(p.read_text().splitlines(), 1):
            if re.search(r"uses:\s*actions/(upload|download)-artifact@", l): fautes.append(f"{p.name}:{i}")
    assert not fautes, "archive non chiffrée (utiliser .github/actions/archive-chiffree / archive-ouvrir) : " + ", ".join(fautes)


def test_les_archives_passent_la_cle():
    for p in _ateliers():
        d = yaml.safe_load(p.read_text())
        for j in (d.get("jobs") or {}).values():
            for s in j.get("steps") or []:
                u = str(s.get("uses") or "")
                if "archive-chiffree" in u or "archive-ouvrir" in u:
                    assert "SQUABOT_CLE" in str((s.get("with") or {}).get("cle")), f"{p.name} : clé absente ({u})"


def test_l_action_chiffre_vraiment(tmp_path):
    a = yaml.safe_load((ACTIONS / "archive-chiffree" / "action.yml").read_text())
    texte = (ACTIONS / "archive-chiffree" / "action.yml").read_text()
    assert "archive.py" in texte and a["inputs"]["cle"]["required"]
    src = tmp_path / "sortie"; (src / "sous").mkdir(parents=True)
    (src / "rush.mp4").write_bytes(b"IMAGE-ORIGINALE-SECRETE" * 50); (src / "sous" / "m.json").write_text('{"a": 1}')
    env = {**os.environ, "CLE": "une phrase de chiffrement longue"}
    out = tmp_path / "x.sqb"
    subprocess.run([sys.executable, str(ARCHIVE), "sceller", str(out), str(src)], check=True, env=env)
    assert b"IMAGE-ORIGINALE" not in out.read_bytes() and out.read_bytes()[:8] == b"Salted__"
    dest = tmp_path / "relu"
    subprocess.run([sys.executable, str(ARCHIVE), "ouvrir", str(out), str(dest)], check=True, env=env)
    assert (dest / "rush.mp4").read_bytes() == (src / "rush.mp4").read_bytes() and (dest / "sous" / "m.json").exists()
    # sans clé : refus net, jamais d'archive en clair
    r = subprocess.run([sys.executable, str(ARCHIVE), "sceller", str(tmp_path / "y.sqb"), str(src)],
                       env={**os.environ, "CLE": ""}, capture_output=True)
    assert r.returncode != 0 and not (tmp_path / "y.sqb").exists()


def _suivis():
    r = subprocess.run(["git", "-C", str(USINE), "ls-files"], capture_output=True, text=True)
    if r.returncode: pytest.skip("pas un dépôt git")
    for n in r.stdout.splitlines():
        p = USINE / n
        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".mp4", ".wav", ".mp3", ".ttf", ".otf", ".woff", ".woff2", ".ico", ".gif",
                                ".webp", ".pdf", ".zip", ".bin", ".onnx", ".pt"):
            continue
        try: yield n, p.read_text(errors="ignore")
        except (OSError, IsADirectoryError): continue


CLES = re.compile(r"github_pat_[A-Za-z0-9_]{20,}|\bghp_[A-Za-z0-9]{30,}|\bAIza[0-9A-Za-z_-]{30,}|\bsk-[A-Za-z0-9]{32,}"
                  r"|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")
COURRIEL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]+")
COURRIEL_PERMIS = re.compile(r"noreply|no-reply|example\.(com|org|invalid)|@users\.noreply|^git@|@anthropic\.com$|@localhost", re.I)
# identifiant Drive ou Doc : 25 à 44 caractères après /d/, id= ou entre guillemets avec un préfixe Drive typique
DRIVE = re.compile(r"(?:/d/|[?&]id=|folders/)([A-Za-z0-9_-]{25,44})")


PERSONNEL = re.compile(r"@(gmail|googlemail|icloud|me|privaterelay\.appleid|outlook|hotmail|live|yahoo|proton(mail)?)\.", re.I)
NOTRE_CODE = ("squabot/", "outils/", ".github/", "tests/", "docs/", "organisation/", "cloudflare/")


def test_aucune_fuite_dans_les_fichiers_suivis():
    """Clés : partout. Identifiant Drive ou Doc en dur : partout. Adresse e-mail : toute adresse autre que noreply dans
    notre code ; une adresse de messagerie personnelle nulle part (les bibliothèques tierces embarquées gardent celles
    de leurs auteurs)."""
    fautes = []
    for n, t in _suivis():
        if n == "tests/test_secu_public.py": continue
        tiers = re.search(r"(^|/)(LICEN[CS]E|COPYING|NOTICE)[^/]*$", n, re.I)   # texte de licence d'un tiers : adresses de ses auteurs
        for m in CLES.finditer(t): fautes.append(f"{n} : clé ({m.group(0)[:6]}…)")
        for m in COURRIEL.finditer(t):
            e = m.group(0); dom = e.split("@")[1]
            if COURRIEL_PERMIS.search(e) or re.search(r"\.(png|jpe?g|svg|js|css|py|json|md|gif|webp)$", e, re.I): continue
            if not tiers and PERSONNEL.search(e) or (not tiers and n.startswith(NOTRE_CODE) and "." in dom and not dom[:1].isdigit()):
                fautes.append(f"{n} : adresse e-mail (domaine {dom})")
        for m in DRIVE.finditer(t):
            if re.search(r"exemple|example|faux", m.group(1), re.I): continue          # identifiant factice de test
            fautes.append(f"{n} : identifiant Drive en dur ({m.group(1)[:6]}…)")
    assert not fautes, "\n".join(fautes[:40])


def test_aucun_nom_de_chaine_en_dur():
    """Les noms affichés ACTUELS viennent du dépôt privé ; le test n'en écrit aucun, il ne rapporte qu'une empreinte.
    Casse respectée (« le ballon » est un mot courant, « LE BALLON » un nom). Les anciens noms (plus de 400 mentions
    historiques dans les commentaires et les leçons) sont la carte SECU-ANCIENS-NOMS ; les identifiants de chaîne et
    les thèmes sont gardés par niche.EN_DUR (test mise-a-jour-sans-angle-mort)."""
    from squabot import config
    try: comptes = config.comptes()
    except Exception: comptes = {}
    noms = {str(c.get("nom")) for c in comptes.values() if isinstance(c, dict) and c.get("nom")}
    noms = {n for n in noms if len(n) >= 6}                 # un nom court et commun (un mot du dictionnaire) n'est pas testable
    if not noms: pytest.skip("comptes privés absents")
    fautes = []
    for n, t in _suivis():
        if not n.startswith(("squabot/", "outils/", ".github/")): continue
        if n == "squabot/lecons_gelees.json": continue     # registre où l'on ne fait qu'ajouter (règle 9) : carte SECU-ANCIENS-NOMS
        for nom in noms:
            if re.search(r"(?<![\w])" + re.escape(nom) + r"(?![\w])", t):
                fautes.append(f"{n} : nom de chaîne en dur (empreinte {hashlib.sha256(nom.lower().encode()).hexdigest()[:12]})")
    assert not fautes, "\n".join(fautes[:20])


def test_journal_du_veilleur_sans_texte_prive(tmp_path, capsys, monkeypatch):
    """Le veilleur lit le privé depuis un atelier public : son journal n'affiche que des compteurs et des codes."""
    from squabot import coord
    org = tmp_path / "organisation"; org.mkdir()
    (org / "FILE-TRAVAIL.md").write_text("# F\n| ID | Catégorie | État | Résultat |\n|---|---|---|---|\n"
                                          "| CARTE-SECRETE@1 | Chat · rapide | PRÊT | lien https://docs.google.com/document/d/ABCDEFGHIJKLMNOPQRSTUVWXYZ012 |\n")
    class G:
        def lignes(self): return [(1, "2026-12-18T05:00:00Z", "CHAT | CARTE-SECRETE@1 | LIVRÉ | texte privé du commentaire")]
    monkeypatch.setenv("GITHUB_ACTIONS", "false")
    coord.un_passage(tmp_path, G(), t_ev=None, pousser=False)
    sortie = capsys.readouterr().out
    for interdit in ("CARTE-SECRETE", "texte privé", "docs.google", "Chat · rapide"):
        assert interdit not in sortie, interdit
