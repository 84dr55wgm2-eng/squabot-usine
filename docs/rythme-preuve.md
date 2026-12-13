# Régie visuelle sur preuve

Mode opt-in par chaîne : `rythme_preuve: true` dans la fiche compte privée.
Sans activation, le filtre historique et les sorties restent inchangés. Avec
activation, l'absence de preuve donne une image sans punch-in additionnel.
La caméra de base, les transitions de narration et l'habillage restent gérés
par le moteur actuel. Le nouveau filtre travaille en images de sortie et
n'ajoute ni coupe dans la source, ni nouvel effet audio.

Dans le dossier privé de la vidéo : `rythme-preuve.json`, racine
`{"version":1, "sources":{}}`. Clés du dictionnaire de sources : SHA-256 des
fichiers source effectivement lus par le moteur. Chaque valeur est une liste
d'événements : `id` stable, `type` (`detail` ou `geste`), `debut` et `fin`
en secondes source (fin exclusive, 0 = entrée de la vidéo), `preuve: true`,
`origine` (`relecture-image` ou `vision-verifiee`). Pour un détail zoomable
seulement : `tous_sujets: true` et `enveloppe_source:[x0,y0,x1,y1]`,
normalisée sur l'image entière, contenant tous les sujets/objets utiles sur
toute la fenêtre. Aucun repère fourni seulement par OCR, par script, par son
ou par légende n'est une annotation vérifiée. Le producteur de ces annotations
n'est pas inventé : commencer par une lecture humaine ou une sortie visuelle
validée séparément.

Le moteur refuse une borne écrite hors de la piste vidéo, calcule ensuite les
bornes réellement retenues, vérifie l'intermédiaire rendu et la découpe
résolue avant de lancer la composition finale. `rythme-observe.json` donne
les repères source, les bornes planifiées/réelles, les IDs des accents et la
durée de l'intermédiaire. Un refus du contrôle en amont passe par le repli du
plan ; un sous-plan final invalide bloque le rendu plutôt que d'afficher un
gel ou la moitié d'un geste. Les gestes non annotés ne sont pas certifiés.
Le rapport EDL ne prouve pas seul le contenu des pixels finaux.

Un zoom est limité à ×1,20 et à ×1,40 par rapport au recadrage initial, avec
marge de 2,5 %, hors gestes et sur cadre statique projetable. Le mode s'abstient
quand la preuve ne peut pas être projetée : cadre large/flèche mobile, suivi
dynamique, rotation, vitesse variable, reconstruction ou arrêt. L'objectif
n'est pas d'augmenter le nombre de coups de zoom.

Banc hors production :
`python -m outils.banc_rythme_preuve cas-prives.json dossier-resultat-prive`.
Le JSON fournit une liste `cas` contenant `source`, `debut`, `duree`,
`evenements`, `echantillons`. Il utilise la vraie fonction de fabrication
des fonds, en 288×512 ; produit des planches anonymisées A/B et une clé
séparée. Compare des images décodées à un fond sans supplément de zoom.
Pas de preuve de rétention, pas de vidéo finale avec titre et mix, pas
d'annotation automatique, et aucune source privée dans ce dépôt.
