"""Bande son fabriquée sans aucun fichier : nappe musicale selon le thème, impacts sur les tampons,
musique qui baisse sous la voix, volume au standard des réseaux (-14 LUFS)."""
import subprocess
from pathlib import Path
import numpy as np, soundfile as sf

VOIX_RMS = 0.12              # niveau fixe de la voix au mixage
GAIN_BRUITAGES = 0.9         # 14/12 (Gemini, la chaîne foot : bruitages inaudibles) : 0,6 avant
MUSIQUE_SOUS_VOIX, MUSIQUE_PAUSE = 0.011, 0.026     # 07/12 (créateur : « trop forte ») ; 14/12 : baissée UNE fois = -21 dB (avant encore x0,4 = -29 dB)     # 06/12 puis 07/12 (créateur : « la musique est trop forte » ; viraux : musique faible)
NOTES = {"nappe-sombre": [55, 55.4, 82.4, 110.2], "pulsation-synthe": [73.4, 110, 146.8, 220],
         "tension-legere": [65.4, 98, 130.8, 196]}


def choisir_musique(humeur, graine, eviter=(), compte=None):
    """Morceau du catalogue (musiques.yaml) pour cette humeur (ou liste d'humeurs), téléchargé une fois.
    `eviter` : crédits des dernières vidéos de la chaîne, jamais repris tant qu'il reste d'autres morceaux
    (créateur, 02/12 : « toujours la même musique »). Renvoie (chemin, crédit) ou (None, None)."""
    import hashlib, json, urllib.request, yaml
    from . import config, modeles
    tout = yaml.safe_load((config.RACINE / "musiques.yaml").read_text())
    cat = [m for h in ([humeur] if isinstance(humeur, str) else humeur) for m in (tout.get(h) or [])]
    if not cat: return None, None
    # 07/12 (leçon banque-libre-triee) : les morceaux que Gemini a notés < 6 pour la chaîne (écoute unique, clé gratuite)
    # ne sont plus tirés, tant qu'il en reste de bons
    if compte:
        try:
            notes = json.loads((config.RACINE / "data" / "analyse" / "musiques_notes.json").read_text())
            bons = [m for m in cat if (notes.get(str(m["id"]), {}).get(compte) or {}).get("note", 10) >= 6]
            cat = bons or cat
        except Exception: pass
    frais = [m for m in cat if not any(f"« {m['titre']} »" in str(e) for e in eviter)]
    cat = frais or cat
    m = cat[int(hashlib.md5(graine.encode()).hexdigest(), 16) % len(cat)]
    f = modeles.CACHE / "musique" / f"mixkit-{m['id']}.mp3"
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        if not f.exists():
            urllib.request.urlretrieve(f"https://assets.mixkit.co/music/{m['id']}/{m['id']}.mp3", f)
        return str(f), f"Musique : « {m['titre']} » par {m['artiste']} (Mixkit)"
    except Exception as e:
        print("  musique indisponible :", e, flush=True); return None, None


def lire_audio(chemin, sr):
    a = np.frombuffer(subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(chemin), "-f", "f32le", "-ac", "1",
                                      "-ar", str(sr), "-"], capture_output=True).stdout, np.float32)
    return a.astype(np.float64)


SFX = Path(__file__).resolve().parent.parent / "sons" / "sfx"


KIT = SFX.parent / "kit"      # 07/12 : SFX Kit de Wyzowl (CC0, 320 sons, avec l'instant exact où chaque son doit tomber)
GAIN_KIT = 2.0               # le kit est calé à -20,5 LUFS (effet moyen) : ×2 ≈ le niveau de nos anciens bruitages
_CAT = {}


def kit(nom=None):
    """Fiche du son du kit (catalogue.json : catégorie, usage, sync_at, sous_voix_db) ; sans nom : tout le catalogue."""
    if not _CAT:
        import json
        try: _CAT.update({x["id"]: x for x in json.loads((KIT / "catalogue.json").read_text())["sons"]})
        except Exception: pass
    return _CAT if nom is None else _CAT.get(nom)


