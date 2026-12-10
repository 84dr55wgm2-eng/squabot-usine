"""L'élève (10/12, créateur : « faut que le bot apprenne en continu pour un jour être capable de faire sans » la carte louée).
Le gros œil (carte graphique louée) est le maître : chaque passage qu'il lit devient un exemple — l'empreinte des images du
passage (CLIP, sur processeur) + ses réponses recoupées avec les mesures (champs fermés oui/non). Un petit modèle par question
apprend dessus ; il est noté sur des clips ENTIERS qu'il n'a jamais vus et ne parle que pour les questions où sa note tient
le seuil. Sans carte, ses réponses sont données comme faits aux yeux gratuits ; avec carte, il est comparé au maître à chaque
clip (« terrain ») et se tait de lui-même s'il décroche."""
import base64, json, datetime as dt
from pathlib import Path
import numpy as np
from . import config

SEUIL = 0.92          # justesse exigée, sur des clips jamais vus, pour chaque réponse qu'il ose donner
MINI = 60             # exemples par question avant d'être noté
MINI_CLASSE = 12      # … dont au moins autant de « oui » et de « non »
MINI_CLIPS = 10       # … venus d'au moins autant de clips différents
COUVERTURE = 0.4      # part des passages où il doit oser répondre pour être utile
LAMBDA = 3.0
QUESTIONS = ("ballon", "tir", "ballon_dans_le_but", "gardien", "celebration", "chute")
NOMS = {"ballon": "ballon visible", "tir": "tir", "ballon_dans_le_but": "ballon dans le but", "gardien": "gardien visible",
        "celebration": "célébration", "chute": "joueur qui tombe"}


def _dossier():
    d = config.RACINE / "data" / "analyse" / "eleve"; d.mkdir(parents=True, exist_ok=True); return d


def _b64(a, t): return base64.b64encode(np.asarray(a, t).tobytes()).decode()
def _lire(s, t): return np.frombuffer(base64.b64decode(s), t).astype(np.float32)
def _serre(e): return base64.b64encode(np.clip(np.round(np.asarray(e, np.float32) * 254), -127, 127).astype(np.int8).tobytes()).decode()
def _desserre(s): return np.frombuffer(base64.b64decode(s), np.int8).astype(np.float32) / 254      # empreinte sur 1 octet par valeur


def empreintes(mp4, de, a):
    """Trois images du passage (début, milieu, fin) → leurs empreintes CLIP normalisées (3 × 512), ou None."""
    import cv2
    from . import pertinence
    cap = cv2.VideoCapture(str(mp4)); ims = []
    for k in (0.15, 0.5, 0.85):
        cap.set(cv2.CAP_PROP_POS_MSEC, (de + (a - de) * k) * 1000); ok, fr = cap.read()
        if ok: ims.append(fr)
    cap.release()
    return pertinence.empreintes(ims) if len(ims) == 3 else None


def mesure_du_passage(mes, de, a):
    """Ce que la mesure sait du passage, en quatre nombres : ballon détecté, personne au sol, sujets (÷ 10), plan serré."""
    lot = [i for i in (mes or {}).get("instants", []) if de - 0.01 <= i["t"] < a]
    pl = next((x for x in (mes or {}).get("plans", []) if x["de"] <= de < x["a"]), None)
    return [float(any(i.get("ballon") for i in lot)), float(any(i.get("sol") for i in lot)),
            float(np.median([i.get("n", 0) for i in lot]) / 10) if lot else 0.0, float(bool(pl and pl.get("cadre") == "serre"))]


def traits(emp, mesure):
    """Empreintes du passage → ce que l'élève regarde : l'image moyenne, ce qui a changé entre le début et la fin, la mesure."""
    e = np.asarray(emp, np.float32).reshape(3, -1)
    m = e.mean(0); m /= np.linalg.norm(m) + 1e-9
    return np.concatenate([m, e[2] - e[0], np.asarray(mesure, np.float32) * 0.2])


def _reponse(f, q):
    v = str(f.get(q) or "").strip().lower()
    if q == "chute": return "non" if v.startswith(("non", "aucun")) or not v else "oui"
    return v if v in ("oui", "non") else None


