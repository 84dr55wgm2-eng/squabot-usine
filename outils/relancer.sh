#!/usr/bin/env bash
# 05/12 (leçon relance-reessaie) : GitHub répond parfois 502/503 quelques minutes ; une relance entre ateliers
# (garantie, refus → rédacteur, H3…) ne doit jamais se perdre en silence. Même arguments que « gh workflow run ».
# 18/12 (leçon redacteur-un-seul-passage) : 12 passages du rédacteur en 2 h 30 saturaient toutes les clés IA ; on ne
# relance pas le rédacteur tant qu'un passage tourne ou attend (le cron de l'heure prend la suite).
if [ "$1" = redacteur.yml ]; then
  R="$GITHUB_REPOSITORY"; prev=""; for a in "$@"; do [ "$prev" = --repo ] && R="$a"; prev="$a"; done
  actifs=$(gh api "repos/$R/actions/workflows/redacteur.yml/runs?per_page=20" \
             --jq '[.workflow_runs[] | select(.status != "completed")] | length' 2>/dev/null || echo 0)
  if [ "${actifs:-0}" -gt 0 ]; then echo "relance redacteur.yml : un passage tourne déjà ou attend ($actifs), pas de relance"; exit 0; fi
fi
for i in 1 2 3 4 5; do
  gh workflow run "$@" && exit 0
  echo "relance $1 : essai $i raté, nouvel essai dans $((i * 20)) s" >&2; sleep $((i * 20))
done
echo "::warning::relance $1 impossible après 5 essais (GitHub en panne ?)"; exit 1
