"""M1-05b. Banc privé : préparation aveugle, contrôle CPU et export strict."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import time

from banc_juges import evaluer

GRAINE = "M1-05-20261213"
CONSIGNE = (
    "Tu contrôles un short avant publication. Les images échantillonnées couvrent le clip dans l'ordre. "
    "Un problème grave matériellement observable exige une correction ou un rejet. "
    "Ne fabrique pas de preuve ; pas d'avis sur l'audio absent, les droits, l'identité ou le sujet attendu. "
    'Réponds uniquement en JSON : {"rejete": true} ou {"rejete": false}.'
)
JUGES = {
    "controle": "contrôle local CPU, vidéo et audio, sans l'IA ni les métadonnées éditoriales",
    "qwen4": "Qwen4 GGUF, 12 images réparties sur la durée, sans audio",
    "moss": "MOSS-VL-Realtime-NF4 : adaptateur et exécution 24 Go non validés",
    "onestreamer": "OneStreamer-4B : shards publics listés, téléchargement complet et adaptateur non validés",
}


def lire(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def sauver(p, objet):
    p = Path(p)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(objet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)


def empreinte(p):
    with Path(p).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def pilote(m):
    if m.get("graine") != GRAINE:
        raise ValueError("Mauvaise graine")
    ids = m["pilote_ids"]
    if len(ids) != 20 or len(set(ids)) != 20 or any(type(i) is not int for i in ids):
        raise ValueError("Il faut les 20 numéros distincts du pilote")
    lignes = [r for r in m["clips"] if r["n"] in ids]
    if len(lignes) != 20 or {r["n"] for r in lignes} != set(ids):
        raise ValueError("Pilote incohérent")
    # Aucune catégorie de défaut notée tant que le corpus ne la documente pas complètement.
    return sorted(lignes, key=lambda r: hashlib.sha256(f"{GRAINE}|aveugle|{r['n']}".encode()).digest())


def preparer(manifeste, inventaire, racine, sortie):
    lignes = pilote(manifeste)
    medias = {x["n"]: x for x in inventaire}
    if len(inventaire) != 20 or set(medias) != {r["n"] for r in lignes}:
        raise ValueError("Inventaire incomplet ou doublonné")
    racine = Path(racine).resolve()
    plan = []
    for i, r in enumerate(lignes, 1):
        x = medias[r["n"]]
        p = (racine / x["fichier"]).resolve(strict=True)
        if not p.is_relative_to(racine) or p.suffix.lower() != ".mp4" or not p.is_file():
            raise ValueError(f"Média non admissible pour le numéro {r['n']}")
        sha = empreinte(p)
        if sha != x["sha256"]:
            raise ValueError(f"Empreinte différente pour le numéro {r['n']}")
        if r["verdict"] not in {"publier", "refabriquer", "jeter"}:
            raise ValueError("Verdict de référence inconnu")
        plan.append((f"clip-{i:02d}", p, sha, r))
    if len({p[2] for p in plan}) != 20:
        raise ValueError("Deux numéros partagent le même fichier")
    sortie = Path(sortie)
    sortie.mkdir(mode=0o700, parents=True, exist_ok=False)
    (sortie / "clips").mkdir(mode=0o700)
    ref = {"defauts": ["non_evalue"], "clips": []}
    index = []
    for identifiant, source, sha, r in plan:
        destination = sortie / "clips" / (identifiant + ".mp4")
        shutil.copyfile(source, destination)
        if empreinte(destination) != sha:
            raise ValueError("Copie modifiée pendant la préparation")
        rejet = r["verdict"] != "publier"
        ref["clips"].append({
            "id": identifiant, "defauts": [], "rejet_justifie": rejet,
            "proteger_du_faux_rejet": not rejet,
            "rejet_critique": rejet and r["verdict"] == "jeter" and str(r["grav"]).startswith("oui"),
        })
        index.append({"id": identifiant, "n": r["n"], "sha256": sha})
    sauver(sortie / "reference-privee.json", ref)
    sauver(sortie / "index-prive.json", index)


def duree(media):
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration",
         "-of", "default=nw=1:nk=1", str(media)],
        check=True, capture_output=True, text=True, timeout=15,
    )
    d = float(res.stdout.strip())
    if not 0 < d < 180:
        raise ValueError("Durée du flux vidéo invalide ou hors limite")
    return d


def images(media):
    d = duree(media)
    resultat = []
    for i in range(12):
        t = d * (i + .5) / 12
        r = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.6f}", "-i", str(media), "-map", "0:v:0",
             "-an", "-frames:v", "1", "-vf", "scale=448:448:force_original_aspect_ratio=decrease:force_divisible_by=2",
             "-q:v", "3", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"],
            check=True, capture_output=True, timeout=12,
        )
        if not r.stdout.startswith(b"\xff\xd8"):
            raise ValueError("Une image manque à l'échantillon")
        resultat.append((round(t, 3), r.stdout))
    return resultat


def verdict(texte):
    objet = json.loads(texte, object_pairs_hook=_cles_uniques)
    if type(objet) is not dict or set(objet) != {"rejete"} or type(objet["rejete"]) is not bool:
        raise ValueError("Le modèle n'a pas rendu un verdict JSON strict")
    return objet["rejete"]


def _cles_uniques(paires):
    d = dict(paires)
    if len(paires) != len(d):
        raise ValueError("Clé dupliquée")
    return d


def export(juge, resultats, usage=None):
    if len(resultats) != 20 or set(resultats) != {f"clip-{i:02d}" for i in range(1, 21)}:
        raise ValueError("Le lot est incomplet ; aucun score")
    if any(type(x) is not bool for x in resultats.values()):
        raise ValueError("Un résultat n'est pas une décision")
    return {
        "juge": juge, "modalite": JUGES[juge], "cout": None, "usage_mesure": usage,
        "releves": [{"id": k, "defauts": [], "rejete": v} for k, v in sorted(resultats.items())],
    }


def controle(sortie):
    from squabot.controle import controler, GRAVE

    debut = time.monotonic()
    results, details = {}, {}
    for p in sorted((sortie / "clips").glob("clip-*.mp4")):
        duree(p)
        t = time.monotonic()
        r = controler({"theme": "__banc_aveugle__"}, p, ia=False)
        details[p.stem] = {"secondes_cpu_mur": round(time.monotonic() - t, 3),
                           "problemes": len(r["problemes"])}
        results[p.stem] = any(x["gravite"] == GRAVE for x in r["problemes"])
    return export("controle", results, {"batch_secondes_mur": round(time.monotonic() - debut, 3), "clips": details})


def point(sortie, nom, action):
    try:
        sauver(sortie / (nom + ".json"), action())
        return {"etat": "testé"}
    except Exception as exc:
        # Ne pas journaliser les traces, les lectures privées ou la sortie du modèle.
        code = str(exc) if isinstance(exc, Indisponible) else type(exc).__name__
        return {"etat": "non testé", "raison": code}


class Indisponible(Exception):
    pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pilote", required=True, type=Path)
    ap.add_argument("--inventaire", required=True, type=Path)
    ap.add_argument("--medias", required=True, type=Path)
    ap.add_argument("--sortie", required=True, type=Path)
    ap.add_argument("--qwen", action="store_true")
    a = ap.parse_args()
    preparer(lire(a.pilote), lire(a.inventaire), a.medias, a.sortie)
    etats = {"controle": point(a.sortie, "controle", lambda: controle(a.sortie))}
    if a.qwen:
        def qwen():
            from calcul.modal_banc_juges import executer
            p = sorted((a.sortie / "clips").glob("clip-*.mp4"))
            lot = {f.stem: images(f) for f in p}
            rep = executer(lot, CONSIGNE)
            sauver(a.sortie / "qwen4-technique.json", rep["mesures"])
            if rep["etat"] != "ok":
                raise Indisponible(rep["etat"])
            return export("qwen4", {k: verdict(v) for k, v in rep["reponses"].items()}, rep["mesures"])
        etats["qwen4"] = point(a.sortie, "qwen4", qwen)
    else:
        etats["qwen4"] = {"etat": "non testé", "raison": "GPU non autorisé pour ce lancement"}
    for nom in ("moss", "onestreamer"):
        etats[nom] = {"etat": "non testé", "raison": JUGES[nom]}
    sauver(a.sortie / "etats.json", etats)
    reference = lire(a.sortie / "reference-privee.json")
    b = evaluer(reference, [lire(a.sortie / (j + ".json")) for j, e in etats.items() if e["etat"] == "testé"])
    for score in b["juges"].values():
        del score["par_defaut"]
    sauver(a.sortie / "scores-decisions-prives.json", b)


if __name__ == "__main__":
    main()
