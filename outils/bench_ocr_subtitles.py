"""Read-only OCR duel on local annotated images; the manifest and raw text stay private."""
import argparse
import hashlib
import importlib.metadata
import json
import math
import statistics
import time
import unicodedata
from pathlib import Path


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFC", text).casefold() if c.isalnum())


def distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        next_row = [i]
        for j, y in enumerate(b, 1):
            next_row.append(min(next_row[-1] + 1, row[j] + 1, row[j - 1] + (x != y)))
        row = next_row
    return row[-1]


def inside_region(box, region):
    l, t, r, b = region
    if len(box) != 4 or any(len(x) != 2 or not all(math.isfinite(v) for v in x) for x in box):
        raise ValueError("boîte OCR non exploitable")
    x, y = (sum(p[i] for p in box) / 4 for i in (0, 1))
    return l <= x < r and t <= y < b, x, y


def read_region(result, area):
    box, words = result.boxes, result.txts
    if box is None and words is None:
        return ""
    if box is None or words is None or len(box) != len(words):
        raise ValueError("sortie OCR incomplète")
    hits = []
    for points, word in zip(box, words):
        inside, x, y = inside_region(points, area)
        if inside and normalize(word):
            hits.append((y, x, word))
    # Le centre quantifié évite l'inversion d'une ligne légèrement inclinée ;
    # les échantillons sont annotés avec une zone par ligne logique.
    return " ".join(w for y, x, w in sorted(hits, key=lambda u: (round(u[0] / 12), u[1])))


def score(expected, actual):
    gold, found = normalize(expected or ""), normalize(actual)
    if expected is not None and not gold:
        raise ValueError("vérité terrain vide ; utiliser null pour un témoin négatif")
    return {"localise": bool(found) if gold else None,
            "exact": found == gold if gold else None,
            "faux_positif": not gold and bool(found),
            "distance": distance(found, gold) if gold else None,
            "caracteres_attendus": len(gold)}


def p95(values):
    return sorted(values)[math.ceil(len(values)*.95)-1]


def _rect(rect, width, height):
    x0, y0, x1, y1 = rect
    if any(type(v) is not int for v in rect) or not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ValueError("rectangle hors image")
    return x0, y0, x1, y1


def read_cases(path):
    import cv2
    root = path.parent.resolve()
    loaded, ids, cases = {}, set(), []
    rows = json.loads(path.read_text())["cases"]
    if not rows:
        raise ValueError("aucune image annotée")
    for row in rows:
        i, name = row["id"], row["image"]
        if i in ids:
            raise ValueError("cas dupliqué")
        ids.add(i)
        img_path = (root / name).resolve(strict=True)
        if not img_path.is_relative_to(root):
            raise ValueError("image hors du dossier local des entrées")
        if name not in loaded:
            data = hashlib.sha256(img_path.read_bytes()).hexdigest()
            im = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
            if im is None:
                raise ValueError("image illisible")
            loaded[name] = (data, im)
        sha, im = loaded[name]
        if sha != row["sha256"]:
            raise ValueError("empreinte image modifiée")
        h, w = im.shape[:2]
        x0, y0, x1, y1 = _rect(row.get("crop", [0, 0, w, h]), w, h)
        crop = im[y0:y1, x0:x1].copy()
        area = _rect(row.get("roi", [0, 0, x1-x0, y1-y0]), x1-x0, y1-y0)
        cases.append((row, crop, area))
    return cases


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("rapport", type=Path, help="sortie privée, non écrasée")
    p.add_argument("--repetitions", type=int, default=3, choices=range(1, 11))
    args = p.parse_args()
    if args.rapport.exists():
        p.error("rapport déjà présent")
    import cv2
    import onnxruntime as ort
    ort.disable_telemetry_events()
    cv2.setNumThreads(1)
    from rapidocr import RapidOCR
    import rapidocr
    import yaml
    cases = read_cases(args.manifest)
    t0 = time.perf_counter()
    ocr = RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads":4,
                          "EngineConfig.onnxruntime.inter_op_num_threads":1})
    spans = [[] for c in cases]
    result = []
    ocr(cases[0][1])
    warm = time.perf_counter() - t0
    for j in range(args.repetitions):
        for i, (row, im, area) in enumerate(cases):
            t0 = time.perf_counter()
            out = ocr(im)
            spans[i].append((time.perf_counter()-t0)*1000)
            if j == 0:
                text = read_region(out, area)
                result.append({"id": row["id"], "classe": row["classe"], "texte": text,
                               **score(row["attendu"], text)})
    for row, ms in zip(result, spans):
        row["ms_mediane"] = statistics.median(ms)
    cfg = yaml.safe_load(Path(rapidocr.__file__).with_name("config.yaml").read_text())
    rep = {"rapidocr": importlib.metadata.version("rapidocr"), "onnxruntime": ort.__version__,
           "stages": {s: cfg[s]["ocr_version"] for s in ["Det", "Cls", "Rec"]},
           "ms_p50": statistics.median([ms for chrono in spans for ms in chrono]),
           "ms_p95": p95([ms for chrono in spans for ms in chrono]),
           "initialisation_et_premiere_image_s": warm, "repetitions": args.repetitions, "cas": result}
    args.rapport.write_text(json.dumps(rep, indent=2, ensure_ascii=False)+"\n")


if __name__ == "__main__":
    main()
