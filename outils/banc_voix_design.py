"""Banc local privé, sans appel TTS/ASR, sans production."""
import argparse
import hashlib
import json
import math
import re
import secrets
import subprocess
import tempfile
import unicodedata
from pathlib import Path

MODELES = {"qwen", "zonos", "moss-design"}
CODE = re.compile(r"[0-9a-f]{24}")
ID = re.compile(r"[A-Za-z0-9_-]{1,40}")


def mots(s):
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", s).casefold())


def distance(a, b):
    precedent = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        courant = [i]
        for j, y in enumerate(b, 1):
            courant.append(min(precedent[j] + 1, courant[-1] + 1,
                               precedent[j-1] + (x != y)))
        precedent = courant
    return precedent[-1]


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fichier(root, name):
    p = (root / name).resolve(strict=True)
    if not p.is_relative_to(root.resolve()) or not p.is_file():
        raise ValueError("audio hors du dossier privé")
    return p


def contraintes(lot):
    phase = lot["phase"]
    scripts = lot["scripts"]
    attendu, chaines = {"pilote": (6, 2), "validation": (24, 4)}[phase]
    if len(scripts) != attendu or len({s["chaine"] for s in scripts}) != chaines:
        raise ValueError("taille ou nombre de chaînes incorrect")
    if any(sum(s["chaine"] == c for s in scripts) != attendu // chaines
           for c in {s["chaine"] for s in scripts}):
        raise ValueError("lot déséquilibré")
    ids = [s["id"] for s in scripts]
    if len(set(ids)) != attendu or not all(ID.fullmatch(t) for t in ids):
        raise ValueError("ID invalide ou dupliqué")
    textes = [tuple(mots(s["dit"])) for s in scripts]
    if len(set(textes)) != attendu or not all(textes):
        raise ValueError("texte dit vide ou dupliqué")
    if any(not s["critiques"] or len(set(s["critiques"])) != len(s["critiques"])
           or not all(mots(c) for c in s["critiques"]) for s in scripts):
        raise ValueError("chaque script doit étiqueter ses entités critiques")
    profils = {}
    for s in scripts:
        p = s["voix"]
        n = 3 if phase == "pilote" else 1
        if (len(p) != n or len({c["profil"] for c in p}) != n
                or any(c["modele"] not in MODELES or not ID.fullmatch(c["profil"])
                       for c in p)):
            raise ValueError("casting non conforme")
        ensemble = {(c["profil"], c["modele"]) for c in p}
        if profils.setdefault(s["chaine"], ensemble) != ensemble:
            raise ValueError("profil ou moteur différent entre textes d’une chaîne")


FORMAT = "aformat=sample_rates=24000:channel_layouts=mono"


def sonie(p):
    r = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-i", str(p), "-map", "0:a:0",
         "-af", FORMAT + ",loudnorm=I=-19:TP=-1.5:LRA=7:print_format=json",
         "-f", "null", "-"], check=True, capture_output=True, text=True, timeout=90)
    blocs = re.findall(r"\{[^{}]+\}", r.stderr, re.S)
    if not blocs:
        raise ValueError("sonie non mesurable")
    d = json.loads(blocs[-1])
    vals = float(d["input_i"]), float(d["input_tp"])
    if not all(map(math.isfinite, vals)):
        raise ValueError("audio muet ou sonie non mesurable")
    return vals


def verifier_duree(p):
    t = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nk=1:nw=1", str(p)], text=True, timeout=30))
    if not 0.5 <= t <= 75:
        raise ValueError("durée hors limites")


def audio(src, dst, gain):
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                    "-i", str(src), "-map", "0:a:0", "-map_metadata", "-1",
                    "-af", f"{FORMAT},volume={gain:.4f}dB", "-ar", "24000",
                    "-ac", "1", "-c:a", "pcm_s16le", "-fflags", "+bitexact",
                    "-flags:a", "+bitexact", str(dst)], check=True, timeout=90)


def paire(a, b, sortie_a, sortie_b, mem=None):
    """Gain constant : ne pas avantager un extrait en modifiant sa prosodie."""
    mem = {} if mem is None else mem
    for p in (a, b):
        if p not in mem:
            verifier_duree(p)
            mem[p] = sonie(p)
    infos = (mem[a], mem[b])
    cible = min(-19., *(i - pic - 1.65 for i, pic in infos))
    if cible < -30.:
        raise ValueError("aucune cible commune intelligible sans écrêtage")
    for src, dst, (i, _) in zip((a, b), (sortie_a, sortie_b), infos):
        audio(src, dst, cible - i)
    sa, sb = sonie(sortie_a), sonie(sortie_b)
    if abs(sa[0] - sb[0]) > 1 or max(sa[1], sb[1]) > -1.40:
        raise ValueError("parité audio non vérifiée (sonie ou crête)")
    return {"A": sa, "B": sb, "cible": cible}


