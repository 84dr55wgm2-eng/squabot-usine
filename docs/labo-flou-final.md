# Banc privé du flou final

Capteur seul, en observation. Aucun seuil n'est validé sur le stock. Un écart de
netteté n'en révèle ni la cause ni l'intention. Les aplats et les images
globalement floues ne sont pas ce défaut ; une bande pixelisée peut échapper à
ce premier capteur. Une vraie timeline de montage et les zones d'habillage
doivent être fournies avec les témoins. Exclure les plages de fond voulu
uniquement si elles sont attestées sur le rendu épinglé ; sinon revoir le
signal manuellement. Le changement de scène estimé n'est pas une preuve de
frontière de plan. Les boîtes sont sur une grille 18 × 32 ; leur part est
approchée et les secondes marquent les observations, pas les images exactes
de début/fin du défaut.

## Exécution (dépôt de données privé uniquement)

Reprendre l'atelier de test en lecture (checkout du code au SHA de la branche,
checkout des données privées à un SHA identifié, Python et dépendances du
projet). Ajouter à un atelier privé déclenché manuellement, pas au workflow
public de la branche. Ne pas injecter les secrets de fabrication/publication :

```yaml
permissions:
  contents: read
```

Dans cet atelier, une fois le checkout privé monté en `donnees` et le code
installé, exécuter les étapes suivantes (chemin du manifeste à créer dans
le dépôt privé, sans vidéo ni manifest dans le dépôt public) :

```yaml
- name: Mesurer les rendus épinglés en lecture seule
  working-directory: usine
  env:
    GH_TOKEN: ${{ github.token }}
  run: |
    mkdir -p ../sortie
    python -m outils.banc_flou_final --repo "$GITHUB_REPOSITORY" \
      --donnees donnees --temoins donnees/feuille-de-route/atelier/flou-manifeste.json \
      --sortie ../sortie/flou-final.json
- uses: actions/upload-artifact@v4
  if: always()
  with:
    name: rapport-flou-final
    path: sortie/flou-final.json
    retention-days: 3
```

Le manifeste contient `controles` (tableau de 1+ positifs et 5+ négatifs, un
rendu distinct chacun) et `stock` (objet indexé par dossier de fiche). Chaque
entrée possède `tag`, `sha256` du MP4 approuvé et, si attestés,
`plans: [[id,debut,fin], ...]` et `exclus: [[debut,fin], ...]`. Les six
contrôles ont en plus `attendu: flou|sain`. Suivre l'identifiant de l'asset et
l'heure de gel pour distinguer l'ancienne Wembanyama d'une nouvelle version
derrière le même tag ; une nouvelle version ne vaut pas contrôle positif.
Pour chaque témoin positif, fournir `preuve: {debut, fin, zone: [x1,y1,x2,y2]}`.
Le banc impose un recouvrement observé de 0,375 s et une IoU ≥ 0,5 ; une alerte
ailleurs ne valide pas le capteur. Si les 29 fiches ne sont plus toutes prêtes, faire apparaître le
nombre réel et auditer séparément l'instantané historique.

`a_revoir` n'est **pas** `a_fabriquer`. Pour les masques confirmés seulement,
faire revalider le SHA du rendu et celui de la fiche, le statut encore
`prete`, l'absence de publication ou de fabrication concurrente, et
`reparations < REPARATIONS_MAX`. Puis appliquer une seule refabrication via
`verdict.jeter` dans une transaction privée, avec motif, zone et secondes.
Ne pas détourner un motif de passage noir pour rendre le flou réparable.
Si le moteur n'a pas été adapté à ce nouveau motif de façon explicite,
ne changer aucun statut. Ne jamais déclencher de publication.
