# C1 — synthetic scene farm: 1 / 5 / 20

This is an offline/test harness. It creates one synthetic 1080×1920, 30 fps, 24-second sequence from 20 deterministic scene recipes and a continuous tone; no real video, accounts or external jobs. The minimal bounded manifest deliberately cannot carry arbitrary filter code, media URLs or absolute paths. This is the next slice after CutPlan; it is not an integration with the production renderer.

```sh
python -m unittest discover -s tests -p test_c1_farm.py -v
python outils/c1_farm.py local /tmp/c1-fresh --repeat 3
```

Each worker creates a content-addressed MP4 + receipt and the assembler rejects missing, duplicate and corrupted results. The join verifies 720 video frames, contiguous PTS, resolution/frame rate, one continuous audio track, and emits decoded video/audio hashes. Rendering and concat/audio+probe wall times are reported separately. Hashing decoded output for the equivalence test is not included in the join timer; include it separately if retained in production.

The local benchmark uses 1, 5 and 20 **subprocess lanes on one host**, with a fixed test order and small images composited into synthetic plates. It proves correctness of partition and one-scene invalidation. It cannot estimate GitHub job startup, network, physical 20-runner throughput, visual quality, or time on real progressive/VFR camera footage. In test mode the changed revision is also built from scratch and must match the patched version; its unchanged audio must match the original.

## Isolated multi-runner verification

`outils/examples/c1-scene-farm.yml` is an **inactive example** outside `.github/workflows/`. A maintainer can enable it explicitly on the default branch, keeping the synthetic-only paths. Run inputs 1, 5 and 20 separately, with at least three runs per lane count. The matrix stripes scenes by index; each actor uploads only its MP4 segments and receipts, then the final job downloads and validates all of them. No raw frames are stored. On a local host the same steps can use separate directories:
```sh
python outils/c1_farm.py shard /tmp/c1-lane0 1 0
python outils/c1_farm.py assemble /tmp/c1-master /tmp/c1-lane0
```
For distributed tests capture queue/setup/download/upload/compose/audit durations, runner OS and exact FFmpeg build. Mixed renderer versions cause missing content identities; record the mismatch, do not bypass validation. Compare decoded AV and PTS equality independently across runs. Add a deliberately missing object, then recover only the corresponding shard; an immutable, authenticated object store and conditional manifest remain prerequisites for a shared cache. Activation, deployment and use with private assets are outside this probe.

## Activé (15/12)

L'atelier est actif dans `.github/workflows/c1-scene-farm.yml` (entrée `voies` : 1, 5 ou 20) :
`python3 outils/lancer.py c1-scene-farm.yml voies=5`. Le travail final assemble, refait une seule scène
(`python3 outils/c1_farm.py revise <dossier> <objets...> --scene 7`), rend la même vidéo sur une seule machine pour
la comparer bit à bit, puis `outils/c1_mesure.py` écrit le bilan (file d'attente, installation, rendu, transferts,
assemblage, total, reprise) dans le journal (ligne `C1-BILAN`) et l'artefact `c1-bilan-<voies>`.
