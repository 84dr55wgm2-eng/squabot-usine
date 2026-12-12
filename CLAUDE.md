# Squabot — règles de travail

Usine à vidéos automatique, multi-comptes et multi-thèmes. Projet séparé de SQUA WORLD et de Vidsqua :
on peut s'en inspirer ou copier leur code, jamais les modifier depuis ici.

## Avec le créateur

- Répondre en français, court : l'essentiel d'abord. **Jamais d'anglais avec le créateur** (06/12), y compris dans les
  descriptions de commandes qu'il voit passer.
- Le créateur vit à Ottawa : toujours donner les heures en heure d'Ottawa (les créneaux du bot sont en heure de Paris, +6 h).
- Tout gratuit : pas de service payant ni de clé à acheter. Dépenses acceptées : l'abonnement Claude et Google AI Pro
  + la clé Gemini payante `GEMINI_CLE_PRO` (créateur, 07/12 ; plafond prévu 14 $CA/mois). ChatGPT refusé.
- Ne jamais annoncer un niveau visuel sans l'avoir vérifié sur une image réellement produite.
- Discuter de la direction avant un gros chantier.
- **Le créateur ne monte jamais à la main** (05/12) : aucune proposition « retouche dans Final Cut / Resolve ». Tout
  format (Short, long) sort monté, contrôlé et publié par l'usine ; on cherche des skills/agents de montage automatique.

## Règles fixes de publication (créateur, 03/12/2026 — ne plus les rediscuter, Claude les fait respecter seul)

1. **3 vidéos par jour minimum sur chaque chaîne active** (créateur, 12/12 ; avant : 1), à ses créneaux ; les chaînes sport
   (LE BALLON, WTF Club) en font plus (4, et davantage en période de compétition). Un jour vide est une panne, à corriger sans
   attendre ; un jour sous 3 se rattrape (leçon `trois-videos-par-jour-minimum`). Cadence et formats affinés avec Chat (demande 19).
2. **Ce qui rate le contrôle est jeté et remplacé tout de suite**, qu'il rate au script ou après fabrication :
   on ne termine pas, on ne demande pas, on réécrit le créneau (rédacteur toutes les 2 h, refus → rédacteur relancé).
   **Ajusté le 09/12 (créateur : « on gaspille plus qu'on produit »)** : seul un défaut GRAVE (droits d'auteur, nudité, haine,
   fait inventé, hors sujet, écran ou son cassé, risque de démonétisation) jette la vidéo. Un défaut NON grave n'est plus jeté :
   Gemini donne des instructions exactes (plan, seconde, zone, action, valeur chiffrée), le bot remonte la vidéo UNE fois avec
   elles, le contrôle automatique la vérifie (sans repasser par Gemini), elle est publiée, et le défaut devient une règle pour
   les suivantes (leçon `correction-precise-sans-rejet`).
3. **Si rien ne sort aujourd'hui sur une chaîne**, la prochaine vidéo prête est avancée à aujourd'hui (`publier.combler`).
4. **Pas d'attente du créateur** : toutes les chaînes publiées sont en `validation: auto` ; « à vérifier » n'existe
   plus (créateur, 06/12 : « j'ai pas le temps ») : tout refus est jeté et réécrit (jusqu'à 8 par jour et par chaîne).
   Les commentaires YouTube critiques deviennent des leçons à chaque ronde (`lecons.retours_public`).
5. **Fausse alerte = Claude la règle à la source** (seuil, règle du contrôle), après l'avoir vérifiée sur l'image, sans
   la remonter au créateur. Maillot de bain, torse de sportif = pas de la nudité (seuil NudeNet 0,75).
7. **Lever une alerte = lire TOUT le contrôle de la vidéo** (`controle.problemes`) : un seul défaut grave réel et
   elle reste jetée. (09/12 : « grave » = la liste de la règle 2 ; les défauts non graves sont corrigés, pas jetés.) Regarder la planche entière, pas seulement la seconde signalée (erreur du 03/12 : Marchand, Bolt).
