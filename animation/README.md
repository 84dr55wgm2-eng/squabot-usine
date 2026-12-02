# Moteur dessin animé (en construction)

Personnages 2D dans un monde 3D (three.js + Remotion), rendu image par image, sans IA vidéo.
Base : `src/rail/`, copie figée et relue de fahniazz/claude-shorts-skills (MIT, voir LICENCE-claude-shorts-skills.txt),
commit 93d96d51. Pas de mise à jour automatique.

Sécurité : installer avec `npm ci --ignore-scripts`, rendre sans aucune clé dans l'environnement
(`env -i PATH=$PATH HOME=/tmp/x npx remotion render …`). Le rendu ne reçoit que le scénario et la voix.

Vitesse mesurée (processeur, 2 fils) : environ 5 s par image → 60 s de vidéo ≈ 2 h 30 ; à découper en plusieurs
tâches GitHub parallèles.
