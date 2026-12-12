#!/usr/bin/env bash
# 12/12 (leçon enregistrement-sans-conflit) : pousse le travail local sur main malgré les ateliers qui écrivent en même
# temps. Le 12/12, deux rédacteurs ont perdu 34 min de travail : git a pris des fichiers retirés et ajoutés dans
# data/analyse/passerelle_boite pour des renommages croisés, le rebase s'est arrêté et la boucle n'en est jamais sortie.
# Ici, plus de rebase ni de devinette de renommage : on repart de la dernière version de main et on y rejoue NOS
# changements fichier par fichier :
#   - fichier ajouté ou modifié par nous seulement → notre version ;
#   - modifié des deux côtés → fusion ligne à ligne, notre version gagne sur les lignes en conflit (binaire : la nôtre) ;
#   - retiré par nous → retiré ;
#   - tout ce que nous n'avons pas touché → la version de main (le travail des autres ateliers est gardé).
# Puis la copie locale est alignée sur ce qui est enregistré, sans perdre les changements non enregistrés.
# Usage (depuis le dossier du dépôt, commit déjà fait) : bash outils/pousser.sh [essais] [branche]
set -u
essais=${1:-8}
branche=${2:-main}

# un rebase ou une fusion laissés en plan par une ancienne boucle
[ -d "$(git rev-parse --git-path rebase-merge)" ] || [ -d "$(git rev-parse --git-path rebase-apply)" ] && git rebase --abort >/dev/null 2>&1
git rev-parse -q --verify MERGE_HEAD >/dev/null 2>&1 && git merge --abort >/dev/null 2>&1

rejouer() {   # $1 = base commune, $2 = notre travail, $3 = dernière version de main → affiche le commit à pousser
  local base=$1 moi=$2 cible=$3 idx etat f b_moi b_base b_cible mode tmp arbre n=0 fusions=0
  idx=$(mktemp -u)
  GIT_INDEX_FILE=$idx git read-tree "$cible" || return 1
  while IFS= read -r -d '' etat && IFS= read -r -d '' f; do
    n=$((n + 1))
    if [ "$etat" = D ]; then GIT_INDEX_FILE=$idx git update-index --force-remove -- "$f" || return 1; continue; fi
    b_moi=$(git rev-parse "$moi:$f") || return 1
    mode=$(git ls-tree "$moi" -- "$f" | cut -d' ' -f1)
    b_cible=$(git rev-parse -q --verify "$cible:$f" 2>/dev/null || true)
    b_base=$(git rev-parse -q --verify "$base:$f" 2>/dev/null || true)
    if [ -n "$b_cible" ] && [ -n "$b_base" ] && [ "$b_cible" != "$b_base" ] && [ "$b_cible" != "$b_moi" ]; then
      tmp=$(mktemp -d)                                    # modifié des deux côtés : fusion ligne à ligne
      git cat-file blob "$b_moi" > "$tmp/nous"; git cat-file blob "$b_base" > "$tmp/base"; git cat-file blob "$b_cible" > "$tmp/main"
      if git merge-file -q -p --ours "$tmp/nous" "$tmp/base" "$tmp/main" > "$tmp/fusion" 2>/dev/null; then
        b_moi=$(git hash-object -w "$tmp/fusion"); fusions=$((fusions + 1))
      fi
      rm -rf "$tmp"
    fi
    GIT_INDEX_FILE=$idx git update-index --add --cacheinfo "$mode,$b_moi,$f" || return 1
  done < <(git diff --name-status -z --no-renames "$base" "$moi")
  arbre=$(GIT_INDEX_FILE=$idx git write-tree) || return 1
  rm -f "$idx"
  echo "$n fichier(s) rejoué(s) sur la dernière version de $branche, dont $fusions fusionné(s) ligne à ligne" >&2
  if [ "$arbre" = "$(git rev-parse "$cible^{tree}")" ]; then echo "$cible"; return 0; fi
  git log -1 --format=%B "$moi" | git commit-tree "$arbre" -p "$cible"
}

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
    if [ "$base" = "$cible" ]; then nouveau=$moi                     # personne n'a écrit entre-temps
    else nouveau=$(rejouer "$base" "$moi" "$cible") || nouveau=""; fi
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
