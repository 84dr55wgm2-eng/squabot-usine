"""Bande son fabriquée sans aucun fichier : nappe musicale selon le thème, impacts sur les tampons,
musique qui baisse sous la voix, volume au standard des réseaux (-14 LUFS)."""
import subprocess
import numpy as np, soundfile as sf

NOTES = {"nappe-sombre": [55, 55.4, 82.4, 110.2], "pulsation-synthe": [73.4, 110, 146.8, 220],
         "tension-legere": [65.4, 98, 130.8, 196]}


def choisir_musique(humeur, graine, eviter=()):
    """Morceau du catalogue (musiques.yaml) pour cette humeur (ou liste d'humeurs), téléchargé une fois.
    `eviter` : crédits des dernières vidéos de la chaîne, jamais repris tant qu'il reste d'autres morceaux
    (créateur, 02/12 : « toujours la même musique »). Renvoie (chemin, crédit) ou (None, None)."""
    import hashlib, urllib.request, yaml
    from . import config, modeles
    tout = yaml.safe_load((config.RACINE / "musiques.yaml").read_text())
    cat = [m for h in ([humeur] if isinstance(humeur, str) else humeur) for m in (tout.get(h) or [])]
    if not cat: return None, None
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


def mixer(voix_wav, sortie, duree, impacts, musique="nappe-sombre", resolution=None, fichier_musique=None, coupes=()):
    v, sr = sf.read(voix_wav)
    if v.ndim > 1: v = v.mean(1)
    actif = v[np.abs(v) > 0.01]                                      # la voix d'abord : niveau fixe, quel que soit le moteur
    rms_voix = float(np.sqrt(np.mean(actif ** 2))) if len(actif) else 0.1
    v = v * (0.12 / (rms_voix + 1e-9))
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
            m *= (0.045 - 0.02 * parle) * np.clip(t / 0.6, 0, 1) * np.clip((duree - t) / 1.8, 0, 1)
            nappe = m
    coups = np.zeros(n)
    for s in impacts:
        i = int(s * sr); L = min(int(0.6 * sr), n - i)
        if L <= 0: continue
        k = np.arange(L) / sr
        coups[i:i + L] += (np.sin(2 * np.pi * (90 * np.exp(-k * 8) + 38) * k) * np.exp(-k * 7)
                           + np.random.default_rng(i).standard_normal(L) * np.exp(-k * 45) * 0.5) * 0.55
    # « whoosh » discret à chaque changement de plan (recette des Shorts viraux) : souffle filtré qui monte puis s'éteint
    for j, c in enumerate(coupes):
        if any(abs(c - s) < 0.4 for s in impacts): continue        # déjà un impact à cet endroit
        L = int(0.32 * sr); i = max(0, int((c - 0.16) * sr)); L = min(L, n - i)
        if L <= 0: continue
        k = np.arange(L) / L
        bruit = np.random.default_rng(1000 + j).standard_normal(L)
        largeur = int(6 + 40 * (1 - k.mean()))
        bruit = np.convolve(bruit, np.ones(largeur) / largeur, "same")         # souffle doux (passe-bas)
        coups[i:i + L] += bruit * np.sin(np.pi * k) ** 2 * 0.6     # ≈ -11 dB sous la voix
    vv = np.pad(v, (0, max(0, n - len(v))))[:n]
    enveloppe = np.convolve(np.abs(vv), np.ones(2400) / 2400, "same")
    parle = np.clip(enveloppe / 0.04, 0, 1)                          # 1 quand la voix parle
    lisse = np.convolve(parle, np.ones(int(0.25 * sr)) / int(0.25 * sr), "same")
    mix = vv + nappe * (1 - 0.6 * lisse) + coups * 0.6               # la musique s'efface encore sous les phrases
    mix = mix / (np.max(np.abs(mix)) + 1e-9) * 0.89
    tmp = str(sortie) + ".brut.wav"
    sf.write(tmp, np.stack([mix, mix], 1), sr)
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", tmp, "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000", str(sortie)], check=True)