def retenir(mp4, fiches, mes, cle):
    """Le maître vient de lire ce clip : ses passages deviennent des exemples (un fichier par clip, jamais de conflit), l'élève
    est d'abord interrogé dessus (terrain : un clip qu'il n'a jamais vu), puis il réapprend. → nombre d'exemples gardés."""
    ex, vus = [], []
    for f in fiches or []:
        e = empreintes(mp4, f["de"], f["a"])
        if e is None: continue
        me = mesure_du_passage(mes, f["de"], f["a"])
        rep = {q: _reponse(f, q) for q in QUESTIONS}
        ex.append({"de": f["de"], "a": f["a"], "emp": _serre(e), "mesure": me, "action": f.get("action"),
                   "reponses": {q: r for q, r in rep.items() if r}})
        vus.append((traits(e, me), rep))
    if not ex: return 0
    nouveau = not (_dossier() / f"{cle}.json").exists()
    if nouveau: _terrain(vus)
    (_dossier() / f"{cle}.json").write_text(json.dumps({"clip": str(cle), "quand": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M"),
                                                        "passages": ex}, ensure_ascii=False))
    apprendre()
    return len(ex)


def _exemples():
    out = []
    for f in sorted(_dossier().glob("*.json")):
        if f.name in ("modele.json", "etat.json"): continue
        try: d = json.loads(f.read_text())
        except Exception: continue
        for p in d.get("passages", []):
            try: out.append((str(d.get("clip") or f.stem), traits(_desserre(p["emp"]), p.get("mesure") or [0, 0, 0, 0]), p.get("reponses") or {}))
            except Exception: continue
    return out


def _ridge(X, y, lam=LAMBDA):
    n, d = X.shape
    if n <= d: return X.T @ np.linalg.solve(X @ X.T + lam * np.eye(n, dtype=np.float32), y)
    return np.linalg.solve(X.T @ X + lam * np.eye(d, dtype=np.float32), X.T @ y)


def _seuil(s, y):
    """Le plus petit score à partir duquel dire « oui » est juste à SEUIL près (comptage prudent : une erreur fictive en plus)."""
    ordre = np.argsort(-s); bons = np.cumsum(y[ordre] > 0); n = np.arange(1, len(s) + 1)
    ok = np.where((bons / (n + 1) >= SEUIL) & (s[ordre] > 0))[0]
    return (float(s[ordre][ok[-1]]), int(n[ok[-1]])) if len(ok) else (float("inf"), 0)


def apprendre():
    """Un modèle par question, noté sur des clips jamais vus (les clips sont répartis en groupes, chaque groupe est prédit par
    un modèle qui ne l'a pas vu). → état lisible {question: {exemples, clips, diplome, note, couverture}} (data/analyse/eleve)."""
    ex = _exemples(); modele, etat = {}, {}
    try: ancien = json.loads((_dossier() / "modele.json").read_text())
    except Exception: ancien = {}
    for q in QUESTIONS:
        lot = [(c, x, 1.0 if r[q] == "oui" else -1.0) for c, x, r in ex if r.get(q) in ("oui", "non")]
        clips = sorted({c for c, _, _ in lot}); n_oui = sum(1 for _, _, y in lot if y > 0)
        e = {"exemples": len(lot), "oui": n_oui, "non": len(lot) - n_oui, "clips": len(clips), "diplome": False}
        etat[q] = e
        if len(lot) < MINI or min(n_oui, len(lot) - n_oui) < MINI_CLASSE or len(clips) < MINI_CLIPS: continue
        X = np.stack([x for _, x, _ in lot]).astype(np.float32); y = np.array([v for _, _, v in lot], np.float32)
        mu = X.mean(0); ech = float(X.std()) + 1e-9; Xn = (X - mu) / ech
        k = min(8, len(clips)); groupe = np.array([clips.index(c) % k for c, _, _ in lot]); s = np.zeros(len(lot), np.float32)
        for g in range(k):
            app = groupe != g
            w = _ridge(Xn[app], y[app] - y[app].mean()); s[~app] = Xn[~app] @ w + y[app].mean()
        t_oui, n1 = _seuil(s, y); t_non, n0 = _seuil(-s, -y)
        couv = float(np.mean((s >= t_oui) | (-s >= t_non)))
        juste = float(np.mean(np.sign(s[(s >= t_oui) | (-s >= t_non)]) == y[(s >= t_oui) | (-s >= t_non)])) if couv else 0.0
        e.update(diplome=couv >= COUVERTURE, note=round(juste, 3), couverture=round(couv, 2), note_brute=round(float(np.mean(np.sign(s) == y)), 3))
        w = _ridge(Xn, y - y.mean())
        modele[q] = dict(e, w=_b64(w, np.float32), mu=_b64(mu, np.float32), ech=ech, b=float(y.mean()),
                         t_oui=t_oui if n1 else None, t_non=t_non if n0 else None, terrain=(ancien.get(q) or {}).get("terrain") or [])
        if modele[q]["terrain"]: e["terrain"] = f"{sum(modele[q]['terrain'])}/{len(modele[q]['terrain'])}"
    (_dossier() / "modele.json").write_text(json.dumps(modele))
    (_dossier() / "etat.json").write_text(json.dumps({"maj": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M"), "passages": len(ex),
                                                      "clips": len({c for c, _, _ in ex}), "questions": etat}, ensure_ascii=False, indent=1))
    return etat


