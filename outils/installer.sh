#!/usr/bin/env bash
# 10/12 : « E: Unable to locate package ffmpeg » (miroir Ubuntu absent un instant) a fait échouer une fabrication.
# Installe les paquets demandés en réessayant (liste des paquets rafraîchie à chaque essai). Usage : installer.sh ffmpeg espeak-ng
# 10/12 après-midi : 5 essais ratés de suite sans qu'on sache pourquoi (sortie cachée) → la dernière erreur d'apt est
# affichée, 8 essais au lieu de 5, et un paquet déjà présent sur la machine ne bloque plus.
manque() { for p in "$@"; do command -v "$p" >/dev/null 2>&1 || dpkg -s "$p" >/dev/null 2>&1 || return 0; done; return 1; }
manque "$@" || { echo "déjà installé : $*"; exit 0; }
journal=$(mktemp)
for essai in 1 2 3 4 5 6 7 8; do
  sudo apt-get update -q >"$journal" 2>&1
  if sudo apt-get install -y -q --fix-missing "$@" >>"$journal" 2>&1; then exit 0; fi
  manque "$@" || exit 0
  echo "installation de $* : essai $essai raté ($(grep -E '^(E|Err|W):' "$journal" | tail -1 | cut -c1-160)), nouvel essai dans $((essai * 15)) s"
  sleep $((essai * 15))
done
echo "installation de $* impossible après 8 essais"; exit 1
