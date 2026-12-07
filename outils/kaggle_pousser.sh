#!/usr/bin/env bash
# Envoie un noyau Kaggle et VÉRIFIE qu'il est accepté (leçon kaggle-envoi-refuse, 06/12) :
# « kaggle kernels push » sort en code 0 même refusé (« Maximum batch GPU session count of 2 reached ») et
# l'atelier suivait alors l'ancienne version 5 h 30 pour rien. GPU pleins → réessai toutes les 5 min pendant 1 h,
# toute autre erreur → échec immédiat.
set -u
d="$1"; shift; fin=$(( $(date +%s) + ${KAGGLE_ATTENTE_MAX:-3600} ))
while :; do
  out=$(kaggle kernels push -p "$d" "$@" 2>&1); echo "$out"
  if ! echo "$out" | grep -qiE "error|exception|maximum .*session|forbidden|unauthori"; then exit 0; fi
  if echo "$out" | grep -qiE "maximum .*session" && [ "$(date +%s)" -lt "$fin" ]; then
    echo "::warning::GPU Kaggle tous occupés : nouvel essai dans 5 min"; sleep 300; continue
  fi
  echo "::error::Kaggle a refusé le noyau $d"; exit 1
done
