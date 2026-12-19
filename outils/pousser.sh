#!/usr/bin/env bash
# 12/12 (leçon enregistrement-sans-conflit) : pousse le travail local sur main malgré les ateliers qui écrivent en même
# temps. Le 12/12, deux rédacteurs ont perdu 34 min de travail : git a pris des fichiers retirés et ajoutés dans
# data/analyse/passerelle_boite pour des renommages croisés, le rebase s'est arrêté et la boucle n'en est jamais sortie.
# Ici, plus de rebase ni de devinette de renommage : on repart de la dernière version de main et on y rejoue NOS
# changements fichier par fichier :
#   - fichier ajouté ou modifié par nous seulement → notre version ;
#   - registres protégés → fusion structurée, jamais de suppression automatique ;
#   - autre fichier modifié des deux côtés → fusion ligne à ligne, notre version gagne en cas de conflit ;
#   - retiré par nous → retiré ;
#   - tout ce que nous n'avons pas touché → la version de main (le travail des autres ateliers est gardé).
# Puis la copie locale est alignée sur ce qui est enregistré, sans perdre les changements non enregistrés.
# Usage (depuis le dossier du dépôt, commit déjà fait) : bash outils/pousser.sh [essais] [branche]
set -u
essais=${1:-8}
branche=${2:-main}
ici=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 1
lecons=data/analyse/lecons.yaml
journaux=(data/analyse/lancements.jsonl data/analyse/monteur.jsonl
          data/analyse/perception_exemples.jsonl data/analyse/gemini_idees.jsonl
          data/analyse/gemini_effets.jsonl)

# 19/12 (Vigie) : data/etat.json est une VUE calculée sur les relevés (data/stats) et les fiches. Quand deux ateliers
# l'écrivent en même temps, en choisir une ne suffit pas (Bernal : 110 vues au lieu de 485) : on la recalcule sur
# les fichiers fusionnés avant de pousser. POUSSER_RECALCUL_ETAT remplace la commande (bancs d'essai).
marque=$(mktemp) || exit 1
trap 'rm -f -- "$marque"' EXIT
recalculer_etat() {   # la copie locale est sur le commit fusionné non poussé ; le complète d'une vue recalculée
  local racine cmd
  racine=$(git rev-parse --show-toplevel) || return 1
  [ -d "$racine/data/stats" ] || return 0
  cmd=${POUSSER_RECALCUL_ETAT:-}
  if [ -z "$cmd" ]; then
    [ -f "$ici/../squabot/etat.py" ] || return 0
    cmd="python3 -m squabot etat-recalcul"
  fi
  if ! (cd "$ici/.." && SQUABOT_DONNEES="$racine" bash -c "$cmd") >&2; then
    git checkout -q -- data/etat.json 2>/dev/null
    echo "::warning::vue d'état non recalculée après fusion ; la vue aux relevés les plus frais est gardée"
    return 0
  fi
  git diff --quiet -- data/etat.json && return 0
  git add data/etat.json && git commit -q --amend --no-edit
}

# un rebase ou une fusion laissés en plan par une ancienne boucle
[ -d "$(git rev-parse --git-path rebase-merge)" ] || [ -d "$(git rev-parse --git-path rebase-apply)" ] && git rebase --abort >/dev/null 2>&1
git rev-parse -q --verify MERGE_HEAD >/dev/null 2>&1 && git merge --abort >/dev/null 2>&1

