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

## Raccorder une lecture de la veille à un plan

La voie automatique garde ses actes limités au mode explicite
`SQUABOT_INCRUSTATIONS=appliquer`. Une archive de veille n'est pas, à elle seule,
un droit de modifier la source, ni une preuve que le rendu contient encore ce
titre. Le rapprochement exige le même post, la même entrée média, le même nom
de fichier, deux lectures longues et stables dans le haut, puis **une seule**
boîte correspondante du capteur de contours persistants du média local. Un
panneau qui se déplace avec le décor ne passe pas. Aucun texte particulier ni
aucun cas utilisateur n'est codé en dur.

Sur cette voie, pas de peinture du titre : seule la bande supérieure est
éliminée. Le plan est refusé si la piste du sujet manque, décroche, saute
d'une coupe, ou si la bande recouvre une boîte pertinente. En cas de coupe
autorisée, le premier plan vidéo est ajusté à l'intérieur du cadre de sortie
sans agrandir jusqu'à perdre le sujet. Ni nom erroné d'archive, ni suivi
synthétique ne peuvent faire office de preuve réelle. Le chemin historique
des preuves manuelles épinglées et des droits explicites reste distinct.

Le test d'intégration part d'un `vu.json` et d'un MP4 synthétiques. Il vérifie
le vrai lien vers le rendu, le décor conservé, le sujet traceur présent,
les abstentions et l'exclusion lorsque la piste est absente ou dangereuse.
