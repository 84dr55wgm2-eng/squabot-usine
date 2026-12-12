"""09/12 (créateur : « il faut que le bot ait la DA des contournements, qu'il devienne moins aveugle, plus débrouillard »).
Curiosité du bot : chaque jour, il part de CE QUI LE BLOQUE (échecs d'ateliers, défauts les plus comptés par l'audit,
manques connus), demande à une IA gratuite 2 requêtes GitHub par manque, fouille GitHub (étoiles, licence, activité),
fait trier les dépôts par une IA gratuite (utile ? licence libre ? comment le brancher ?), et écrit un rapport.
Les 3 meilleures pistes partent dans UN seul message au Doc Passerelle (Gemini donne son avis ; je ne relis que les finalistes).
Règle : bloqué = chercher 3 contournements avant de demander quoi que ce soit."""
import datetime, json, os, re, subprocess, time
from pathlib import Path

DONNEES = Path(os.environ.get("SQUABOT_DONNEES", "donnees"))
ANALYSE = DONNEES / "data" / "analyse"
MANQUES_FIXES = [
    "voir et comprendre une vidéo sans quota d'IA payante (vision locale, analyse de plans)",
    "juger le MOUVEMENT d'une vidéo sans IA payante : saccades, fluidité, rythme des coupes, suivi d'un objet d'image en image",
    "modèles 3D libres (CC0) d'objets du quotidien, du sport, de la bouffe et du jeu vidéo, utilisables dans three.js",
    "incrustations façon interface (repères, cadres, étiquettes qui suivent un objet) par-dessus une vraie vidéo",
    "télécharger des clips en meilleure qualité que 720p, légalement et sans compte",
    "sous-titres animés mot à mot synchronisés sur la voix",
    "effets sonores et montée de tension automatiques selon le texte",
    "recadrage automatique 9:16 qui suit le sujet principal",
    "transcrire et traduire la voix d'un clip étranger gratuitement",
    "mesurer ce qui retient l'attention seconde par seconde",
    "réparer seul une étape de pipeline qui échoue (réessai, autre outil, autre modèle)",
]


# 12/12 (leçon curiosite-dans-les-regles) : la curiosité proposait de « contourner » une facture avec un proxy et un pool de
# cookies. Jamais de piste qui enfreint nos règles de sécurité : filtrée avant ET après le tri, et rappelée à l'IA qui trie.
INTERDIT = re.compile(r"(?i)proxy|cookie|\w2api\b|web.?api.?(wrapper|unofficial)|unofficial|non.?officiel|gpt4free|\bg4f\b|"
                      r"jailbreak|crack|keygen|captcha|bypass|account.?pool|pool de comptes|auto.?login|billing|factur")
# Une facture ou un quota épuisé a déjà sa solution (la passerelle, le reset) : ce n'est pas un blocage à contourner.
QUOTA = re.compile(r"(?i)billing|factur|quota|resource.?exhausted|\b429\b|rate.?limit|plan and")
REGLES_TRI = ("JAMAIS : proxy, cookies, API non officielle d'un site web, contournement de facturation ou de quota, robot qui "
              "pilote un compte, piratage. Une piste qui en a besoin est rejetée.")


def permise(x):
    return not INTERDIT.search(" ".join(str(x.get(k) or "") for k in ("r", "d", "comment")))


def manques(n=6, jour=None):
    """Causes d'échec récentes, défauts les plus fréquents de l'audit, puis manques fixes en rotation."""
    jour = jour if jour is not None else datetime.date.today().toordinal()
    out, vus = [], set()
    f = ANALYSE / "lancements.jsonl"
    if f.exists():
        for l in f.read_text().splitlines()[-60:][::-1]:
            try: x = json.loads(l)
            except Exception: continue
            if x.get("fin") != "failure": continue
            c = re.sub(r"\s+", " ", x.get("cause") or "")[:160]
            if QUOTA.search(c): continue
            cle = re.sub(r"[0-9]+", "#", c)[:50]
            if c and cle not in vus:
                vus.add(cle); out.append(f"échec de {x.get('atelier')} : {c}")
            if len(out) >= 2: break
    g = ANALYSE / "audit_regles.json"
    if g.exists():
        try:
            d = json.loads(g.read_text() or "{}")
            for regle, k in sorted(d.items(), key=lambda t: -(t[1] if isinstance(t[1], int) else 0))[:2]:
                out.append(f"défaut qui revient ({k} fois) : {regle}"[:200])
        except Exception: pass
    k = jour % len(MANQUES_FIXES)
    for i in range(n - len(out)):
        out.append(MANQUES_FIXES[(k + i) % len(MANQUES_FIXES)])
    return out[:n]


