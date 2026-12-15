# M1-32 · atelier Kaggle sûr (à examiner, non activé)

Cet outil n'est pas branché sur la production. Ne pas appliquer les anciens
modes d'annulation/suppression pendant une comparaison. Utiliser Kaggle
seulement pour une expérience ML admissible, avec accès et coût vérifiés ;
pas d'inférence permanente, de fournisseur de secours obligatoire ou de robot
sur un compte. Sources : [CLI Kaggle v2.2.5](https://github.com/Kaggle/kaggle-cli/tree/v2.2.5),
[API exacte](https://github.com/Kaggle/kaggle-cli/blob/v2.2.5/src/kaggle/api/kaggle_api_extended.py),
[version des notebooks #1200](https://github.com/Kaggle/kaggle-cli/issues/1200),
[conditions Kaggle](https://www.kaggle.com/terms), [explication de la file](https://www.kaggle.com/discussions/product-feedback/766456).

- Runtime : Linux, Python 3.11+, `kaggle==2.2.5`, `kagglesdk==0.1.38`
  ensemble. Les dépendances amont ne sont pas vendues ni ajoutées à l'usine.
- Le notebook de labo doit **déjà exister**, appartenir exactement à l'utilisateur
  authentifié et présenter un état terminal explicite. Si le SDK ne confirme
  pas le propriétaire ou renvoie 404/403/erreur, ne pas essayer d'autres slugs.
- Fichier `kernel-metadata.json` : le `title` est le slug (format du garde, pas
  une règle Kaggle), `language: python`, `kernel_type: script` ou `notebook`,
  `is_private: true`, `enable_internet: false`, `enable_gpu: false` et aucune
  source attachée. Code local approuvé, sans secret ni sortie de notebook.
  Pas de transfert de pièces jointes, de données privées ni de cookies.
- Mode local sans SDK/réseau :
  `python outils/kaggle_surete.py plan ./sonde --ref auteur/atelier-labo`.
  Inspecter l'empreinte, la cible et le code. Ceci n'écrit rien sur Kaggle.
- État en lecture seule, si accès autorisé :
  `python outils/kaggle_surete.py etat --ref auteur/atelier-labo --version 4`.
  Un état QUEUED peut être le défaut du SDK (champ absent) : il est marqué
  ambigu, jamais considéré terminal. L'état demandé à une version ne prétend
  pas recevoir un identifiant de session vérifié et n'autorise aucune annulation.
- Poussée manuelle autorisée, **une seule** :
  `python outils/kaggle_surete.py pousser ./sonde --ref auteur/atelier-labo --journal ./journal-prive --ticket essai-unique --empreinte SHA --appliquer`.
  `--gpu` exige un manifeste concordant et une autorisation de calcul dans le
  budget avant lancement. `--timeout` borne la durée du notebook (10–900 s),
  pas le délai réseau ; le superviseur peut arrêter le client sans relance.
- Le journal local 0700 doit être durable et partagé par toutes les tentatives
  du même notebook au sein **du même hôte**. Avec plusieurs runners, ajouter
  un lease central avant de brancher l'outil ; flock seul ne protège pas
  plusieurs disques ni un envoi en parallèle à la main. Ne pas effacer un
  journal incertain : il faut réconcilier avec l'interface/API autorisée et
  conserver la preuve avant d'autoriser un nouvel essai. Un reçu complet
  confirme une version acceptée, pas son démarrage, son résultat ou son coût.
- Aucun résultat de production ne doit être ingéré d'après l'état du notebook
  seul. La future collecte doit demander la version exacte et valider un
  manifeste de résultats portant le ticket, la version et le hash des entrées.
- Tests locaux : `python -m pytest tests/test_m132_kaggle_surete.py`, sans
  authentification ni appel réseau. Le schéma natif SDK est testé hors ligne
  s'il est installé ; les autres cas utilisent une doublure.

Les anciens `kaggle_gardien.py` et `kaggle_pousser.sh` ne sont pas modifiés
par cette branche. Ne pas annoncer l'ancien nettoyage « sécurisé » : la
migration reste distincte et doit désactiver explicitement les anciens
consommateurs destructifs avant d'utiliser ce nouvel atelier en production.
