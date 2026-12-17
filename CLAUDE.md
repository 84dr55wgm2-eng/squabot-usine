# Usine — règles de code

Les règles complètes (publication, contenu, organisation) vivent dans le dépôt privé, fichier `CLAUDE.md` :
les lire avant tout travail. Ce dépôt public ne porte que le code et rien de privé (17/12 : noms de chaînes,
stratégie, données personnelles, sujets et médias non publiés restent dans le privé ; « le public garde la puissance
de calcul, le privé garde le savoir »).

## Code

- Répondre en français.
- Vérifier chaque changement de rendu sur une planche-contact ou une image extraite de la vidéo.
- **Lancer un atelier GitHub = toujours `python outils/lancer.py <atelier.yml> [cle=valeur]`**, jamais
  `gh api .../dispatches` à la main (il vérifie atelier, entrées, secrets, code poussé et tests, et note la cause d'un échec).
- Une erreur réglée ne revient jamais : leçon + garde-fou + test (`tests/test_lecons.py`), leçons gelées
  (`squabot/lecons_gelees.json`, on ne fait qu'ajouter).
- Rien de privé ici : pas de nom de chaîne en dur, pas de constante longue de consignes (les recettes vivent dans
  `recettes/` du dépôt privé, `squabot/recette.py`), pas de média non publié en clair (journaux masqués par
  `squabot/masque.py`, état et médias publics chiffrés par `squabot/public.py`, sorties de jobs en références opaques
  `squabot/matrice_fabrication.py`).
