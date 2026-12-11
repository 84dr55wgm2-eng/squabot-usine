"""Banc du détourage : suit le sujet de chaque extrait, fait relire le résultat par l'inspecteur, garde les pires images."""
import sys, json, time, cv2, numpy as np
from squabot import suivi, silhouette, inspecteur
N = 75; res = {}; DOSSIER = 'final'   # dossier des extraits du banc (release « banc » du dépôt de données)
for n in sys.argv[1:]:
    f = f'{DOSSIER}/{n}.mp4'
    s = suivi.suivre(f, 0.0, 4.0, adaptatif=False); sj = suivi.sujet(s)
    if sj is None: print(n, ': aucun sujet', flush=True); res[n] = None; continue
    t0, cx, cy, l, h = sj['points'][0][:5]
    cap = cv2.VideoCapture(f); ips = cap.get(cv2.CAP_PROP_FPS) or 30; pas = max(1, round(ips / 30))
    cap.set(cv2.CAP_PROP_POS_MSEC, t0 * 1000)
    import os
    sv = silhouette.Suiveur((cx, cy, l, h)); ms, ims = [], []; t = time.time(); k = 0
    cache = f'masques_{n}.npz'; anc = np.load(cache, allow_pickle=True)['ms'] if os.path.exists(cache) else None
    while len(ims) < N:
        ok, im = cap.read()
        if not ok: break
        k += 1
        if (k - 1) % pas: continue
        if anc is not None: m = anc[len(ims)] if len(ims) < len(anc) else None
        else: rgb = cv2.cvtColor(im, cv2.COLOR_BGR2RGB); m = sv.suivant(rgb)
        ms.append(m); ims.append(im)
    dt = time.time() - t
    if anc is None:
        o = np.empty(len(ms), object)
        for i, m in enumerate(ms): o[i] = m
        np.savez_compressed(cache, ms=o)
    r = inspecteur.inspecter(ms, ims); ok, pourquoi = inspecteur.verdict(r)
    res[n] = {"sujet": sj['classe'], "images": r['images'], "montrees": r['montrees'], "note": r['note'], "defauts": r['defauts'],
              "montrable": ok, "pourquoi": pourquoi, "s_par_image": round(dt / max(1, len(ims)), 2), "plages": inspecteur.plages(r)}
    print(n, json.dumps(res[n], ensure_ascii=False), flush=True)
    idx = (r['pire'] + [i for i in range(0, len(ims), max(1, len(ims) // 6))])[:6]; vues = []
    for i in sorted(set(idx))[:6]:
        im = ims[i].copy(); m = ms[i]
        if m is not None:
            cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(im, cs, -1, (0, 255, 0), max(2, im.shape[1] // 300))
        d = r['par_image'][i]
        cv2.putText(im, f"{i} " + (",".join(d['defauts']) if d else "eteint"), (10, 44), 0, im.shape[1] / 700, (0, 0, 255) if (d and d['defauts']) else (255, 255, 255), 3)
        vues.append(cv2.resize(im, (int(420 * im.shape[1] / im.shape[0]), 420)))
    cv2.imwrite(f'det_{n}.jpg', np.hstack(vues))
json.dump(res, open('detourage2.json', 'w'), ensure_ascii=False, indent=1)