def sfx(nom, sr, hauteur=1.0):
    """Vrai bruitage (Pixabay, licence libre) en mono, crête à 1 ; None s'il manque. `hauteur` > 1 : plus aigu et plus court.
    Son du kit : niveau du kit gardé (les intensités soft/hard restent distinctes)."""
    f = SFX / f"{nom}.mp3"
    if not f.exists():
        f = KIT / f"{nom}.mp3"
        if not f.exists(): return None
        a = lire_audio(f, int(sr / hauteur))
        return a * GAIN_KIT if len(a) else None
    a = lire_audio(f, int(sr / hauteur))
    return a / (np.max(np.abs(a)) + 1e-9) if len(a) else None


def poser(piste, son, debut_s, sr, gain):
    i = int(debut_s * sr)
    if son is None or i >= len(piste): return False
    j0 = max(0, -i); i = max(0, i); L = min(len(son) - j0, len(piste) - i)
    if L > 0: piste[i:i + L] += son[j0:j0 + L] * gain
    return L > 0


def poser_bruit(piste, t, nom, gain, sr):
    k = kit(nom) or {}
    g = gain * (10 ** ((k.get("sous_voix_db") or 0) / 20)) if k else gain
    return poser(piste, sfx(nom, sr), t - float(k.get("sync_at", 0.03)), sr, g)


