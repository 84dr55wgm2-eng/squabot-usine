# CutPlan / DecisionLog v0.1 — offline contract probe

An independent editorial contract, not an automated publisher. No secrets, original media, URLs from real events, private data, or production changes. Three **synthetic** manifests model live sport, a late interval in a long VOD, and an archive story built with a labelled graphic instead of fake proof. All fixture rights and claims are fictional.

## Run this probe
```sh
python -m pip install 'jsonschema==4.26.0' 'opentimelineio==0.18.1'
python -m unittest discover -s tests -p 'test_cutplan_v0.py' -v
python -m squabot.cutplan tests/fixtures/cutplan_v0/sport-live.json --at 2026-01-02T12:10:00Z
python -m squabot.cutplan tests/fixtures/cutplan_v0/sport-live.json --at 2026-01-02T12:10:00Z --otio
```
No existing requirements or workflows were changed. OTIO is optional for validation. Tested with Python 3.12, jsonschema 4.26.0 and OTIO 0.18.1. This module never resolves a media URL.

## What is canonical
- JSON Schema 2020-12 envelope: plan + decision log + optional binding of an audiovisual review. PTS are integer ticks in the asset's time base; output intervals are integer frames at rational FPS. All are half-open. UTC is explicit. Asset identity comes from trusted SHA-256 of bytes. Identifiers and revisions are separate from URLs. A parent digest links revisions but retrieval and verification of the parent are responsibilities of the store.
- Semantic preflight checks references, factual/visual evidence within the source interval, rights at render/admission and planned slot, conflicts in a batch, expiry, and preview integrity. Illustration is labelled. Continuity does not pretend to prove a claim. Cross-referenced evidence does not prove factual entailment or a real licence: the trusted review and catalogue own those checks.
- The DecisionLog includes alternatives, choice/abstention, evidence, versioned plan binding and review chronology. Ready-mode compares hashes from a trusted verifier, not claims inside a submitted job. A receipt is not a signature; only the caller can attest that it corresponds to the actual preview file/output profile and a trusted reviewer.
- The sidecar is canonical; the OTIO projection carries picture order and editorial ranges with opaque references. It does not encode audio cues, licensing, caption semantics, unsupported dissolves or retiming. A documentary source never becomes a download job merely by exporting OTIO.

## Existing engine adapter
The current factory resolves plan timing from spoken word anchors in `fabrique.resoudre_plans`, and normal rendering may substitute source timing or fetch media. This adapter returns a **dry-run candidate** in its `video.json` vocabulary with exact observed matching, tested against the real anchor resolver and `voix.trouver` as pure functions without loading any providers. A trusted catalogue must bind an approved X reference and media index to the byte hash. An arbitrary video reference, fixed crops/tracks, timed cues, labels or retimes are explicitly unsupported, not dropped. A legacy candidate is NOT ready to render automatically: the real engine can adjust source time, choose an alternate visual, change the voice/script or fetch media. Integration requires materialized approved local assets, pinned PTS/receipts, then review of the actual rendered AV. No call to `fabriquer` is made.

## Before integration
Use a transaction and a single authoritative publisher for slot + editorial-angle keys; the batch test is not an atomic reservation. A plan with an approved preview is not permission to publish. Record the exact input revision and profile with every render receipt, check post-render fidelity and rights once more, and fail closed if unsupported. The first production pilot should be a private, authorized comparison in shadow, not an automatic side effect of the public branch.