_M = {}


def _modele():
    f = _dossier() / "modele.json"
    try: m = f.stat().st_mtime
    except OSError: return {}
    if _M.get("m") != m:
        try: _M.update(m=m, d=json.loads(f.read_text()))
        except Exception: return {}
    return _M["d"]


def _decroche(mq):
    """Diplômé, mais contredit par le maître sur les derniers clips : il se tait jusqu'à ce qu'il ait réappris."""
    t = mq.get("terrain") or []
    return len(t) >= 20 and sum(t) / len(t) < SEUIL - 0.07


def predire(x, tous=False):
    """→ {question: "oui" | "non"} pour les seules questions où l'élève est diplômé ET sûr de lui sur ce passage."""
    out = {}
    for q, mq in _modele().items():
        if not tous and (not mq.get("diplome") or _decroche(mq)): continue
        s = float((np.asarray(x, np.float32) - _lire(mq["mu"], np.float32)) / mq["ech"] @ _lire(mq["w"], np.float32) + mq["b"])
        if mq.get("t_oui") is not None and s >= mq["t_oui"]: out[q] = "oui"
        elif mq.get("t_non") is not None and -s >= mq["t_non"]: out[q] = "non"
    return out


def _terrain(vus):
    """Avant d'apprendre un nouveau clip, l'élève y répond et on compte ses accords avec le maître (60 dernières réponses)."""
    m = _modele()
    if not m: return
    for x, rep in vus:
        for q, v in predire(x, tous=True).items():
            if rep.get(q) in ("oui", "non"): m[q]["terrain"] = (m[q].get("terrain") or [])[-59:] + [int(v == rep[q])]
    (_dossier() / "modele.json").write_text(json.dumps(m))


def faits(mp4, mes):
    """Ce que l'élève affirme du clip, passage par passage, pour les yeux gratuits (sans carte). "" tant qu'il n'est diplômé de rien."""
    m = {q: mq for q, mq in _modele().items() if mq.get("diplome") and not _decroche(mq)}
    if not m or not mes: return ""
    from . import perception
    L = []
    for de, a in perception.segments(mes):
        e = empreintes(mp4, de, a)
        if e is None: continue
        r = predire(traits(e, mesure_du_passage(mes, de, a)))
        if r: L.append(f"- {de:g}–{a:g} s : " + ", ".join(f"{NOMS[q]} : {v}" for q, v in r.items()))
    if not L: return ""
    notes = ", ".join(f"{NOMS[q]} {round(mq['note'] * 100)} %" for q, mq in m.items())
    return ("\n\nVU PAR LE PETIT MODÈLE MAISON (entraîné sur les lectures du gros œil ; justesse mesurée sur des clips jamais vus : "
            + notes + ") — tiens-les pour des faits :\n" + "\n".join(L))


def bilan():
    try: e = json.loads((_dossier() / "etat.json").read_text())
    except Exception: return "élève : aucun exemple pour l'instant"
    L = [f"élève : {e['passages']} passages appris sur {e['clips']} clips (maj {e['maj']} UTC)"]
    for q, v in e["questions"].items():
        if v.get("diplome"): L.append(f"  {NOMS[q]} : DIPLÔMÉ — juste à {round(v['note'] * 100)} % quand il répond ({round(v['couverture'] * 100)} % des passages)"
                                      + (f", terrain {v['terrain']}" if v.get("terrain") else ""))
        elif "note" in v: L.append(f"  {NOMS[q]} : pas encore — {round(v['note_brute'] * 100)} % brut, n'ose répondre que sur {round(v['couverture'] * 100)} % des passages")
        else: L.append(f"  {NOMS[q]} : apprend — {v['exemples']} exemples ({v['oui']} oui, {v['non']} non) sur {v['clips']} clips ; il en faut {MINI}, {MINI_CLASSE} de chaque et {MINI_CLIPS} clips")
    return "\n".join(L)
