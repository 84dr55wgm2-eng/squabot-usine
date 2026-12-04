# Consignes pour Claude : écrire les prochaines vidéos

Claude (abonnement, tâche planifiée) fait la « tournée » : il lit les comptes actifs, la boîte à idées et ce qui est
déjà prévu, puis écrit de nouveaux fichiers `data/videos/<date>-<sujet>/video.json` avec `"statut": "a_fabriquer"`.
GitHub Actions fabrique ensuite les vidéos seul.

## Tournée

1. `python -m squabot verifier` doit répondre OK.
2. Pour chaque compte `actif: true` de `comptes/`, compter les vidéos prévues dans les 7 prochains jours
   (`date_prevue`). En écrire de nouvelles jusqu'à atteindre `rythme.videos_par_jour` × 7.
3. Prendre d'abord les idées de `data/idees/idees.yaml` (statut `nouvelle`) du compte, sinon chercher un sujet dans
   les sources du thème. Passer l'idée utilisée à `statut: utilisee`.
4. Ne jamais reprendre un sujet déjà traité par le même compte (regarder les `titre` existants).
5. Commiter et pousser. Rien d'autre.

## Règles de contenu (obligatoires)

- Respecter `ton`, `regles`, `niveau` et `verite` du thème. Le niveau de la vidéo = celui du thème.
- `verite: verifiee` : chaque fait vient d'une source citée dans `sources` (pages lues, pas de mémoire).
  En cas de doute, retirer le fait.
- `verite: virale-non-verifiee` : raconter avec nos mots, changer prénoms et détails identifiants, et l'écrire dans
  la description (« histoire trouvée sur internet, non vérifiée »).
- Jamais : personne privée nommée, mineur, victime identifiable, image de violence explicite, nudité,
  copie du texte ou de la vidéo d'un autre créateur.
- `adulte` : personnages adultes et fictifs, visuels suggestifs non explicites, uniquement pour les comptes adultes.

## Ne pas être « contenu produit en masse »

YouTube démonétise les chaînes dont les vidéos se ressemblent toutes (règle « contenu inauthentique »). Chaque vidéo doit
avoir son angle, ses faits vérifiés et sa forme. Concrètement, dans `video.json` :

- `"forme"` : une des formes de `squabot/strategie.yaml` (récit, liste, enquête, vrai/faux, avant/après, chronologie,
  comparaison, question, portrait, actu). Jamais 3 fois de suite la même ; vise au moins 4 formes sur 10 vidéos.
- Accroche : alterne question, chiffre, scène, citation, affirmation choc, défi.
- Titre : pas le même modèle (« Le jour où… ») plus de 2 fois sur les 10 dernières vidéos.
- Suite de plans : réorganise (ne commence pas toujours par un `titre`, place la `fiche` ou le `compteur` ailleurs).

`python -m squabot verifier` mesure tout ça et bloque une vidéo trop proche des précédentes ;
`python -m squabot variete` donne le risque de chaque chaîne (0-100 : < 35 sain, > 60 danger). L'habillage visuel
(position et style des sous-titres, ordre des transitions, grain) change déjà seul d'une vidéo à l'autre.

## Rétention (voir `squabot/strategie.yaml`)

- 2 premières secondes : la promesse concrète ou l'image choc, 10 mots maximum, aucune salutation.
- **Le premier plan montre l'image ou le clip le plus fort de toute la vidéo** (le moment WTF, la star, l'exploit) :
  jamais un carton `titre`, une intro, un stade vide ou un logo. On montre la fin d'abord, on raconte ensuite.
