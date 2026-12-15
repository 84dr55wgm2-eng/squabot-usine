# Banc privé des juges vidéo

Ce workflow est un modèle à installer par l'intégrateur sur la branche par défaut
du dépôt privé. La condition du job refuse le dépôt usine public, les forks et les
branches autres que main. Aucun jeton de publication ni push. Les résultats JSON
sont attachés au run privé pendant trois jours, sans joindre les vidéos. GitHub
doit disposer du workflow sur la branche par défaut pour le dispatch.

1. Par défaut, l’atelier lit les releases privées indiquées par les métadonnées
   au commit du pilote, et compare la taille et le SHA-256 publiés par l’API.
   Une URL historique ne prouve pas que l’asset n’a jamais été remplacé : le
   numéro d’asset et sa date de mise à jour sont conservés côté privé. Si une
   release a disparu ou manque de digest, préparer l'artefact `m1-05b-entrees` sur un run accepté :
   `inventaire.json` est un tableau de 20 lignes
   `{"n": 1, "fichier": "medias/clip.mp4", "sha256": "<sha256>" }`.
   Chaque numéro est celui du manifeste de référence, pas l'ordre d'un dossier.
   Sélectionner et vérifier la bonne version de la vidéo avant de figer le SHA.
   Les planches JPEG et les vidéos déjà mises à jour ne remplacent pas l'original.
2. Dispatcher avec le SHA moteur intégré ou relu, et l'ID du run privé dont
   provient l'artefact, si utilisé. Laisser GPU désactivé pour le premier passage CPU.
3. Pour le GPU : utiliser uniquement les crédits et le plafond de dépense
   confirmés par le propriétaire du projet Modal, avec le volume et les poids
   Qwen4 déjà présents ; ne pas cocher si ce n'est pas vérifié. La fonction a
   un seul L4, zéro retry, un délai d'allocation de 180 s, 1 740 s de délai
   d'exécution, et une garde interne. Ces délais ne sont pas une preuve de
   facturation à zéro : lire le relevé Modal. Le temps dans la fonction inclut
   le démarrage du serveur, pas tout le temps de vie du conteneur. Un juge
   incomplet n'entre jamais dans le tableau, même si certains clips ont répondu.
4. Examiner `etats.json`, `scores-decisions-prives.json`, les exports des juges
   complets et les durées réelles. `cout: null` signifie facture inconnue ;
   les temps/jetons figurent séparément. Intégrer ou promouvoir un juge exige
   encore du recul et une validation par le responsable.

## Ce que mesure ce premier passage

La question produit est « peut-on publier sans correction ? » : les
`refabriquer` et les `jeter` sont donc des non, et seuls les `jeter` explicitement
graves sont considérés comme critiques dans ce tableau. L'annotation initiale
mêle faits, audio/image et avis éditorial, et certaines mentions sont incertaines.
Ne pas lire les écarts comme une mesure pure de perception ; il faut un sous-lot
visuel avec annotation complète et un lot audio séparé avant tout classement
des modèles. Les champs `defauts` vides assurent seulement la compatibilité du
format : aucune précision par défaut n'est publiée.

Le contrôle CPU appelle vraiment `controle.controler(..., ia=False)` sans
métadonnées éditoriales ni historique, et mesure ses alertes graves. Ce n'est
pas la décision de toute la chaîne en production. Qwen4 reçoit douze images
réparties sur la durée, pas le son. On conserve les modalités séparées et
on n'interprète pas les manques audiovisuels comme des scores comparables.
Le prompt est figé pour les futurs adaptateurs visuels, sans utiliser les
titres, verdicts ni numéros de la référence. Le script remplace des éventuels
noms de médias descriptifs par des alias locaux.

MOSS-VL-Realtime-NF4 est explicitement non testé : publication du checkpoint
et compatibilité 24 Go annoncée ne font pas une exécution sur notre L4.
Le manifeste Hugging Face officiel de OneStreamer-4B expose bien quatre
shards (environ 8,88 Go, Apache-2.0). Aucun téléchargement complet ni adaptateur
L4 n’a été validé ici ; il reste donc hors des résultats. Ne jamais remplacer l'un ou l'autre par un résultat synthétique.