def mixer(voix_wav, sortie, duree, impacts, musique="nappe-sombre", resolution=None, fichier_musique=None, coupes=(), bruits=(),
          gain_musique=1.0):
    v, sr = sf.read(voix_wav)
    if v.ndim > 1: v = v.mean(1)
    actif = v[np.abs(v) > 0.01]                                      # la voix d'abord : niveau fixe, quel que soit le moteur
    rms_voix = float(np.sqrt(np.mean(actif ** 2))) if len(actif) else 0.1
    v = v * (VOIX_RMS / (rms_voix + 1e-9))
    v = np.clip(v, -0.98, 0.98)
    n = int(duree * sr); t = np.arange(n) / sr
    freqs = NOTES.get(musique, NOTES["nappe-sombre"])
    nappe = sum(np.sin(2 * np.pi * f * t + np.sin(2 * np.pi * 0.13 * t * k)) for k, f in enumerate(freqs)) / len(freqs)
    if musique == "pulsation-synthe":
        nappe *= 0.6 + 0.4 * (np.sin(2 * np.pi * 2 * t) > 0)       # battement à 120 bpm
    if resolution is not None:                                       # accord final qui résout
        r = np.clip((t - resolution) / 1.5, 0, 1)
        nappe = nappe * (1 - r) + r * sum(np.sin(2 * np.pi * f * 1.19 * t) for f in freqs) / len(freqs)
    nappe *= np.clip(t / 2, 0, 1) * (0.6 + 0.4 * t / duree) * 0.16 * np.clip((duree - t) / 0.8, 0, 1)
    vraie_musique = False
    if fichier_musique:
        m = lire_audio(fichier_musique, sr)
        if len(m) > sr:
            depart = int(min(len(m) * 0.08, 6 * sr))            # saute l'intro souvent vide
            m = m[depart:]
            while len(m) < n: m = np.concatenate([m, m])
            m = m[:n] / (np.sqrt(np.mean(m[:n] ** 2)) + 1e-9)
            # 04/12 (créateur : « musique d'enterrement ») : plus de nappe synthétique sombre sous la musique ; la musique
            # monte (≈ -13 dB sous la voix) et remonte encore dans les pauses de la voix (ducking), pour garder l'énergie.
            w = int(0.25 * sr); env = np.convolve(np.abs(v[:n]) if len(v) >= n else np.pad(np.abs(v), (0, n - len(v))),
                                                  np.ones(w) / w, mode="same")
            parle = np.clip(env / 0.03, 0, 1)
            # 06/12 (leçon public-le-son-de-la-musique-trop-fort : « musique trop fort et ta voix pas assez ») : sous la
            # voix, la musique descend à ≈ -18 dB (0,017) ; elle ne remonte que dans les vraies pauses
            m *= (MUSIQUE_PAUSE - (MUSIQUE_PAUSE - MUSIQUE_SOUS_VOIX) * parle) * np.clip(t / 0.6, 0, 1) * np.clip((duree - t) / 1.8, 0, 1)
            m *= gain_musique                    # 07/12 : retouche du monteur Gemini (« musique trop forte / trop basse »)
            nappe = m; vraie_musique = True
    coups = np.zeros(n)
    # 04/12 (plan qualité, lot 1) : de VRAIS bruitages (Pixabay) au lieu des sons synthétiques : impact grave sur le mot fort,
    # montée (riser) dans les 2,5 s qui le précèdent, whoosh à chaque changement de plan
    boum = [sfx("impact-bass-1", sr), sfx("impact-bass-2", sr)]; monte = sfx("riser", sr)
    whoosh = [sfx("whoosh", sr), sfx("whoosh", sr, 1.18)]
    for j, s in enumerate(impacts):
        if monte is not None and j == 0 and s > 3:        # une seule montée : avant le premier mot fort
            fin = monte[int(0.8 * sr):int(3.3 * sr)]       # le fichier culmine vers 3,3 s puis s'éteint
            poser(coups, fin * np.linspace(0.3, 1, len(fin)), s - len(fin) / sr, sr, 0.22)
        if poser(coups, boum[j % 2], s - 0.02, sr, 0.5): continue
        i = int(s * sr); L = min(int(0.6 * sr), n - i)
        if L <= 0: continue
        k = np.arange(L) / sr
        coups[i:i + L] += (np.sin(2 * np.pi * (90 * np.exp(-k * 8) + 38) * k) * np.exp(-k * 7)
                           + np.random.default_rng(i).standard_normal(L) * np.exp(-k * 45) * 0.5) * 0.55
    # « whoosh » discret à chaque changement de plan (recette des Shorts viraux) : souffle filtré qui monte puis s'éteint
    # 07/12 (créateur : « des bruitages sur les transitions ») : chaque sorte de transition a son bruitage du kit
    assortis = {"glitch": "digital-glitch-clear", "pixel": "digital-glitch-subtle", "whip": "swipe-fast-firm",
                "glisse": "swipe-fast-soft", "zoomin": "move-zoom-in", "zoom": "move-zoom-in",
                "flash": "mechanical-shutter-light", "brulure": "reverse-whoosh-short-soft"}
    for j, c in enumerate(coupes):
        c, sorte = c if isinstance(c, (tuple, list)) else (c, None)
        if any(abs(c - s) < 0.4 for s in impacts): continue        # déjà un impact à cet endroit
        if sorte in assortis and (b := sfx(assortis[sorte], sr)) is not None:
            k = kit(assortis[sorte]) or {}
            poser(coups, b, c - float(k.get("sync_at") or 0), sr, 0.5 * 10 ** ((k.get("sous_voix_db") or 0) / 20)); continue
        if whoosh[j % 2] is not None:                  # le souffle culmine sur la coupe (≈ 0,2 s dans le fichier)
            poser(coups, whoosh[j % 2], c - 0.16, sr, 0.32); continue
        L = int(0.32 * sr); i = max(0, int((c - 0.16) * sr)); L = min(L, n - i)
        if L <= 0: continue
        k = np.arange(L) / L
        bruit = np.random.default_rng(1000 + j).standard_normal(L)
        largeur = int(6 + 40 * (1 - k.mean()))
        bruit = np.convolve(bruit, np.ones(largeur) / largeur, "same")         # souffle doux (passe-bas)
        coups[i:i + L] += bruit * np.sin(np.pi * k) ** 2 * 0.6     # ≈ -11 dB sous la voix
    # bruitage d'action calé sur son mot (CC0, sons/sfx) : la pièce sur « paie », la porte de cellule sur « Alcatraz »…
    for t, nom, gain in bruits:
        if not poser_bruit(coups, t, nom, gain, sr): print(f"  bruitage « {nom} » absent", flush=True)
    vv = np.pad(v, (0, max(0, n - len(v))))[:n]
    enveloppe = np.convolve(np.abs(vv), np.ones(2400) / 2400, "same")
    parle = np.clip(enveloppe / 0.04, 0, 1)                          # 1 quand la voix parle
    lisse = np.convolve(parle, np.ones(int(0.25 * sr)) / int(0.25 * sr), "same")
    # 14/12 (leçon musique-pas-baissee-deux-fois) : la vraie musique est déjà baissée sous la voix plus haut ; seule la
    # nappe synthétique s'efface encore sous les phrases
    fond = nappe if vraie_musique else nappe * (1 - 0.6 * lisse)
    mix = vv + fond + coups * GAIN_BRUITAGES
    mix = mix / (np.max(np.abs(mix)) + 1e-9) * 0.89
    tmp = str(sortie) + ".brut.wav"
    sf.write(tmp, np.stack([mix, mix], 1), sr)
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", tmp, "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000", str(sortie)], check=True)
