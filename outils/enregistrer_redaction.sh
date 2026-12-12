#!/usr/bin/env bash
# 12/12 (leçon redaction-parallele) : enregistre dans le dépôt privé ce qu'un rédacteur (préparation, une chaîne, clips
# candidats) a produit. Plusieurs rédacteurs poussent en même temps : rebase avec 8 essais et attente croissante.
# Usage : bash outils/enregistrer_redaction.sh "message du commit"   (lancé depuis la racine de l'usine)
cd donnees || exit 1
git config user.name squabot && git config user.email squabot@users.noreply.github.com
git add -A data/avatars 2>/dev/null || true
git add -A data/analyse/conso 2>/dev/null || true
git add -A data/analyse/gpu.json data/analyse/perception_exemples.jsonl 2>/dev/null || true
git add -A data/analyse/passerelle_attente data/analyse/matiere_refusee.json 2>/dev/null || true
git add -A data/analyse/passerelle_boite data/analyse/monid 2>/dev/null || true
git add -A data/analyse/empreintes_clips.json 2>/dev/null || true
git add -A data/videos data/journal data/x/vus data/x/candidats data/etat.json data/analyse/palmares.json data/analyse/palmares.md data/analyse/creneaux.json data/analyse/lecons data/analyse/lecons.yaml data/analyse/lecons_etat.json data/analyse/experiences.json data/analyse/consignes data/analyse/directives 2>/dev/null || git add -A data/videos data/journal data/x/vus data/x/candidats data/etat.json
git diff --cached --quiet && { echo "Rien de nouveau."; exit 0; }
git commit -q -m "$1 [skip ci]"
for i in 1 2 3 4 5 6 7 8; do
  git pull -q --rebase --autostash -X theirs origin main && git push -q && { echo "enregistré (essai $i)"; exit 0; }
  sleep $((i * 7))
done
echo "::warning::enregistrement impossible après 8 essais"; exit 1
