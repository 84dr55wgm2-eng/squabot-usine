#!/usr/bin/env bash
# 10/12 : « E: Unable to locate package ffmpeg » (miroir Ubuntu absent un instant) a fait échouer une fabrication.
# Installe les paquets demandés en réessayant (liste des paquets rafraîchie à chaque essai). Usage : installer.sh ffmpeg espeak-ng
for essai in 1 2 3 4 5; do
  sudo apt-get update -q >/dev/null 2>&1
  if sudo apt-get install -y -q "$@" >/dev/null 2>&1; then exit 0; fi
  echo "installation de $* : essai $essai raté, nouvel essai dans $((essai * 15)) s"
  sleep $((essai * 15))
done
echo "installation de $* impossible après 5 essais"; exit 1