def write(p, d):
    with p.open("x", encoding="utf8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")


def preparer(lot, root, out):
    contraintes(lot)
    out.mkdir(mode=0o700)
    secret = []
    seen = set()
    mem = {}
    with tempfile.TemporaryDirectory(dir=out) as temp:
        tmp = Path(temp)
        packs = tmp / "ecoute"
        packs.mkdir()
        for s in lot["scripts"]:
            base = fichier(root, s["gemini"])
            for c in s["voix"]:
                cand = fichier(root, c["audio"])
                h = digest(cand)
                if h == digest(base) or h in seen:
                    raise ValueError("audio candidat identique ou réutilisé")
                seen.add(h)
                code = secrets.token_hex(12)
                a = secrets.randbelow(2) == 0
                premiere, seconde = (cand, base) if a else (base, cand)
                sonie_paire = paire(premiere, seconde, packs / f"{code}_A.wav",
                                    packs / f"{code}_B.wav", mem)
                secret.append({"code": code, "id": s["id"], "chaine": s["chaine"],
                               "profil": c["profil"], "modele": c["modele"],
                               "candidat": "A" if a else "B",
                               "dit": s["dit"], "critiques": s["critiques"],
                               "sonie": sonie_paire,
                               "hashes": {p: digest(packs / f"{code}_{p}.wav") for p in "AB"}})
        secrets.SystemRandom().shuffle(secret)
        write(packs / "ordre.json", [s["code"] for s in secret])
        write(tmp / "cle.json", {"phase": lot["phase"], "paires": secret})
        (tmp / "cle.json").chmod(0o600)
        (tmp / "cle.json").rename(out / "cle.json")
        packs.rename(out / "ecoute")
    return len(secret)


def noter(cle, votes, ecoute):
    paires = cle["paires"]
    n = {"pilote": 18, "validation": 24}[cle["phase"]]
    codes = {s["code"] for s in paires}
    if len(paires) != n or len(codes) != n or set(votes) != codes:
        raise ValueError("votes ou clé incomplets")
    if cle["phase"] == "validation" and len({s["id"] for s in paires}) != 24:
        raise ValueError("24 scripts distincts requis")
    resultats = {}
    for s in paires:
        code = s["code"]
        if not CODE.fullmatch(code):
            raise ValueError("code invalide")
        for p in "AB":
            if digest(fichier(ecoute, f"{code}_{p}.wav")) != s["hashes"][p]:
                raise ValueError("audio modifié après aveuglement")
        v = votes[code]
        if v["pref"] not in {"A", "B", "egal"}:
            raise ValueError("vote non valide")
        a = s["candidat"]
        if a not in "AB" or len(a) != 1:
            raise ValueError("clé A/B invalide")
        avis, reference = v[a], v["B" if a == "A" else "A"]
        for cote in (avis, reference):
            if not cote["asr"].strip() or set(cote["critiques"]) != set(s["critiques"]):
                raise ValueError("transcription ou contrôle critique incomplet")
            if any(type(t) is not bool for t in cote["critiques"].values()):
                raise ValueError("contrôle critique non booléen")
        ref = mots(s["dit"])
        if not ref:
            raise ValueError("référence vide")
        for k in ("ensemble", s["chaine"], f'{s["chaine"]}/{s["profil"]}'):
            b = resultats.setdefault(k, dict(n=0, gagne=0, egal=0, a_corriger=0,
                                             erreurs=0, erreurs_reference=0, critiques_reference=0, mots=0))
            b["n"] += 1
            b["gagne"] += v["pref"] == a
            b["egal"] += v["pref"] == "egal"
            b["a_corriger"] += sum(not t for t in avis["critiques"].values())
            b["erreurs"] += distance(ref, mots(avis["asr"]))
            b["erreurs_reference"] += distance(ref, mots(reference["asr"]))
            b["critiques_reference"] += sum(not t for t in reference["critiques"].values())
            b["mots"] += len(ref)
    for b in resultats.values():
        b["preference"] = b["gagne"] / b["n"]
        b["wer"] = b["erreurs"] / b["mots"]
        b["wer_reference"] = b["erreurs_reference"] / b["mots"]
        b["seuil"] = b["preference"] >= .70 and b["wer"] <= .05 and not b["a_corriger"]
    return {"groupes": resultats, "seuil_lot": cle["phase"] == "validation"
            and all(b["seuil"] for k, b in resultats.items() if "/" not in k),
            "publication_autorisee": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["preparer", "noter"])
    p.add_argument("json", type=Path)
    p.add_argument("second", type=Path, help="racine des WAV ou JSON de votes")
    p.add_argument("troisieme", type=Path, help="sortie neuve ou dossier ecoute")
    a = p.parse_args()
    d = json.loads(a.json.read_text())
    print(json.dumps(preparer(d, a.second, a.troisieme) if a.action == "preparer"
                     else noter(d, json.loads(a.second.read_text()), a.troisieme),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