rejouer() (   # $1 = base commune, $2 = notre travail, $3 = dernière version de main → affiche le commit à pousser
  local base=$1 moi=$2 cible=$3 idx etat f b_moi b_base b_cible mode tmp arbre politique partage j n=0 fusions=0
  tmp=$(mktemp -d) || return 1
  trap 'rm -rf -- "$tmp"' EXIT
  idx="$tmp/index"
  GIT_INDEX_FILE=$idx git read-tree "$cible" || return 1
  while IFS= read -r -d '' etat && IFS= read -r -d '' f; do
    n=$((n + 1))
    politique=""
    if [ "$f" = "$lecons" ]; then politique=lecons; fi
    for j in "${journaux[@]}"; do [ "$f" != "$j" ] || politique=journal; done
    b_moi=$(git rev-parse -q --verify "$moi:$f" 2>/dev/null || true)
    b_cible=$(git rev-parse -q --verify "$cible:$f" 2>/dev/null || true)
    b_base=$(git rev-parse -q --verify "$base:$f" 2>/dev/null || true)
    partage=""
    case "$f" in
      data/etat.json) partage=etat ;;
      data/stats/*.json) partage=releve ;;
      data/videos/*.json) partage=fiche ;;
      data/videos/*) partage=binaire ;;
    esac
    if [ -n "$partage" ] && [ "$b_cible" != "$b_base" ] && [ "$b_moi" != "$b_cible" ]; then
      # Les push fast-forward sérialisent les commits. En cas de course, on relit
      # la nouvelle tête et on conserve les champs compatibles des deux écritures.
      [ -n "$b_cible" ] && [ -n "$b_moi" ] && [ "$partage" != binaire ] || return 2
      : > "$tmp/base"
      [ -z "$b_base" ] || git cat-file blob "$b_base" > "$tmp/base" || return 2
      git cat-file blob "$b_cible" > "$tmp/main" && git cat-file blob "$b_moi" > "$tmp/nous" || return 2
      python3 "$ici/fusion_ecriture.py" "$partage" "$tmp/base" "$tmp/main" "$tmp/nous" "$tmp/fusion" || return 2
      mode=$(git ls-tree "$cible" -- "$f" | cut -d' ' -f1)
      case "$mode" in 100644|100755) ;; *) return 2;; esac
      b_moi=$(git hash-object -w "$tmp/fusion") || return 2
      GIT_INDEX_FILE=$idx git update-index --add --cacheinfo "$mode,$b_moi,$f" || return 2
      fusions=$((fusions + 1))
      [ "$f" != data/etat.json ] || echo etat > "$marque"
      continue
    fi
    if [ -n "$politique" ]; then
      local revision
      for revision in "$base" "$cible" "$moi"; do
        mode=$(git ls-tree "$revision" -- "$f" | cut -d' ' -f1)
        case "$mode" in ""|100644|100755) ;; *) return 2;; esac
      done
      : > "$tmp/base"; : > "$tmp/main"; : > "$tmp/nous"
      [ -z "$b_base" ] || git cat-file blob "$b_base" > "$tmp/base" || return 2
      [ -z "$b_cible" ] || git cat-file blob "$b_cible" > "$tmp/main" || return 2
      [ -z "$b_moi" ] || git cat-file blob "$b_moi" > "$tmp/nous" || return 2
      python3 "$ici/fusion_registre.py" "$politique" "$tmp/base" "$tmp/main" "$tmp/nous" "$tmp/fusion" || return 2
      b_moi=$(git hash-object -w "$tmp/fusion") || return 2
      mode=$(git ls-tree "$cible" -- "$f" | cut -d' ' -f1)
      mode=${mode:-100644}
      fusions=$((fusions + 1))
    else
      if [ "$etat" = D ]; then GIT_INDEX_FILE=$idx git update-index --force-remove -- "$f" || return 1; continue; fi
      [ -n "$b_moi" ] || return 1
      mode=$(git ls-tree "$moi" -- "$f" | cut -d' ' -f1)
      if [ -n "$b_cible" ] && [ -n "$b_base" ] && [ "$b_cible" != "$b_base" ] && [ "$b_cible" != "$b_moi" ]; then
        git cat-file blob "$b_moi" > "$tmp/nous" && git cat-file blob "$b_base" > "$tmp/base" &&
          git cat-file blob "$b_cible" > "$tmp/main" || return 1
        if git merge-file -q -p --ours "$tmp/nous" "$tmp/base" "$tmp/main" > "$tmp/fusion" 2>/dev/null; then
          b_moi=$(git hash-object -w "$tmp/fusion") || return 1; fusions=$((fusions + 1))
        fi
      fi
    fi
    GIT_INDEX_FILE=$idx git update-index --add --cacheinfo "$mode,$b_moi,$f" || return 1
  done < <(git diff --name-status -z --no-renames "$base" "$moi")
  arbre=$(GIT_INDEX_FILE=$idx git write-tree) || return 1
  echo "$n fichier(s) rejoué(s) sur la dernière version de $branche, dont $fusions fusionné(s)" >&2
  if [ "$arbre" = "$(git rev-parse "$cible^{tree}")" ]; then echo "$cible"; return 0; fi
  git log -1 --format=%B "$moi" | git commit-tree "$arbre" -p "$cible"
)

aligner() {   # la copie locale suit ce qui est enregistré ; les changements non enregistrés sont gardés
  local cache=0
  git diff --quiet && git diff --cached --quiet || { git stash push -q && cache=1; }
  git reset -q --hard "$1"
  if [ $cache = 1 ]; then git stash pop -q 2>/dev/null || echo "changements non enregistrés gardés dans la remise (git stash)"; fi
}

for i in $(seq 1 "$essais"); do
  if git fetch -q origin "$branche"; then
    cible=$(git rev-parse "origin/$branche"); moi=$(git rev-parse HEAD)
    base=$(git merge-base "$moi" "$cible" 2>/dev/null) || base=""
    if [ -z "$base" ]; then echo "::warning::enregistrement impossible : aucun point commun avec $branche"; exit 1; fi
    if [ "$base" = "$moi" ]; then echo "rien à enregistrer : $branche contient déjà ce travail"; exit 0; fi
    if [ "$base" = "$cible" ] && git diff --quiet "$base" "$moi" -- "$lecons" "${journaux[@]}"; then
      nouveau=$moi   # pas de concurrence, ni de registre à valider
    elif : > "$marque" && nouveau=$(rejouer "$base" "$moi" "$cible"); then
      if [ -s "$marque" ] && [ "$nouveau" != "$cible" ]; then
        aligner "$nouveau" && recalculer_etat && nouveau=$(git rev-parse HEAD)
      fi
    else
      code=$?
      if [ "$code" = 2 ]; then
        echo "::warning::registre protégé (écriture protégée) : rien de cet enregistrement n’a été poussé ; commit local conservé"
        exit 1
      fi
      nouveau=""
    fi
    if [ -n "$nouveau" ]; then
      if [ "$nouveau" = "$cible" ]; then aligner "$cible"; echo "rien de neuf : $branche contient déjà nos fichiers"; exit 0; fi
      if git push -q origin "$nouveau:refs/heads/$branche" 2>/dev/null; then
        [ "$nouveau" != "$moi" ] && aligner "$nouveau"
        echo "enregistré (essai $i)"; exit 0
      fi
    else
      echo "rejeu impossible à l'essai $i"
    fi
  fi
  sleep $((i * 7))
done
echo "::warning::enregistrement impossible après $essais essais"; exit 1
