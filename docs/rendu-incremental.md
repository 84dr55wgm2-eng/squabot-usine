# Cache de fond, prototype M1-25

Ne branche pas ce code directement sur `fabrique.fabriquer`. Le moteur
actuel rend le fond dans un tube RGB, puis réencode le flux et compose
HTML, effets et son. Un plan n'est pas une unité indépendante par défaut :
`Rendu.image` lit à la fois l'ancien et le nouveau plan au début d'une
transition, et les impacts, mots et styles communs traversent des frontières.
Des sources repliées, masques et fontes peuvent changer sans changer de nom.

## Contrat

- Manifeste fourni par l'adaptateur **après** choix des sources et résolution :
  contenu des sources et ressources, fenêtre, vitesse, cadrage, effet,
  LUT, police, graines, longueur et unités. Clés communes : versions de
  rendu/conversion, ABI, fps, taille, modèle de couleur et paramètres
  transversaux. Le prototype de banc hache son code et la version FFmpeg.
- Rendu par région finie, positions absolues en images entières, fermeture
  par marge de transition. Si durée, ordre ou temps d'une dépendance changent,
  les régions affectées dépendent du nouveau découpage. Si la portée d'un
  effet, le renderer, la timeline ou une ressource sont inconnus : rester en
  rendu complet. Ne pas inventer un rayon pour un effet global.
- Entrées immuables le temps de l'essai. Cache local de confiance par
  travailleur/vidéo : vérification de taille et SHA-256 du RGB lu, écritures
  atomiques, repli après corruption, bloc brut plafonné à 64 Mio, aucune
  donnée de publication. Ne pas partager ce cache public et ne pas l'utiliser
  comme preuve de droits. L'éviction et le quota de disque restent à ajouter
  avant un déploiement.
- Garder l'audio, les sous-titres navigateur, les dépendances 3D, la neige,
  le look global, les transitions longues et le mix final hors de ce premier
  cache. Éviter le collage de flux H.264 inter-codés.
- Séparer équivalence au **nouveau** rendu complet (correctitude de la reprise)
  et pixels inchangés par rapport à **l'ancien** résultat publié après
  quantification ou modification des GOP (condition plus forte).

## Rejouer

`PYTHONPATH=. python outils/banc_segments.py sources.json dossier-medias dossier-sortie-neuf`

`sources.json` : tableau d'au moins trois objets avec `fichier` (chemin local
relatif) et `sha256`. Le banc répète huit plans courts, retouche un recadrage
et un rectangle, réassemble un mix témoin identique en FFV1/PCM et compare les
hachages de toutes les images décodées et de l'audio. Il mesure temps mur
et CPU parent/enfants, coût d'amorçage, images recalculées et taille du cache.
Ce n'est pas le pipeline HTML, le rendu définitif H.264 ou un replay d'un
ancien épisode. Comparer ensuite des compositions réellement équivalentes.

Aucun scheduler étranger nécessaire pour des blocs et une fermeture
bornée. `doit` peut devenir utile pour les dépendances multi-étapes et le
suivi d'exécutions, pas pour remplacer la preuve de déterminisme.
OpenTimelineIO reste un éventuel export éditable et ne calcule ni les pixels,
ni l'étendue temporelle réelle des filtres de nos plans.
