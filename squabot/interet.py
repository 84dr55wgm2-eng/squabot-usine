"""Note d'intérêt seconde par seconde d'un clip : où ça devient intéressant, quel passage prendre.

Signaux (tous gratuits, CPU) :
- événements sonores (SenseVoice) : rires, applaudissements, pleurs, acclamations, émotion de la voix ;
- son : pics d'énergie par rapport au reste du clip (foule qui hurle, rire, cri, impact) ;
- mouvement : différence entre images successives (action) ;
- coupes : un changement de plan annonce souvent l'action ou le ralenti ;
- mots forts dans les paroles et les textes à l'écran (but, essai, record, wow…), score affiché ;
- « Moments les plus revus » de YouTube (champ `heatmap` de yt-dlp) quand la source est sur YouTube : le public a voté.
Sortie : courbe 0-1 par seconde et les 3 meilleurs passages (4 à 10 s) avec le pourquoi. Le rédacteur ne reçoit plus
toute la planche à décortiquer : il sait où regarder (moins de jetons, le bon moment montré)."""
import json, re, subprocess
import numpy as np

FORTS = re.compile(r"\b(but|goal|essai|try|record|incroyable|wow|oh+|non+|quoi|mdr|haha+|ptdr|omg|what|crazy|insane|"
                   r"knock ?out|ko|victoire|champion|penalty|carton|fail|boom|regarde[zs]?|look|attention)\b", re.I)


def _norm(x):
    x = np.asarray(x, dtype=float)
    if x.size == 0 or np.nanmax(x) - np.nanmin(x) < 1e-9: return np.zeros_like(x)
    lo, hi = np.percentile(x, 10), np.percentile(x, 98)
    return np.clip((x - lo) / max(hi - lo, 1e-9), 0, 1)


def son_par_seconde(son, sr=16000):
    n = int(len(son) / sr)
    if n < 1: return np.zeros(0)
    rms = np.array([np.sqrt(np.mean(son[i * sr:(i + 1) * sr] ** 2) + 1e-12) for i in range(n)])
    db = 20 * np.log10(rms + 1e-9)
    return _norm(db - np.median(db))


def mouvement_flux(mp4, duree, larg=96, haut=54):
    """12/12 : le mouvement par seconde lu EN FLUX (ffmpeg, 2 images/s, 96×54 en gris) au lieu de deux sauts par seconde
    dans la vidéo : 5,7 s au lieu de 16,2 s pour 4 min de 720p (mesuré). Même mesure : écart moyen entre images voisines,
    (s - 0,5 → s) et (s → s + 0,5)."""
    n = max(1, int(duree))
    p = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(mp4), "-vf", f"fps=2,scale={larg}:{haut},format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, timeout=max(180, int(duree)))
    if p.returncode or not p.stdout: raise RuntimeError("ffmpeg : " + p.stderr.decode(errors="replace")[-120:])
    im = np.frombuffer(p.stdout, np.uint8)
    k = len(im) // (larg * haut)
    if k < 2: raise RuntimeError("moins de deux images lues")
    im = im[:k * larg * haut].reshape(k, haut, larg).astype(np.float32)
    d = np.abs(np.diff(im, axis=0)).mean(axis=(1, 2))
    out = np.zeros(n)
    for s in range(n):
        v = d[max(0, 2 * s - 1): 2 * s + 1]
        out[s] = float(v.mean()) if len(v) else 0.0
    return out


def mouvement_par_seconde(mp4, duree):
    try: return _norm(mouvement_flux(mp4, duree))
    except Exception as e: print("  mouvement en flux impossible, lecture image par image :", str(e)[:90], flush=True)
    import cv2
    cap = cv2.VideoCapture(mp4); out = []; prec = None
    for s in range(int(duree)):
        vals = []
        for frac in (0.0, 0.5):
            cap.set(cv2.CAP_PROP_POS_MSEC, (s + frac) * 1000); ok, fr = cap.read()
            if not ok: continue
            g = cv2.cvtColor(cv2.resize(fr, (160, 90)), cv2.COLOR_BGR2GRAY).astype(np.float32)
            if prec is not None: vals.append(float(np.mean(np.abs(g - prec))))
            prec = g
        out.append(np.mean(vals) if vals else 0.0)
    cap.release()
    return _norm(out)


EVENEMENTS = {"Laughter": "rires", "Applause": "applaudissements", "Cry": "pleurs", "Cheer": "acclamations",
              "Sneeze": None, "Cough": None, "Breath": None, "BGM": None, "Speech": None}
EMOTIONS = {"HAPPY": "joie", "ANGRY": "colère", "SURPRISED": "surprise", "FEARFUL": "peur", "DISGUSTED": "dégoût"}
_SV = []


