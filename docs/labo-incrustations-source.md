# Banc des titres incrustés à la source

Rien n'est activé par défaut. `SQUABOT_INCRUSTATIONS=observer` signale les candidats,
sans changer le plan. `appliquer` ne transforme qu'un **titre éditorial confirmé**,
pas un filigrane, un crédit ni un panneau du décor. Il faut une preuve autorisée dans
le visuel `incrustation_source_preuve` : SHA-256 du rush, `edition_autorisee: true`,
`nature: "titre-editeur"`, `intervalle: [de,à]` en secondes du rush, `zones: [[x1,y1,x2,y2]]`
et `actions` (toutes les boîtes à préserver pendant cet intervalle), coordonnées
normalisées sur la vidéo source. L'annotation doit recouvrir un candidat mesuré.
Ne pas mettre ces preuves privées dans l'usine publique.

Petite plaque périphérique distincte de l'action : interpolation locale de l'intérieur
du rectangle, FFmpeg `delogo` sans OCR, avant l'habillage. Grand titre : garder le plus
grand rectangle qui exclut la zone avec marge et préserve l'action ; sinon refuser
le plan confirmé. Sans preuve d'origine, de placement et de droits, le candidat ne
déclenche ni retouche ni refus. Le recadrage est un cadre large sans second zoom qui
pourrait couper l'action. La retouche n'est pas une reconstruction de pixels prouvés ;
inspecter la copie et les sous-titres après rendu.

Un problème final moyen explicitement attribué à un titre de la source, persistant
et déjà contre-vérifié peut faire demander **une** refabrication opt-in de la vidéo
en cours de fabrication. Pas de nouveau contrôle IA payant, pas de traitement YouTube
par cette règle, pas de retouche sur hypothèse ou sur simple texte ambigu du juge.

Pour mesurer un rush conservé (pas le MP4 final), sans modèle ni réseau :

```sh
python - /chemin/rush.mp4 SHA256_ATTENDU <<'PY'
import json, sys
from squabot.incrustations import analyser
r = analyser(sys.argv[1])
if r.get("sha256") != sys.argv[2]:
    raise SystemExit("rendu différent : résultat inutilisable")
print(json.dumps(r, ensure_ascii=False))
PY
```

Le capteur cherche des contours qui restent au même pixel alors que le décor se
déplace de façon cohérente. Un plan fixe ou un flux impossible à suivre n'est pas un
clip sain : il est non évaluable. Un objet du monde co-mobile avec le cadre, un
graphisme animé, des coupes rapides, des changements de couleur ou un montage déjà
verticalisé peuvent mettre en défaut cette heuristique. La preuve d'origine et les
boîtes d'action ne sont pas apprises par le détecteur.
