#!/usr/bin/env bash
# 05/12 (leçon relance-reessaie) : GitHub répond parfois 502/503 quelques minutes ; une relance entre ateliers
# (garantie, refus → rédacteur, H3…) ne doit jamais se perdre en silence. Même arguments que « gh workflow run ».
for i in 1 2 3 4 5; do
  gh workflow run "$@" && exit 0
  echo "relance $1 : essai $i raté, nouvel essai dans $((i * 20)) s" >&2; sleep $((i * 20))
done
echo "::warning::relance $1 impossible après 5 essais (GitHub en panne ?)"; exit 1