- Recettes tirées des Shorts viraux de nos niches : `data/analyse/recettes.md` (à relire avant d'écrire).
- Une relance toutes les 15 s environ ; la réponse à la fin ; la dernière phrase peut boucler sur la première.
- Rien d'immobile plus de 3 s à l'écran.
- `epingle` : une question simple à épingler en commentaire pour lancer la discussion.

## Registre (`registre` du compte)

- `jeune` (par défaut) : on parle à des 18-30 ans. Tutoiement, phrases très courtes, rythme de conversation.
  Expressions courantes et naturelles, **une ou deux par vidéo, jamais forcées** : « franchement », « attends »,
  « le truc, c'est que… », « c'est chaud », « de ouf », « j'avoue », « grave », « en vrai ». Accorde-les à l'`accent`
  de la voix : fr-CA (« pantoute », « pis », « c'est malade »), fr-BE (« savoir » pour « pouvoir », « non peut-être »),
  fr-CH (« ça joue », « tout de bon »), en-GB (« proper », « mad »), en-AU (« heaps », « reckon »), es-MX (« neta »,
  « qué onda »), es-AR (« re », « che »), es-ES (« flipante », « tío »). Jamais de verlan lourd, d'argot qui vieillit
  vite ni de faute volontaire ; les faits restent exacts et sourcés.
- `neutre` : vouvoiement ou forme impersonnelle, ton documentaire vivant.
- `pose` : voix grave et lente, phrases plus longues, ambiance (horreur, mystère, histoire).

## Écrire humain, pas « IA »

Les tics qui trahissent un texte de machine sont interdits :
« Et le pire ? … », « Mais attendez… », « Accrochez-vous », « Croyez-le ou non », « Spoiler : », « Plot twist »,
« Dans un monde où… », « Imaginez un instant », « Ce n'est pas tout », trois adjectifs à la suite, une question
rhétorique suivie d'un silence, « véritable » et « incroyable » à chaque phrase.
Écris comme on parle : « Et le pire, c'est que personne n'a rien vu. » Des phrases qui s'enchaînent, des liaisons
naturelles (« du coup », « sauf que », « bref »), des détails concrets plutôt que des superlatifs.
La voix lit le texte « oral » produit par `squabot/oral.py` (élisions jeunes, lettres muettes corrigées) : écris en
français correct, la conversion est automatique, et les sous-titres gardent le texte écrit.

## Script

- Dans la langue de la chaîne (`langue`), parlé, phrases courtes, une phrase par ligne (`\n`). Accroche choc dans la première ligne.
- Durée : environ 2,6 mots par seconde. **Cible : 65 à 100 mots (25 à 38 s)** (décision du 01/12 après le flop des
  vidéos de 60-75 s : une vidéo courte vue en entier puis revue est poussée ; on ne publie pas sur TikTok).
- Chiffres en lettres quand ils doivent être prononcés naturellement, sauf les années (« En 1911 »).
- Boucle ouverte et relances (04/12, plan qualité lot 3) : la 1re ligne pose une question dont la réponse arrive à la
  fin ; une relance toutes les 5 à 7 s (≈ 15 mots : détail précis ou rebondissement) ; la dernière phrase répond à la
  1re et peut s'enchaîner avec elle (la vidéo reboucle).
- Appel à l'action (créateur, 04/12) : **UNE seule action par vidéo**, tirée au hasard par `appel.tirer()` —
  abonne-toi (40 %), like (25 %), commente (20 %), partage (15 %) ; au milieu (dans un creux du récit) ou à la fin ;
  dite par la voix (≈ 60 %) ou seulement affichée. Le rédacteur reçoit la consigne ; le moteur pose UN bouton au
  moment où la voix le dit (ou dans un creux / sur les 3 dernières secondes). Jamais « abonne-toi, like et commente »
  enchaînés (bloqué par `qualite`), jamais dans le premier quart. `epingle` = une question pour les commentaires.

## Plans

Un plan par idée, **1 à 2 s** (recette des Shorts viraux : 0,8 à 1,5 s), jamais plus de 3 s sans changement. Chaque plan commence aux mots `a` (recopiés
exactement du script, dans l'ordre). Types :

| type | champs | usage |
|---|---|---|
| `titre` | `grand`, `petit`, `prompt` (fond facultatif) | date, lieu, chiffre d'ouverture |
| `photo` | `fichier` (nom exact sur Wikimedia Commons), `camera`, `focus` | personne ou lieu réel ; si introuvable, `prompt` sert de secours |
| `illustration` | `prompt` (anglais, la scène seulement : le style vient du thème), `camera`, `focus`, `graine` | scènes sans photo |
| `fiche` | `lignes` (titre, nom, 1-2 détails) | présenter une personne, un suspect, un dossier |
| `compteur` | `de`, `a_valeur`, `prefixe`, `unite`, `legende` | durée, somme, nombre qui monte |

Options sur tous les plans : `texte` (gros mot à l'écran, 1-3 mots), `sous_texte`, `tampon: {texte, a}`
(tampon rouge qui s'écrase sur le mot `a`, 1 ou 2 mots). `camera` : `avance`, `recule`, `gauche`, `droite`,
`monte`, `fixe`. `focus` : hauteur du point d'intérêt (0 = haut, 1 = bas).

Prompts d'illustration : concrets (qui, quoi, où, lumière), pas de texte dans l'image. **Jamais une œuvre célèbre
ni une personne réelle générée par l'IA** (le résultat est faux et se voit) : utilise leur vraie photo, le montage
fera les gros plans tout seul. Pour une `recherche`, ajoute `decrit` : une phrase en anglais de ce que la photo doit
montrer ; l'analyse d'image (CLIP) rejette les photos hors sujet et passe alors au `prompt` de secours.

## Exemple

Voir `data/videos/2026-11-25-vol-joconde/video.json`.

## Vidéos faites de clips réels (posts X)

**Crédits** : on ne nomme un compte (à l'écran et dans la description) que si c'est un gros créateur
(100 000 abonnés et plus, champ `abonnes` de `data/x/comptes.json`). Sinon : « Source : 𝕏 » / « via 𝕏 », sans pseudo.
Le moteur applique la même règle aux badges à l'écran.

1. **Regarder avant d'écrire, en entier.** Lancer `regarder.yml` (ou `python -m squabot x regarder <liens>`), puis :
   - `planche_1.jpg` : une image toutes les 0,5 s (clip ≤ 40 s), 1 s ou 2 s, minutées ;
   - `vu.json` → `coupes` (secondes où le plan change dans le clip), `textes_ecran` (ce qui est écrit sur l'image et
     quand), `paroles` (ce qui est dit), `post` (texte, vues, likes, **réponses les plus aimées**, **note de la
     communauté** si elle existe). Une note de la communauté ou des réponses qui corrigent le post : on le dit.
   Comprendre le clip **seconde par seconde** : qui fait quoi, quel est le **résultat** (le moment qui paye).
2. **Le texte décrit ce qu'on voit.** Chaque phrase correspond à un passage précis du clip : jamais de détail
   inventé à partir de la seule légende du post.
3. **Un plan = une action, montrée une seule fois.** Pour chaque phrase : `{"x": lien, "debut": secondes}`, `debut`
   calé sur une **coupe** (`coupes`) ou au moment où l'action dite commence. Le moteur joue chaque clip en continu,
   sans boucle : ne pas découper une même action en plusieurs plans, ne pas revenir deux fois sur le même passage,
   ne pas alterner deux clips pour « dynamiser ». Moins de plans, mais chacun lisible du début à la fin de l'action.
4. **La cause avant l'effet.** Le spectateur doit comprendre ce qui se passe : montrer d'abord **où** on est et
   **pourquoi** ça arrive (il roule sur l'autoroute, une voiture le percute par l'arrière), puis l'action. Un plan
   d'accident commence 3-4 s avant le choc, jamais sur la chute. Donner le temps de lire l'image : une phrase de
   mise en place (« Il roule tranquille sur l'autoroute… ») pendant que le clip montre le contexte.
5. **Le son d'origine, toujours** (décision du créateur, 01/12) : le moteur garde le son de chaque clip sous la voix
   (moteur, cris, jeu, réplique) et le monte pleinement dans les pauses. `"son": false` pour le couper, un volume
   0-0,8 pour le régler, `"son": "voix"` pour n'en garder que les voix (clip porté par une musique connue).
5 bis. **Laisser l'action se finir : `"pause"`.** Sur le plan du moment qui paye, `"pause": secondes` (1 à 8) : à la
   fin de la phrase, la voix se tait et le clip continue avec son son d'origine jusqu'au bout de l'action (on la VOIT
   dépasser tout le monde, on ENTEND le choc). Calculer la pause avec `vu.json` : fin de l'action dans le clip
   moins le moment où la phrase se termine. Puis une réaction courte. Jamais une chute coupée avant la fin.
5 ter. **Peu de clips, chacun en entier.** 1 à 3 clips par vidéo, pas 4 ou 5 : chaque clip montré du début de
   l'action jusqu'au résultat, avec une mise en place (pendant que l'action se prépare), la pause sur le résultat,
   une réaction. La durée suit les clips (25 à 50 s), pas un nombre de mots.
6. **Le résultat doit se voir.** Le plan de la chute montre le moment décisif (l'argent qui tombe, la voiture qui
   explose, la réaction) : son `debut` est choisi pour que ce moment soit à l'écran pendant que la voix le dit.
   Si le clip ne montre pas le résultat, ne pas le promettre.
7. **Habillage HTML** (thème `habillage: html`, ex. jeux vidéo) : les textes sont posés par HyperFrames.
   - Un plan qui commence par « Numéro N » / « Et numéro N » devient un carton « CLIP N/total » : donne-lui un
     `"texte"` de 1 à 3 mots (« LE CRASH ») qui s'affiche en grand.
   - Un autre plan avec `"texte"` affiche un titre en haut ; `"tampon"` frappe un mot à l'écran au mot prononcé.
   - Les sous-titres mot à mot et la source (« @compte sur X ») sont automatiques ; `mots_cles` colore les mots forts.

## Vidéos en vraies images libres (thèmes `images_ia: false` sans clip X, ex. Story2fou)

Chaque visuel porte `"stock": "2 à 4 mots-clés en anglais"` : ce qu'on voit, concret et filmable
(`"warehouse worker parcels"`, `"security guard supermarket"`, `"hands phone night"`). Le moteur prend une vraie
vidéo Pexels (plein cadre, à son moment fort), sinon une vraie photo (Pexels, Openverse). Une même image ne sert
qu'une fois par vidéo.
- **Une personne réelle nommée (joueur, artiste, arbitre…) : uniquement par `recherche` avec son nom exact (vraie
  photo Wikimedia), ou par un extrait 𝕏 qui la montre.** Jamais par `stock` : une banque d'images montre un inconnu,
  et le présenter comme la vraie personne est faux (le moteur retire d'ailleurs toute personne des requêtes `stock`
  des thèmes d'actu vérifiée). Pas de photo trouvée : un plan `fiche`, `titre` ou `compteur` à la place.
- `stock` = lieux génériques, objets, ambiances SANS nom propre ni stade/monument identifiable d'un autre club ou pays
  (« football pitch night », « microphone press room », « concert stage lights »). Jamais d'image historique
  (guerres, drapeaux, monuments) pour illustrer un chiffre.
- Lieux, objets, mains, foules, silhouettes, ambiances : oui. Pas de gros plan d'un visage présenté comme la vraie
  personne de l'histoire : ce sont des figurants, l'image illustre, elle ne prétend pas montrer les vrais gens.
- Une idée par plan, des mots que les banques connaissent (pas de noms propres, pas de phrases).
- Sans `stock`, l'ancien `prompt` sert de requête (réduit à ses mots-clés) : ça marche, mais moins bien.


## Modèles qui marchent (vidéos décortiquées, `data/analyse/modeles/`)

Lis ces analyses avant d'écrire : elles disent seconde par seconde pourquoi une vidéo virale retient. Règles tirées du
premier modèle (vélo à suspension magnétique, 30/11) :
1. **Accroche à la seconde 0** : un visuel étrange + un enjeu fort (danger, perte, « a failli lui coûter cher »).
2. **Récit en 4 actes** : l'idée → l'échec (drôle ou dangereux) → la solution → la preuve en image, satisfaisante.
3. **Un plan toutes les 1 à 2 s** (jamais 4 s) : découpe chaque phrase en 2 plans quand le clip le permet.
4. **Une image forte et drôle par vidéo** (« le broyeur de bijoux de famille ») : une expression qu'on retient.
5. **Guider le regard** : `"fleche": {"x": 0.5, "y": 0.4, "a": "mot"}` sur le plan qui montre LE détail important.
6. **Zéro temps mort** : phrases qui s'enchaînent, pas de pause, pas de phrase de remplissage.
7. **Fin = la preuve** : le dernier plan montre le résultat qui fonctionne, puis l'appel à l'action court.
