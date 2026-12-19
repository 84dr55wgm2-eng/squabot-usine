#!/usr/bin/env bash
# 12/12 (leçon redaction-parallele) : enregistre dans le dépôt privé ce qu'un rédacteur (préparation, une chaîne, clips
# candidats) a produit. Plusieurs rédacteurs poussent en même temps : rebase avec 8 essais et attente croissante.
# Usage : bash outils/enregistrer_redaction.sh "message du commit"   (lancé depuis la racine de l'usine)
ICI=$(cd "$(dirname "$0")" && pwd)
cd donnees || exit 1
git config user.name squabot && git config user.email squabot@users.noreply.github.com
git add -A data/avatars 2>/dev/null || true
git add -A data/analyse/conso 2>/dev/null || true
git add -A data/analyse/gpu.json data/analyse/perception_exemples.jsonl 2>/dev/null || true
git add -A data/analyse/passerelle_attente data/analyse/matiere_refusee.json 2>/dev/null || true
git add -A data/analyse/atelier_doc.json data/analyse/atelier_envoyes.json 2>/dev/null || true   # 18/12 : Doc des demandes Gemini du bot
git add -A data/analyse/passerelle_boite data/analyse/monid 2>/dev/null || true
git add -A data/analyse/empreintes_clips.json 2>/dev/null || true
git add -A data/stats 2>/dev/null || true             # 19/12 (Vigie) : l'état lu ici relève les vues ; sans ses relevés, la vue et data/stats divergent
git add -A data/analyse/sujets_rates 2>/dev/null || true
git add -A data/analyse/capsules 2>/dev/null || true          # 14/12 (M1-26) : capsules de rédaction pour le banc GEPA          # 13/12 : sujets ratés, un fichier par chaîne
git add -A data/videos data/journal data/x/vus data/x/candidats data/etat.json data/analyse/palmares.json data/analyse/palmares.md data/analyse/creneaux.json data/analyse/lecons data/analyse/lecons.yaml data/analyse/lecons_etat.json data/analyse/experiences.json data/analyse/consignes data/analyse/directives 2>/dev/null || git add -A data/videos data/journal data/x/vus data/x/candidats data/etat.json
git diff --cached --quiet && { echo "Rien de nouveau."; exit 0; }
git commit -q -m "$1 [skip ci]"
# 12/12 (leçon enregistrement-sans-conflit) : 34 min de travail perdues par deux rédacteurs sur un conflit de la boîte du
# relais ; l'enregistrement passe désormais par le script commun, qui tranche les conflits sans rien perdre.
bash "$ICI/pousser.sh" 8