6. Le créateur n’entend parler que de ce qu'il doit décider lui-même (clé, compte, direction). Le reste, Claude le gère.
8. **Besoin d'illustrer quelque chose de nouveau** (la Terre, une carte, un graphique, un objet qui parle…) : chercher
   d'abord l'outil le plus simple déjà sur GitHub (gratuit, licence libre), l'ajouter à `docs/outils-illustration.md`
   (dépôt squabot), puis l'utiliser. Ne pas réinventer ce qui existe. Chercher = fouiller les topics GitHub triés par
   étoiles, 5 pages chacun + topics voisins (`python outils/fouille_topics.py <topics>`, leçon recherche-github-profonde).
9. **Une erreur réglée ne revient jamais** : chaque problème résolu devient une leçon dans `data/analyse/lecons.yaml`
   (symptôme, règle, garde-fou, motif) + un test dans `tests/test_lecons.py` (dépôt squabot-usine). Le rédacteur relit les
   leçons d'écriture à chaque script et `lecons.apprendre()` signale les régressions et les nouveaux motifs de rejet
   (`lecons_etat.json`) : la ronde quotidienne les transforme en garde-fou + test.
   **Une leçon est une règle absolue, pour TOUTES les chaînes et toutes les plateformes (YouTube, TikTok, à venir) ;
   elle ne se supprime jamais** (créateur, 04/12) : chaque leçon réglée est gelée (`python -m squabot lecons-geler`,
   registre `squabot/lecons_gelees.json` où l'on ne fait qu'ajouter, + liste `LECONS_MINIMUM` du test). Une leçon gelée
   effacée ou rétrogradée est restaurée toute seule et le test casse. Le contrôle IA reçoit toutes les leçons.
   **Une leçon n'est finie que si elle corrige aussi l'existant** (créateur, 06/12 : « les correctifs ne corrigent pas ce
   qui a déjà été fait ? ») : le garde-fou passe par le contrôle (`qualite.controler`), qui est rejoué sur tout ce qui n'est
   pas sorti (épisodes à dessiner, vidéos prêtes, vidéos programmées) ; on vérifie le stock à la main avant de dire « réglé »,
   et ce qui rate est jeté et retiré de YouTube (leçon `correctif-retroactif`).
   **Une erreur qui revient malgré la correction part chez Chat** (créateur, 12/12 : « à chaque fois que le bot fait des
   erreurs après plusieurs corrections, demande à Chat une façon durable de régler ça une bonne fois pour toutes ») :
   `lecons.vers_chat` ouvre seul une demande PRIORITAIRE (leçon réglée + garde-fou + 3 rejets depuis), je teste et branche
   sa réponse, j'écris `traitee.md` ; si l'erreur revient encore, un nouveau tour part (leçon `recidive-vers-chat`).

## Contenu

- Le niveau d'une vidéo (`tout-public`, `mature`, `adulte`) est celui de son thème ; ne jamais publier un niveau
  interdit par `plateformes.yaml`. Le contenu adulte reste fictif, entre adultes, non explicite, en validation manuelle.
- Histoires vraies : sources lues et citées. Histoires virales : reformulées, signalées comme non vérifiées.
- Pas de personne privée nommée, de mineur, de victime identifiable, ni de copie d'un autre créateur.
- Décision du créateur : reprendre des clips 𝕏 courts (≤ 15 s), filigranes gardés, source citée et commentés par notre
  voix n'est pas une copie ; c'est le format de WTF Club et de Story2fou (extraits de match ou de média compris).

## Code

- Vérifier chaque changement de rendu sur une planche-contact ou une image extraite de la vidéo.
- **Lancer un atelier GitHub = toujours `python outils/lancer.py <atelier.yml> [cle=valeur]`** (dépôt squabot-usine),
  jamais `gh api .../dispatches` à la main : il vérifie l'atelier, les entrées, les secrets, le code poussé et les tests,
  puis suit le lancement et note la cause d'un échec dans `data/analyse/lancements.jsonl` (leçon `lancement-verifie`).
- Écrire les vidéos selon `docs/consignes-claude.md` (dépôt privé squabot). Les consignes du rédacteur, du contrôle et la
  stratégie vivent dans `recettes/` du dépôt privé (`squabot/recette.py`), jamais en clair dans ce dépôt public.