def evenements_son(son, sr=16000, pas=2):
    """Événements sonores par tranche de 2 s (SenseVoice, k2-fsa/sherpa-onnx, Apache/MIT, CPU) :
    rires, applaudissements, pleurs, acclamations + émotion de la voix. → ([0-1 par seconde], {seconde: raison}).
    Modèle attendu dans $SENSEVOICE_DIR (sinon ~/.cache/squabot/sensevoice) ; absent → rien (le reste marche)."""
    import os, glob
    n = int(len(son) / sr); note, raisons = np.zeros(n), {}
    try:
        if not _SV:
            import sherpa_onnx
            d = os.environ.get("SENSEVOICE_DIR") or os.path.expanduser("~/.cache/squabot/sensevoice")
            m = (glob.glob(f"{d}/**/model.int8.onnx", recursive=True) or [None])[0]
            if not m: _SV.append(None); return note, raisons
            _SV.append(sherpa_onnx.OfflineRecognizer.from_sense_voice(model=m, tokens=os.path.join(os.path.dirname(m), "tokens.txt"),
                                                                      use_itn=False, language="auto"))
        r = _SV[0]
        if r is None: return note, raisons
        for i in range(0, n, pas):
            st = r.create_stream(); st.accept_waveform(sr, np.asarray(son[i * sr:(i + pas) * sr], dtype=np.float32))
            r.decode_stream(st); res = st.result
            ev = EVENEMENTS.get((res.event or "").strip("<|>")); emo = EMOTIONS.get((res.emotion or "").strip("<|>"))
            v = 1.0 if ev else 0.6 if emo else 0.0
            if v:
                note[i:i + pas] = v; raisons[i] = ev or f"voix : {emo}"
    except Exception as e:
        print("  SenseVoice :", str(e)[:120], flush=True)
    return note, raisons


def heatmap_youtube(url):
    """Courbe des « moments les plus revus » (YouTube) via yt-dlp -j ; None si absente."""
    if not re.search(r"youtu\.?be", url or ""): return None
    try:
        r = subprocess.run(["yt-dlp", "-j", "--no-warnings", "--skip-download", url], capture_output=True, text=True, timeout=120)
        h = json.loads(r.stdout).get("heatmap")
        return [(p["start_time"], p["end_time"], p["value"]) for p in h] if h else None
    except Exception as e:
        print("  heatmap :", str(e)[:100], flush=True); return None


def calculer(mp4, duree, son=None, paroles=(), coupes=(), textes=(), url=None):
    n = max(1, int(duree))
    a = son_par_seconde(son) if son is not None else np.zeros(n)
    m = mouvement_par_seconde(mp4, duree)
    a = np.pad(a, (0, max(0, n - len(a))))[:n]; m = np.pad(m, (0, max(0, n - len(m))))[:n]
    c = np.zeros(n)
    for t in coupes or []:
        i = int(t)
        if i < n: c[i] = 1.0
    c = np.convolve(c, [0.3, 1, 0.5], mode="same").clip(0, 1)
    k = np.zeros(n); pourquoi = {}
    for p in paroles or []:
        if p.get("texte") and FORTS.search(p["texte"]):
            for i in range(int(p.get("de", 0)), min(n, int(p.get("a", 0)) + 1)): k[i] = 1; pourquoi[i] = f"« {p['texte'][:40]} »"
    for t in textes or []:
        i = int(t.get("t", 0))
        if i < n and (t.get("score") or FORTS.search(t.get("texte", ""))): k[i] = max(k[i], 0.8); pourquoi.setdefault(i, f"écran « {t['texte'][:30]} »")
    ev, ev_raisons = evenements_son(son) if son is not None else (np.zeros(n), {})
    ev = np.pad(ev, (0, max(0, n - len(ev))))[:n]
    for i, r in ev_raisons.items(): pourquoi.setdefault(i, r)
    k = np.maximum(k, ev)                              # un rire, une ovation, des pleurs comptent comme un mot fort
    hm = heatmap_youtube(url)
    h = np.zeros(n)
    if hm:
        for s0, s1, v in hm:
            for i in range(int(s0), min(n, int(s1) + 1)): h[i] = max(h[i], v)
        h = _norm(h)
    poids = (0.35, 0.25, 0.1, 0.3) if not hm else (0.2, 0.15, 0.05, 0.15)
    note = poids[0] * a + poids[1] * m + poids[2] * c + poids[3] * k + (0.45 * h if hm else 0)
    note = np.convolve(note, np.ones(3) / 3, mode="same")
    # 3 meilleurs passages, sans chevauchement : on prend le pic et on garde 3 s avant (la mise en place) et 4 s après
    moments, pris = [], np.zeros(n, bool)
    for i in np.argsort(-note):
        if len(moments) >= 3 or note[i] < 0.25: break
        de, fin = max(0, int(i) - 3), min(n, int(i) + 5)
        if pris[de:fin].any(): continue
        pris[de:fin] = True
        raisons = [r for r, v in (("son fort", a[i]), ("action", m[i]), ("revu sur YouTube", h[i])) if v > 0.6]
        r = pourquoi.get(int(i)) or pourquoi.get(int(i) - int(i) % 2)
        if r: raisons.append(r)
        moments.append({"de": de, "a": fin, "pic": int(i), "note": round(float(note[i]), 2), "pourquoi": ", ".join(raisons) or "mélange de signaux"})
    return {"courbe": [round(float(x), 2) for x in note], "moments": sorted(moments, key=lambda x: x["de"]),
            "source_revus": bool(hm)}


def transitoires_fins(son, sr=16000, fenetre=.02):
    """Proposition temporelle d'énergie, pas classification du son, ni preuve de contact."""
    son = np.asarray(son, dtype=np.float32)
    pas = round(sr * fenetre)
    if son.ndim != 1 or pas < 1 or len(son) < pas * 4:
        return []
    x = son[:len(son) // pas * pas].reshape(-1, pas)
    rms = np.sqrt(np.mean(np.square(x), axis=1))
    d = np.maximum(0., np.diff(np.log(np.maximum(rms, .002))))
    notes = _norm(d)
    return [((i + 1) * pas / sr, float(v)) for i, v in enumerate(notes)
            if v >= .65 and rms[i + 1] >= .005
            and v >= max(notes[max(0, i - 2):i + 3])]
