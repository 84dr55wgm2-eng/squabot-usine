# Fraîcheur des Shorts : mode d'observation avant toute activation

- Variable absente : publication habituelle. `SQUABOT_ACTU_SORTIE=observer` :
  journal par motif à l'envoi, stock et publication inchangés. `strict` : retenue
  réversible des Shorts non admissibles dans le chemin d'upload YouTube. À ne pas
  activer sur un stock existant tant que les preuves manquent.
- Le registre est dans le **dépôt privé de données** (`data/actu/registre.json`,
  version 1), jamais dans le moteur. Schéma d'une entrée `evenements` :
  `evenement_id` stable, `date_evenement` ISO 8601 avec fuseau, `source_evenement`
  (source directe lue), `verifie_le`, `alias` exacts, `videos` (liaisons
  confirmées, facultatives), `niches` (ID chaîne → pertinence 0..1), et `interet`.
  Pas de date dérivée d'un slug, de la sortie prévue, d'un extrait republicateur
  ou d'une réponse du rédacteur.
- `interet` : `source` (`google-trends-web` ou `google-trends-youtube`),
  `comparabilite: meme-serie`, `url`, `geo`, `requete`, `points` (liste de
  `fin`, `lu_le`, `valeur`). Importer uniquement des fenêtres closes de la
  même extraction et de même résolution/normalisation. Les données manquantes,
  le futur et les ruptures de cadence font s'abstenir. Le palier RSS cumulé,
  une suggestion, les vues Wiki et les articles ne certifient pas une pente de recherche.
- Collecte facultative, sans identifiants :
  `python -m squabot.radar_actu --dossier /chemin/prive --requete "épreuve finale" --calendrier`.
  Capture en lecture seule côté fournisseurs, écriture locale dans le dossier
  demandé ; ni modèle, ni cron créé, ni import automatique de courbes comparables.
  Dans `competition`, l'express exploite optionnellement `vu_le`,
  `final_observe`, et `fin_confirmee` issue d'une source directe : un
  résultat final trouvé tardivement n'est pas une fin survenue maintenant.
- Rejeu sans réseau : `python -m outils.banc_actu_sortie /chemin/prive/banc.json`.
  Les cas portent `id`, `compte`, `evenement_id`, `jour_publication`, `sortie`
  et, si disponibles, `au_plus_tot`, `au_plus_tard` et `serie`. Ce rejeu distingue
  l'âge prouvé, indéterminable, et la disponibilité du signal à l'époque.
- Le verrou porte sur l'heure demandée à YouTube, décalage inclus, pas la
  visibilité réellement observée. Il n'annule pas les envois déjà programmés
  et ne couvre pas les envois manuels, les sorties TikTok ni les compilations.
  Sans fenêtre récente vérifiée, une chaîne peut ne rien publier. Il faut une
  validation de la cadence et du stock avant toute activation.
