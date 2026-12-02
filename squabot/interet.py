"""Note d'intérêt seconde par seconde d'un clip : où ça devient intéressant, quel passage prendre.

Signaux (tous gratuits, CPU) :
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


def mouvement_par_seconde(mp4, duree):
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
        if pourquoi.get(int(i)): raisons.append(pourquoi[int(i)])
        moments.append({"de": de, "a": fin, "pic": int(i), "note": round(float(note[i]), 2), "pourquoi": ", ".join(raisons) or "mélange de signaux"})
    return {"courbe": [round(float(x), 2) for x in note], "moments": sorted(moments, key=lambda x: x["de"]),
            "source_revus": bool(hm)}
