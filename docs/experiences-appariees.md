# Expériences appariées (M1-24)

**Aucun gain de production démontré par le banc.** La grille France donne des heures à tester, pas une prévision de vues. Le classement reste descriptif.

1. Pour une seule chaîne et une seule variable, choisir 12 paires de vidéos différentes. Geler les 24 identifiants d'unités, thèmes, classes de fraîcheur et créneaux **avant** le tirage; comparer des dates proches. Ne pas doubler des publications. Stocker le plan tiré dans un commit privé avant toute écriture. Ne ni remplacer une unité manquante ni re-tirer la graine.
2. `preuves_performance.creer_plan(essai, variantes, candidats)` prend les candidats dans l'ordre des paires par strate; chaque ligne est `[id_unite, chaine, theme, fraicheur, creneau_paris]`. Consigner le plan dans `en_cours.preuve_plan` (état privé existant). L'appelant privé transmet l'identifiant gelé à `redacteur.ecrire` via `matiere["experience_unite"]`; en l'absence d'unité préinscrite, aucune affectation expérimentale. Ce branchement est disponible mais le planificateur ne construit pas la cohorte tout seul.
3. `analyste` conserve les fenêtres [24 h,25 h], [48 h,50 h] et [168 h,172 h] avant la rotation du journal. Les 24 relevés à H48 sont indispensables; aucun rattrapage par les vues courantes. 24 h et 7 j sont descriptifs et jamais utilisés comme tests de secours. Laisser une unité refusée/manquante visible comme telle : pas de promotion sur les seules survivantes.
4. À H48, permutations exactes dans les paires (4 096), statistique bilatérale sur la moyenne des différences `log(1+vues)`. Un candidat exige `p ≤ 0,04` et au moins ×1,25 sur l'échelle géométrique `1+vues`. Ce seuil n'est pas un intervalle de confiance. Une seule analyse par cohorte fermée, pas de vérifications répétées pour promouvoir; pas de garantie familiale sur plusieurs chaînes/essais. Une règle n'est retenue qu'après examen de l'assignation, du plan d'origine et des garde-fous qualitatifs, en recopiant exactement `preuve_empreinte` dans `preuve_validee`. Une empreinte devenue ancienne ne valide plus le résultat.
5. `viewCount` n'est pas une vue engagée. Prévoir un contrôle par rétention, défauts, abonnements et vues engagées si les mesures à l'âge requis deviennent disponibles. Pour une règle coûteuse ou irréversible, répliquer sur un autre lot avant activation. La simulation ne remplace pas cette étape.

Banc CPU standard, sans dépendance ajoutée :

```sh
python -m outils.banc_m124 --repetitions 1000 --graine 51224
python -m pytest -q tests/test_m124_preuves.py
```

### Créneaux

`squabot/audience_fr_creneaux.json` liste les sources et la portée de chaque signal. Horaires France = Europe/Paris. Le samedi et le dimanche ne diffèrent que par une petite hypothèse éditoriale, faute de série publique Shorts France par heure et par jour. Le correcteur local ne mélange pas les âges et ne compare que des strates de sujet/fraîcheur observées à au moins deux heures; sinon le signal de départ reste intact. Les grilles manuelles et week-end explicites ne sont pas remplacées. Les heures imposées restent des ancrages du conseil, à réconcilier séparément si un YAML week-end les contredit déjà.

### Hors périmètre

Le moteur `affinage.py` consomme aussi le palmarès avec une logique distincte d'activation de consignes. Il ignore désormais les vidéos sans indice mûr, mais ses propositions et retours de version restent observationnels. Ne pas assimiler cette boucle à une validation M1-24.