def _json(prompt, **kw):
    from . import llm
    t, _ = llm.demander([{"role": "user", "content": prompt}], json_attendu=True, forts_seulement=False, temperature=0.2, **kw)
    return json.loads(re.search(r"[\[{].*[\]}]", t, re.S).group(0))


def requetes(manque):
    try:
        r = _json("Un bot Python (ffmpeg, GitHub Actions gratuit, Shorts YouTube) est bloqué ou limité par : " + manque +
                  "\nDonne 2 requêtes courtes EN ANGLAIS (2 à 4 mots) pour trouver sur GitHub un outil libre qui contourne "
                  'ce blocage. Réponds en JSON : {"q": ["...", "..."]}')
        return [q for q in r.get("q", []) if isinstance(q, str)][:2]
    except Exception as e:
        print("  requêtes impossibles :", str(e)[:100], flush=True); return []


def chercher(q, n=8):
    depuis = (datetime.date.today() - datetime.timedelta(days=270)).isoformat()
    r = subprocess.run(["gh", "api", "-X", "GET", "search/repositories", "-f", f"q={q} stars:>150 pushed:>{depuis}",
                        "-f", "sort=stars", "-f", "order=desc", "-f", f"per_page={n}"], capture_output=True, text=True)
    if r.returncode != 0: print("  gh :", r.stderr[:100], flush=True); return []
    time.sleep(2.1)
    return [{"r": x["full_name"], "s": x["stargazers_count"], "l": (x.get("license") or {}).get("spdx_id"),
             "p": (x.get("pushed_at") or "")[:10], "d": (x.get("description") or "")[:200]}
            for x in json.loads(r.stdout).get("items", []) if not x.get("archived")]


def trier(manque, repos):
    if not repos: return []
    try:
        r = _json("Manque du bot : " + manque + "\nDépôts GitHub candidats :\n" +
                  "\n".join(f"- {x['r']} ({x['s']}★, licence {x['l']}, MAJ {x['p']}) : {x['d']}" for x in repos) +
                  '\nGarde AU PLUS 2 dépôts réellement utiles ET de licence libre (MIT, Apache-2.0, BSD, MPL, GPL ok pour un outil externe), '
                  'ni payant ni service en ligne. ' + REGLES_TRI + ' Pour chacun : comment le brancher en une phrase. JSON : '
                  '{"gardes": [{"r": "owner/nom", "comment": "..."}]}')
        ok = {x["r"]: x for x in repos}
        gardes = [dict(ok[g["r"]], comment=str(g.get("comment", ""))[:260]) for g in r.get("gardes", []) if g.get("r") in ok]
        return [g for g in gardes if permise(g)][:2]
    except Exception as e:
        print("  tri impossible :", str(e)[:100], flush=True); return []


def tourner(envoyer=True):
    ANALYSE.mkdir(parents=True, exist_ok=True)
    etat_f = ANALYSE / "curiosite_etat.json"
    deja = set(json.loads(etat_f.read_text())) if etat_f.exists() else set()
    lignes, tops = [], []
    for m in manques():
        print("manque :", m, flush=True)
        trouves = []
        for q in requetes(m):
            trouves += [x for x in chercher(q) if x["r"] not in deja]
        uniques = [x for x in {x["r"]: x for x in trouves}.values() if permise(x)]
        gardes = trier(m, uniques)
        lignes.append(f"## {m}\n" + ("\n".join(f"- {g['r']} ({g['s']}★, {g['l']}) : {g['comment']}" for g in gardes) or "- rien de neuf"))
        for g in gardes: deja.add(g["r"]); tops.append((m, g))
    jour = datetime.date.today().isoformat()
    (ANALYSE / "curiosite.md").write_text(f"# Curiosité du bot, {jour}\n\n" + "\n\n".join(lignes) + "\n")
    etat_f.write_text(json.dumps(sorted(deja)[-400:]))
    if envoyer and tops:
        from . import passerelle
        msg = ("CURIOSITÉ DU JOUR : pistes trouvées sur GitHub pour contourner nos blocages. Donne ton avis en UNE ligne par piste "
               "(garder / rejeter / à tester, et pourquoi). " + " | ".join(f"{m[:60]} → {g['r']} : {g['comment'][:120]}" for m, g in tops[:3]))
        try: passerelle.ecrire("[BOT] " + msg)
        except Exception as e: print("  Doc injoignable :", str(e)[:100], flush=True)
    print(f"{len(tops)} pistes", flush=True)
