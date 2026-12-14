# Banc hors production : quels instants regarder ?

`regard.instants_candidats(..., suivi=mesure_existante)` retourne des candidats et
un diagnostic, pas une confirmation d'événement. L'appel est explicite ; aucun
comportement existant de contrôle, montage ou publication n'est changé.

- A : sélection 1 image/s depuis le départ.
- B : la moitié d'A conservée comme ancres, plus des pics de mouvement local
  après estimation affine robuste. Les pics proches d'une coupe détectée sont
  exclus de la réallocation, pas de la sélection de fond.
- C : mêmes ancres ; les transitoires audio et les observations ByteTrack
  existantes renforcent seulement un résidu visuel déjà présent. Ni l'un ni
  l'autre n'atteste un contact. Pas de prédiction de trajectoire ni de
  raccord par-dessus une coupe.

`PYTHONPATH=. python outils/banc_instants.py manifeste.json dossier-medias resultat.json`
prend une liste `clips` : chaque clip fournit `id`, `fichier`, son `sha256`
optionnel, et des `evenements` pré-annotés par `debut`, `fin` en secondes.
Une observation ByteTrack facultative peut être fournie sous `suivi` comme
dans le moteur (`pistes` et `coupes`). Les fichiers ne sont pas déplacés ou
publiés ; conserver les médias, annotations et mesures privées séparément.
Les poids du suivi ne sont pas téléchargés par cette commande.

Une fenêtre est couverte si au moins une image tombe dedans, à nombre
d'images égal. C'est du rappel de couverture, **pas** la capacité d'un
juge à reconnaître un but. Les clips trop masqués pour être annotés ne
sont pas des négatifs de vérité. Ajouter un lot indépendant et un jury
aveugle avant toute promotion. Le survol limite la lecture aux 60 premières
secondes et utilise une grille rééchantillonnée ; ses temps n'attestent
pas les PTS d'un média VFR. La durée murale de la commande inclut le décodage,
mais pas le calcul de pistes si celles-ci ont été préproduites.
