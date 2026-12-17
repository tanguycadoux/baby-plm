# Architecture

> Proposition initiale, amenée à évoluer avec le jalon 1.

## Couches

```
src/baby_plm/
├── domain/        # Modèle métier pur : dataclasses, règles, validation
├── scheduling/    # Calculs de planning (fonctions pures sur le domaine)
├── persistence/   # Lecture / écriture des fichiers projet
├── export/        # Export vers d'autres formats (PowerPoint…)
├── app/           # Cas d'usage : commandes, annuler/rétablir, état du document ouvert
└── ui/            # PySide6 : fenêtres, vue nodale, vue GANTT, fiches
```

Règles de dépendance (une flèche signifie « peut importer ») :

```
ui ──► app ──────────► domain
        │                ▲
        ├──► scheduling ─┤
        ├──► persistence ┤
        └──► export ─────┘
```

- `domain` n'importe rien du projet : ni Qt, ni I/O.
- `scheduling` ne dépend que de `domain`.
- `export` produit des fichiers à partir du `domain` (et d'images fournies par
  l'appelant), sans dépendre de Qt.
- `persistence` sérialise et désérialise le `domain`, sans rien savoir de l'interface.
- `app` orchestre : il expose des commandes (ajouter une opération, relier
  deux opérations…) réversibles pour annuler / rétablir, et notifie les vues
  des changements.
- `app` utilise `scheduling` pour les valeurs calculées qu'il expose aux
  vues (durée calculée d'un groupe, par exemple).
- `ui` ne modifie jamais le modèle directement : il passe par `app`.

Ces règles sont vérifiées automatiquement par
`import-linter` (`uv run lint-imports`, configuration dans `pyproject.toml`).

## Modèle de domaine

- **Project** : nom, date de début, types d'opération personnalisés,
  opérations et dépendances.
- **Operation** : identifiant stable (UUID), type, libellé, description,
  durée estimée, ressource ou poste, images, et groupe parent éventuel.
  La ressource (poste) reste dans le modèle et dans le fichier, mais n'est
  pas affichée pour l'instant (ni dans la fiche, ni sur les nœuds).
- **Dependency** : opération amont → opération aval (fin → début).
- Plus tard : **Location** (jalon 4), dates réelles et **Baseline** (jalon 5).

### Durées

Les durées sont du **temps de travail**, enregistré en secondes (voir le
format de fichier). Les jours, semaines et mois suivent les conventions de
MS Project, définies dans `domain.work_time` (constantes `HOURS_PER_DAY`,
`DAYS_PER_WEEK`, `DAYS_PER_MONTH`, qui pourront devenir un réglage du
projet) :

| Unité | Saisie | Vaut |
| --- | --- | --- |
| minute | `min`, `mn`, `m`, `minute(s)` | |
| heure | `h`, `heure(s)` | 60 min |
| jour | `j`, `jr(s)`, `jour(s)` | 8 h |
| semaine | `sem`, `semaine(s)` | 5 j = 40 h |
| mois | `mois` | 20 j = 160 h |

- **Affichage** (`ui.formatting.format_duration`, fiche et nœuds) : avec les
  plus grandes unités, sans les parties nulles, à la minute : « 2 sem 3 j »,
  « 1 j 4 h », « 1 h 05 min », « 1 mois », « 45 min ». L'unité saisie n'est
  pas conservée : « 10 j » s'affiche « 2 sem ».
- **Saisie** (`ui.formatting.parse_duration`) : des nombres (décimale avec
  virgule ou point), chacun suivi de son unité, de la plus grande à la plus
  petite, chaque unité au plus une fois : « 1 mois 1 sem 3 j 2 h 30 min »,
  « 5j », « 2,5 j », « 1h30 ». Le dernier nombre peut être sans unité : ce
  sont des minutes, seules (« 45 ») ou après des heures (« 1 h 30 », moins
  de 60). « 1:30 » est aussi accepté. Vide : pas de durée.
- Ce ne sont pas des durées calendaires : le GANTT (jalon 3) placera ce
  temps de travail sur un calendrier de jours ouvrés (10 j de travail
  couvrent deux semaines du calendrier).

La position d'un nœud dans le graphe est une donnée de présentation. Elle est
enregistrée avec le projet, mais séparément du modèle métier. C'est aussi le
cas de l'état replié ou déplié d'un groupe.

### Types d'opération

Chaque opération a un **type**, qui donne le préfixe de son code :

| Type | Préfixe |
| --- | --- |
| Fabrication | `OP` |
| Assemblage | `ASM` |
| Logistique | `LOG` |

Ces types de base existent dans tous les projets. L'utilisateur peut en créer
d'autres (nom et préfixe), qui sont enregistrés dans le fichier du projet.

Les types se gèrent dans le dialogue **Projet > Types d'opération…** : les
types de base y sont listés sans être modifiables ; chaque ajout,
modification ou suppression d'un type personnalisé est appliqué tout de suite
et forme une entrée d'historique (annulable depuis la fenêtre principale). Le
préfixe saisi est mis en majuscules ; un préfixe invalide ou déjà pris, un nom
vide ou la suppression d'un type encore utilisé sont refusés par le domaine,
et l'erreur est affichée dans le dialogue. Le type des opérations
sélectionnées se change par le sous-menu **Type** du menu contextuel de la vue
nodale (une seule entrée d'historique).

### Groupes

- Une opération peut être le **groupe parent** d'autres opérations : un groupe
  est une opération à part entière (type, libellé, image, description…) qui en
  contient d'autres. Les groupes s'imbriquent sans limite de profondeur.
- Un groupe est une **sous-gamme indépendante** : une dépendance ne relie
  que deux opérations **sœurs** (même groupe parent, ou toutes deux au
  premier niveau). Pour atteindre le contenu d'un groupe, on relie le groupe
  lui-même : tout ce qui entre dans un groupe ou en sort passe par ses
  **ports** (un seul port d'entrée et un seul port de sortie par groupe).
  - **Port d'entrée** : un enfant sans prédécesseur parmi ses sœurs commence
    quand le groupe commence, c'est-à-dire après tous les prédécesseurs du
    groupe.
  - **Port de sortie** : le groupe est terminé quand ses enfants sans
    successeur parmi leurs sœurs sont terminés ; ses successeurs attendent ce
    moment.
  - Ces liaisons entre les ports et les enfants sont **déduites** du graphe,
    jamais enregistrées.
  - Le domaine refuse une dépendance entre deux opérations qui ne sont pas
    sœurs (`NonSiblingDependencyError`), et un changement de parent qui
    en laisserait une. `Project.set_parents` déplace plusieurs opérations
    d'un coup, pour que des sœurs reliées changent de groupe ensemble : les
    règles sont vérifiées sur l'état final.
  - Une liaison entre niveaux différents (fichier ancien, opération qui
    change de groupe) se **remonte** au niveau où ses extrémités sont sœurs :
    elle relie alors leurs ancêtres respectifs à ce niveau, juste sous leur
    plus proche ancêtre commun (`domain.lift_link`, `lift_links` sans
    doublon, `lift_dependencies` pour un projet). Une liaison entre une
    opération et l'un de ses ancêtres ne se remonte pas.
  - Des liaisons croisées entre sous-groupes (A1 → B1 et B2 → A2) sont donc
    impossibles : remontées, elles forment le cycle A → B → A.
  - On perd un peu de précision : si une pièce venue de l'extérieur n'est
    utile qu'à la troisième opération d'un groupe, tout le groupe l'attend.
    Pour garder cette précision, on place l'arrivée de la pièce dans le
    groupe ou on découpe le groupe.
- **Durée d'un groupe** : saisie, ou calculée automatiquement à partir de son
  contenu (`scheduling.group_duration`) : le plus long chemin entre ses
  enfants, chacun avec sa durée retenue. Les dépendances du groupe lui-même
  n'en font pas partie.
  - `scheduling.effective_duration` donne la durée retenue pour une
    opération : calculée pour un groupe en mode calculé (récursivement pour
    les sous-groupes), saisie sinon (zéro si elle est absente).
  - Un cycle entre les enfants (à n'importe quelle profondeur d'une durée
    calculée) lève `DependencyCycleError`.
- La **détection des cycles** se fait niveau par niveau, directement sur les
  dépendances : comme elles ne relient que des sœurs, c'est équivalent au
  graphe déplié.
- Grouper (Ctrl+G) crée un groupe autour des opérations sélectionnées, qui
  doivent avoir le même parent (celles qui sont contenues dans une autre
  opération sélectionnée sont ignorées : elles suivent leur groupe).
  Dégrouper (Ctrl+Maj+G) sort les opérations sélectionnées de leur groupe.
  Dissoudre un groupe (menu contextuel) le supprime et remonte tous ses
  enfants d'un niveau. Les trois sont annulables.
- Quand une action change le niveau d'une opération reliée, ses liaisons
  **remontent** au niveau où leurs extrémités sont sœurs, sans doublon,
  dans la même entrée d'historique (annuler rétablit les liaisons
  d'origine). L'action est refusée, avec sa raison, si la remontée crée une
  boucle : l'action Grouper ou Dégrouper est alors désactivée et son
  libellé donne la raison ; au glisser-déposer, la cible est entourée en
  rouge. Dissoudre, Transformer en groupe et Copier-coller ne sont pas
  concernés : ils respectent déjà la règle.
- **Grouper** crée un groupe du type par défaut (Fabrication, `OP`, modifiable
  ensuite), libellé « Nouveau groupe »,
  qui prend la place des opérations groupées : il est placé dans leur parent,
  au rang de la première d'entre elles dans l'ordre des opérations, et
  positionné au coin supérieur gauche de leurs positions. Les dépendances
  entre opérations groupées restent à l'intérieur ; celles avec l'extérieur
  deviennent des dépendances du nouveau groupe. La règle est dans
  `app.group_refusal` : des opérations de parents différents, ou dont les
  liaisons remontées formeraient une boucle (X → A et B → X, avec A et B
  groupées), ne peuvent pas être groupées.
- **Dégrouper** (« Sortir du groupe ») agit sur des opérations d'un même
  groupe, avec la même règle d'imbrication que Grouper. Elles remontent d'un
  niveau, dans le parent du groupe, et se placent juste après lui dans
  l'ordre des opérations, en gardant leur ordre. Les dépendances entre
  opérations sorties ensemble sont gardées ; celles avec une sœur restée
  dans le groupe G remontent au groupe : P → X devient G → X, X → S devient
  X → G. Une opération qui a les deux (au milieu d'une chaîne) ne peut pas
  sortir : G → X → G serait une boucle (`app.ungroup_refusal`). Le
  groupe garde ses autres enfants ; s'il n'en a plus, il reste une
  opération ordinaire, avec ses propres données. Dans la vue nodale, les
  opérations sorties gardent leur position à l'écran ; le cadre du groupe
  se recalcule autour des enfants restants.
- **Ajouter à un groupe** (`app.add_to_group`) : glisser des opérations ou
  des groupes sélectionnés sur un groupe, ou sur une opération sans enfant,
  les y range, en une seule entrée
  d'historique (« Ajouter au groupe ») avec leur déplacement. Seules les
  opérations les plus extérieures de la sélection comptent ; celles qui sont
  déjà dans le groupe, à n'importe quelle profondeur, restent où elles sont.
  Les autres deviennent enfants du groupe et se placent après son dernier
  descendant dans l'ordre des opérations, en gardant leur ordre. Les
  dépendances entre opérations ajoutées ensemble sont gardées ; celles avec
  leurs anciennes sœurs remontent au niveau où leurs extrémités deviennent
  sœurs (le plus souvent, elles relient alors le groupe cible). Une
  opération sans enfant qui en reçoit
  devient ainsi un groupe : elle garde son type, son libellé, sa durée (en
  mode saisi par défaut), ses images et ses dépendances, qui valent alors
  pour tout son contenu (symétrique de Dégrouper, qui laisse un groupe vidé
  redevenir une opération ordinaire). La règle est dans
  `app.add_to_group_refusal` (sans Qt), qui refuse :
  - une sélection déjà entièrement dans le groupe (rien à faire) ;
  - un groupe dans lui-même ou dans son propre contenu ;
  - une opération reliée au groupe ou à l'un de ses ancêtres, qui
    deviendraient ses ancêtres ;
  - des liaisons qui, remontées, formeraient une boucle.
- **Transformer en groupe** (`app.make_group`, menu contextuel d'une
  opération sans enfant) : l'opération devient un groupe dont le premier
  enfant est une nouvelle opération (« Nouvelle opération », type par
  défaut), placée à la position de l'opération et juste après elle dans
  l'ordre des opérations, puis sélectionnée. L'opération garde ses données
  et ses dépendances. Une seule entrée d'historique (« Transformer en
  groupe »).
- **Dissoudre** transfère les dépendances du groupe à ses enfants, sans
  créer de doublon : un prédécesseur du groupe précède chaque enfant sans
  prédécesseur dans le groupe, et chaque enfant sans successeur dans le
  groupe précède les successeurs du groupe. Le graphe déplié garde ainsi le
  même ordre de fabrication.
- **Affichage dans la vue nodale** :
  - un groupe **déplié** est un cadre (barre de titre et bouton « − ») qui
    entoure ses enfants. Sa taille est calculée à partir d'eux, elle n'est
    pas enregistrée. Déplacer le cadre déplace tout son contenu, ainsi que
    la position du groupe, en une seule entrée d'historique ;
  - un groupe **replié** est un nœud empilé, avec le nombre d'opérations
    qu'il contient à tous les niveaux et un bouton « + ». Le replier le
    place à l'endroit du cadre ; le déplacer déplace aussi son contenu
    caché, qui se retrouve à côté de lui quand on le déplie ;
  - replier ou déplier (bouton « − » / « + » ou menu contextuel) est
    annulable et marque le projet comme modifié : l'état est enregistré
    avec lui. Le double-clic ouvre la fiche de l'opération (voir plus bas) ;
  - une flèche représente une seule dépendance, entre deux éléments du
    même cadre (ou du premier niveau) : ses extrémités sont sœurs. Elle
    est cachée avec elles dans un groupe replié ;
  - les **ports** d'un groupe déplié (au milieu des bords gauche et droit
    de son cadre) sont l'entrée et la sortie visibles de son contenu : des
    liaisons **déduites**, en pointillés fins et sans pointe, vont du
    côté intérieur du port d'entrée vers chaque enfant sans prédécesseur
    parmi ses sœurs, et de chaque enfant sans successeur vers le côté
    intérieur du port de sortie. Elles ne sont ni sélectionnables ni
    cliquables, ne sont pas enregistrées et suivent les modifications
    (annuler / rétablir compris). Elles sont calculées sans Qt par
    `app.group_port_links`. Un groupe replié n'en montre pas ;
  - pendant qu'on déplace la sélection à la souris, l'élément visé (le
    cadre déplié, le groupe replié ou l'opération le plus haut sous la
    souris, hors éléments déplacés) est entouré en **vert** si elle peut
    y entrer, en **rouge** sinon, avec la raison à côté de la souris. La
    relâcher sur un élément valide l'y ajoute ; sur un élément refusé, elle
    est seulement déplacée. Les éléments gardent leur position à l'écran et
    le cadre s'agrandit autour d'eux (une opération qui devient groupe
    s'affiche en cadre autour d'eux) ; sur un groupe replié, ils
    disparaissent dans le groupe, à l'endroit où ils ont été lâchés ;
  - le groupe qui contient déjà l'élément saisi n'est jamais visé : le
    déplacer dans son cadre est un simple déplacement (le cadre suit ses
    enfants). Sortir d'un groupe reste l'action Dégrouper.
- **Liste des opérations** (panneau latéral, masquable depuis le menu
  Affichage) : un arbre de toutes les opérations, avec le préfixe de leur
  type et leur libellé ; un groupe contient la liste indentée de ses enfants.
  - L'arbre est construit par `app.operation_tree`, sans Qt. L'ordre d'un
    niveau est donné par une seule fonction (`app.ordered_children`) :
    l'ordre des opérations du projet pour l'instant, celui des codes quand
    ils existeront.
  - Il est reconstruit après chaque modification (annuler / rétablir
    compris), en gardant les lignes repliées, la sélection et le défilement.
  - Replier une ligne de la liste est un simple état d'affichage : cela ne
    replie pas le groupe dans la vue nodale, et inversement.
  - La sélection est synchronisée dans les deux sens avec la vue nodale.
    Sélectionner une opération cachée dans un groupe replié sélectionne,
    dans la vue nodale, le groupe replié qui la représente, sans le déplier.
  - Sélectionner des lignes (clic ou clavier) centre la vue nodale sur les
    éléments sélectionnés, sans changer le zoom. Une sélection faite dans la
    vue nodale ne la déplace pas.
  - Le menu contextuel d'une ligne propose les actions de celui d'un nœud
    (couper, copier, coller, dupliquer, grouper, dégrouper, type,
    disposition, replier ou déplier et dissoudre pour un groupe, supprimer),
    avec les mêmes commandes. Une ligne hors de la sélection est d'abord
    sélectionnée seule. Les raccourcis (Suppr, Ctrl+X/C/V/D, Ctrl+G,
    Ctrl+Maj+G) agissent de même quand la liste a le focus.
  - Ces actions portent sur les **lignes sélectionnées**, y compris une
    opération cachée dans un groupe replié (et non sur ce groupe), et jamais
    sur les flèches sélectionnées dans la vue nodale. Coller avec un seul
    groupe sélectionné colle dans ce groupe, décalé des copies. La
    disposition (aligner, répartir) porte sur les éléments visibles
    sélectionnés dans la vue nodale.
- **Fiche de l'opération** (panneau latéral « Détails de l'opération », à
  droite, masquable depuis le menu Affichage) : libellé, type, durée,
  description et images de l'opération sélectionnée. Le poste n'y figure pas pour
  l'instant.
  - Le panneau montre les opérations de la **dernière sélection faite par
    l'utilisateur**, dans la vue nodale ou dans la liste. Une opération
    cachée dans un groupe replié, sélectionnée dans la liste, est donc
    affichée elle-même, même si la vue nodale sélectionne le groupe qui la
    représente. La liste signale ses sélections par l'utilisateur
    (`operations_selected`), pas celles où elle suit la vue nodale, ce qui
    évite les boucles.
  - Sans sélection, ou avec plusieurs opérations sélectionnées, un texte
    remplace les champs (« Aucune opération sélectionnée »,
    « 3 opérations sélectionnées »).
  - Chaque champ modifié forme une entrée d'historique, nommée d'après lui
    (« Modifier le libellé »…). Un champ texte est validé par Entrée ou
    quand il perd le focus ; la description, sur plusieurs lignes,
    seulement quand elle perd le focus. Le type et le mode de durée sont
    appliqués dès qu'ils sont choisis. Une valeur inchangée n'enregistre
    rien ; un libellé vide est refusé.
  - La durée se saisit selon les règles de la section « Durées ». Des
    exemples et les conventions (1 j = 8 h, 1 sem = 5 j, 1 mois = 20 j)
    sont rappelés sous le champ et dans son info-bulle. Une saisie invalide
    est signalée dans le champ et n'est pas enregistrée.
  - Pour un groupe, on choisit entre durée saisie et durée calculée ; en
    mode calculé, le champ est en lecture seule et affiche
    `scheduling.effective_duration`, sans le rappel des exemples. La durée
    saisie est conservée.
  - Les champs sont mis à jour après chaque modification (annuler /
    rétablir compris), sauf le texte en cours de saisie dans le champ qui
    a le focus. Les valeurs affichées viennent de `app.operation_details`,
    sans Qt.
  - Double-cliquer sur une opération de la vue nodale la sélectionne,
    affiche le panneau et place le focus sur son libellé.
  - Sous la description, les **images** de l'opération (captures, photos,
    plans), en miniatures, dans l'ordre où elles ont été ajoutées :
    - « Ajouter… » choisit un ou plusieurs fichiers ; on peut aussi
      déposer des fichiers depuis le gestionnaire de fichiers sur la zone
      des miniatures ;
    - « Coller », ou Ctrl+V quand la zone des images a le focus, ajoute
      l'image du presse-papiers (capture d'écran, image copiée) ou les
      fichiers image copiés. Ctrl+V ailleurs (vue nodale) n'ajoute rien ;
    - « Retirer », ou Suppr dans la zone des images, retire les images
      sélectionnées ; le menu contextuel d'une miniature permet aussi de
      l'agrandir ou de la déplacer avant / après ; on peut aussi
      **glisser une miniature** sur une autre pour lui prendre sa place
      (déposée dans la zone vide, elle passe en dernier) ;
    - un double-clic (ou Entrée) ouvre l'image agrandie dans une fenêtre,
      ajustée à sa taille ; la molette zoome, un double-clic la réajuste ;
    - formats acceptés : PNG, JPEG, GIF, BMP et WebP, reconnus à leurs
      premiers octets (`app.image_format`) ; un fichier qui n'est pas une
      image est signalé et ignoré, les autres sont ajoutés ;
    - la **première image** est celle mise en avant : elle est affichée en
      vignette dans le nœud de la vue nodale (à gauche du libellé), pour
      une opération comme pour un groupe replié, et dans la barre de titre
      du cadre d'un groupe déplié. Un groupe sans image propre montre la
      première image trouvée parmi ses descendants, dans l'ordre du projet
      (`app.cover_image`) ; sans aucune image, rien n'est affiché ;
    - chaque action forme une seule entrée d'historique (« Ajouter une
      image », « Ajouter des images », « Retirer l'image », « Déplacer
      l'image »). Une image déjà présente dans l'opération n'est pas
      ajoutée une seconde fois.
  - Les octets des images sont gardés par le `Document`
    (`Document.images`), sous une référence tirée de leur contenu
    (`<empreinte SHA-256>.<extension>`, `app.image_ref`) : une même image
    n'est stockée qu'une fois, même si elle illustre plusieurs opérations.
    Une image retirée reste dans le document jusqu'à sa fermeture, pour
    qu'annuler la retrouve ; l'enregistrement n'écrit que les images
    encore référencées.

### Relier et délier à la souris

- Chaque élément de la vue nodale (opération, groupe replié, cadre d'un
  groupe déplié) porte deux **ports** : une pastille d'**entrée** au milieu
  de son bord gauche et une pastille de **sortie** au milieu de son bord
  droit. Les ports ne s'affichent qu'au survol de leur élément, et sur
  tous les éléments pendant qu'on glisse une liaison (le port où elle
  s'accrocherait est alors rempli). Un port caché n'est pas cliquable.
- Une flèche part du port de sortie de l'élément amont et arrive au port
  d'entrée de l'élément aval, deux éléments sœurs. C'est une courbe de Bézier horizontale : elle quitte la
  sortie vers la droite et entre dans l'entrée par la gauche, la pointe
  sur le bord du port ; une liaison « à rebours » (aval à gauche de
  l'amont) fait une boucle lisible.
- Glisser depuis un port de **sortie** trace une flèche qui suit la
  souris ; la relâcher sur un autre élément crée la dépendance « élément
  glissé → élément visé ». Glisser depuis un port d'**entrée** relie dans
  l'autre sens : l'élément visé devient le prédécesseur. Une seule entrée
  d'historique. Des ports distincts évitent tout conflit avec le
  déplacement des nœuds et la sélection au lasso, sans touche de
  modification (Alt+glisser est souvent pris par le gestionnaire de
  fenêtres sous Linux).
- Pendant le glisser, la cible survolée est entourée en **vert** si la
  liaison est permise, en **rouge** sinon, avec la raison à côté de la
  souris ; sur une cible valide, la flèche s'accroche à son port. Relâcher
  sur une cible refusée ou dans le vide ne fait rien ; Échap annule.
  L'élément glissé lui-même n'est pas entouré. Un élément d'un autre
  niveau est entouré en rouge, avec le groupe à relier à la place.
- La règle est dans `app.link_refusal` (sans Qt) : refus d'une opération
  vers elle-même, d'un doublon, d'une liaison entre un groupe et l'un de
  ses descendants, d'une liaison entre opérations qui ne sont pas sœurs
  et de tout cycle (`domain.would_create_cycle`). Pour des opérations qui
  ne sont pas sœurs, la raison nomme le groupe à relier à la place
  (« Relier plutôt le groupe « … » », d'après `app.groups_to_link_instead`).
  Viser le cadre d'un groupe déplié ou un groupe replié relie le groupe
  lui-même.
- Seul un clic sur une flèche (ou juste à côté) la sélectionne ; elle est
  alors plus épaisse et bleue. La sélection au lasso ne prend que les
  nœuds et les cadres, jamais les flèches ; supprimer des opérations
  supprime quand même leurs dépendances. Suppr, **Édition > Supprimer** ou le menu
  contextuel suppriment ensemble les flèches et les opérations
  sélectionnées, en une seule entrée d'historique
  (`app.remove_elements`). Les liaisons déduites entre les ports d'un
  groupe et ses enfants ne se sélectionnent pas : on supprime les
  dépendances entre enfants, ou celles du groupe.
- **Insérer une opération sur une flèche** A → B la remplace par
  A → nouvelle → B, en une seule entrée d'historique (« Insérer une
  opération », `app.insert_operation`) : un Annuler restaure la flèche
  d'origine. Mêmes gestes que pour créer une opération sur le fond :
  - menu contextuel d'une flèche : « Insérer une opération » (avant
    « Lien principal », case à cocher qui marque la flèche comme lien
    principal de la disposition automatique, dessinée plus épaisse, puis
    « Supprimer ») ;
  - double-clic sur une flèche ;
  - touche Insert : sur la flèche survolée par la souris ; sinon, si une
    seule flèche est sélectionnée, sur celle-ci ; sinon, création habituelle
    sous la souris ou au centre de la vue.

  La nouvelle opération (« Nouvelle opération », type par défaut) est
  centrée sous le pointeur, ou au milieu de la flèche sélectionnée, puis
  sélectionnée seule. Elle est la sœur de A et B : dans le même groupe
  qu'eux, juste après A dans l'ordre des opérations. Aucune boucle ne peut
  apparaître, puisque A → B n'en formait pas.

### Avertissements de validation

- La validation du graphe (`domain.validate`) signale deux cas : les
  **boucles de dépendances** (niveau par niveau ; la vue nodale refuse
  de les créer, mais un fichier peut en contenir, par exemple après la
  migration de liaisons croisées entre sous-groupes) et les **opérations
  isolées**, reliées à aucune autre (ni elles, ni un ancêtre, ni un
  descendant), dans un projet de plus d'une opération.
- `app.validation_warnings` met ces avertissements en forme pour les vues,
  sans Qt : type d'avertissement et opérations concernées (identifiant,
  préfixe du type, libellé), boucles d'abord.
- Dans la **vue nodale**, un élément concerné est entouré en **orange** (le
  contour de sélection, bleu, reste prioritaire), avec le texte des
  avertissements en info-bulle. Un groupe replié porte les avertissements
  des opérations qu'il cache ; le cadre d'un groupe déplié, seulement les
  siens.
- Le panneau **Avertissements** (à gauche, sous la liste des opérations,
  masquable depuis le menu Affichage) les liste, avec leur nombre dans son
  titre (« Aucun avertissement » sinon). Un clic (ou Entrée) sur un
  avertissement sélectionne ses opérations dans la vue nodale et la liste,
  les affiche dans la fiche et fait défiler la vue jusqu'à elles ; une
  opération cachée sélectionne le groupe replié qui la représente.
- Les avertissements sont recalculés après chaque modification (annuler /
  rétablir compris). Ils n'empêchent rien : ce sont des indications.

### Copier, couper, coller, dupliquer

- **Copier** (Ctrl+C), **Couper** (Ctrl+X), **Coller** (Ctrl+V) et
  **Dupliquer** (Ctrl+D) sont dans le menu Édition et le menu contextuel de
  la vue nodale. Ils agissent sur les opérations sélectionnées (les flèches
  seules ne se copient pas).
- La logique est dans `app.clipboard`, sans Qt. `copy_operations` extrait
  les opérations les plus extérieures de la sélection, avec tout leur
  contenu (sous-groupes compris), dans un petit `Project` à part : leurs
  positions, états repliés, types personnalisés utilisés, images, et les
  seules dépendances entre éléments copiés.
- Ce projet passe par le **presse-papiers du système**, au format
  `application/x-baby-plm-operations` : c'est le contenu d'un fichier
  `.bplm` (`persistence.project_to_bytes` / `project_from_bytes`). On peut
  donc coller dans une autre fenêtre de l'application.
- **Coller** (`paste_operations`) insère des copies avec de nouveaux
  identifiants et les mêmes libellés, en une entrée d'historique, puis les
  sélectionne. Le coin supérieur gauche des nœuds collés est placé à la
  souris si elle est sur la vue nodale (ou là où le menu contextuel a été
  ouvert) ; sinon les copies sont décalées de 30 px par rapport aux
  originaux. Elles vont dans le groupe sélectionné s'il est seul
  sélectionné, sinon au premier niveau. Un type personnalisé absent du
  projet cible est remplacé par le type de même préfixe, ou ajouté au
  projet.
- **Dupliquer** (`duplicate_operations`) copie et colle en une action, sans
  toucher au presse-papiers : chaque copie reste dans le groupe de son
  original, décalée de 30 px.
- **Couper** (`cut_operations`) copie puis supprime, en une seule entrée
  d'historique (« Couper »).

### Codes automatiques

> **En réflexion** : cette fonctionnalité est sortie du Jalon 1. La règle
> ci-dessous est une première proposition ; elle doit être revue, notamment
> pour lever l'ambiguïté des lettres de branche imbriquées (au-delà de `Z`,
> `AA` peut se lire comme `A` puis `A`). Voir #39.

Les codes sont **toujours calculés** à partir de la gamme : ils ne sont pas
enregistrés et changent quand on la réorganise. Un code se compose du préfixe
du type, d'un numéro, et éventuellement de lettres de branche (règle « S1 ») :

```
Débit ─┬─► Usinage ───────────────────────────────┐
       └─► Pliage ─┬─► Perçage ───┐               ├─► Soudage ─┬─► Peinture ─┐
                   └─► Taraudage ─┴─► Ébavurage ──┘            └─► Marquage ─┴─► Livraison
 OP1      OP2A / OP2B   OP3BA / OP3BB     OP4B          OP5       OP6A / OP6B     LOG7
```

Règles, appliquées niveau par niveau (entre les enfants d'un même parent) :

1. **Projection** : une dépendance entre deux opérations de niveaux différents
   compte, à chaque niveau, comme une dépendance entre leurs ancêtres
   respectifs (quand ils diffèrent).
2. **Numéro** : rang dans le graphe du niveau, c'est-à-dire 1 + la longueur du
   plus long chemin depuis une opération sans prédécesseur. Le numéro est
   partagé entre les types (`OP6` → `LOG7`).
3. **Lettres de branche** : quand une opération a plusieurs successeurs, chacun
   ouvre une branche identifiée par une lettre (A, B… dans l'ordre de position
   à l'écran : de haut en bas, puis de gauche à droite). La lettre suit la
   branche tant qu'elle se poursuit en ligne simple. Une fourche à l'intérieur
   d'une branche ajoute une lettre (`OP3BA`). Une jonction qui referme toutes
   les branches d'une même fourche retire la lettre correspondante. Plusieurs
   opérations sans prédécesseur sont traitées comme les branches d'une fourche.
4. **Règle de secours** : quand une partie du graphe n'est pas un emboîtement
   propre de fourches et de jonctions (par exemple une liaison entre deux
   branches), ses opérations reçoivent une lettre par rang : une lettre
   seulement si plusieurs opérations ont le même numéro (règle « S2 »).
5. **Groupes** : les enfants d'un groupe sont numérotés à partir du code du
   groupe sans son préfixe, suivi d'un point, chacun avec le préfixe de son
   propre type : le groupe `ASM2` contient `OP2.1`, `LOG2.2A`…

## Format de fichier

Un projet = un fichier `.bplm`, qui est une archive zip contenant :
- `project.json` : le modèle, en UTF-8, indenté et dans un ordre de clés
  stable pour rester lisible et comparable (diff) ;
- `images/<référence>` : les illustrations des opérations, une par
  `ImageRef` (la référence est un simple nom de fichier).

Le projet reste ainsi un seul fichier, facile à partager par mail ou sur un
espace commun.

Structure de `project.json` (version 3) :

```json
{
  "format_version": 3,
  "project": {
    "name": "Châssis",
    "start_date": "2026-03-02",
    "operation_types": [{ "id": "a3f0…", "name": "Contrôle", "prefix": "CTL" }],
    "operations": [
      {
        "id": "8c1e…",
        "type": "fabrication",
        "parent": "4f02…",
        "label": "Découpe",
        "description": "",
        "estimated_duration_seconds": 5400,
        "duration_mode": "manual",
        "resource": "Scie",
        "images": ["decoupe.png"]
      }
    ],
    "dependencies": [{ "upstream": "8c1e…", "downstream": "71d9…" }]
  },
  "layout": {
    "mode": "manual",
    "positions": { "8c1e…": { "x": 0.0, "y": 120.5 } },
    "collapsed": ["4f02…"],
    "main_links": [{ "upstream": "8c1e…", "downstream": "71d9…" }]
  }
}
```

- Les identifiants d'opérations sont des UUID, les dates sont au format
  ISO 8601, les durées un nombre **entier de secondes** (`null` si non
  renseignée).
- `operation_types` ne liste que les **types personnalisés**, dans leur
  ordre de création : les types de base existent dans tous les projets et
  leurs identifiants (`fabrication`, `assembly`, `logistics`) sont stables.
- Chaque opération porte son `type` (identifiant d'un type de base ou
  personnalisé), son groupe `parent` (`null` au premier niveau) et son
  `duration_mode` : `manual` (durée saisie) ou `computed` (calculée à partir
  des enfants).
- Une dépendance ne relie que des opérations sœurs (même `parent`) : un
  fichier qui en contient une autre est refusé.
- L'ordre des types, des opérations et des dépendances est conservé. Un
  groupe peut figurer après ses enfants dans la liste des opérations : les
  parents sont rattachés une fois toutes les opérations lues.
- La section `layout`, à part du modèle métier, contient le mode de
  disposition (`mode`, facultatif : `manual` par défaut), les positions des
  nœuds, la liste des groupes **repliés** (`collapsed`, dans l'ordre des
  opérations) et les **liens principaux** de la disposition automatique
  (`main_links`, facultatif : aucun par défaut, dans l'ordre des
  dépendances ; chacun doit désigner une dépendance existante).
- `persistence` expose `save_project(chemin, projet, images)` et
  `load_project(chemin) -> LoadedProject(project, images)` : le domaine ne
  porte que les références d'images, leurs octets voyagent à côté. Seules
  les images référencées par une opération sont écrites ; une image
  référencée mais absente est une erreur.
- L'écriture est atomique : fichier temporaire dans le même dossier, puis
  renommage (`os.replace`).
- À l'ouverture, `format_version` est lu et les migrations
  `vN → vN+1` (registre dans `persistence/migration.py`) sont appliquées à
  la suite ; une version inconnue ou plus récente est refusée.
- Migration v1 → v2 : les opérations deviennent des opérations de
  fabrication de premier niveau, à durée saisie ; le projet n'a ni type
  personnalisé ni groupe replié.
- Migration v2 → v3 : les dépendances ne relient plus que des opérations
  sœurs. Chaque dépendance entre niveaux différents est remontée au niveau
  où ses extrémités sont sœurs, sans doublon (`domain.lift_links`). Une
  liaison croisée entre deux sous-groupes (A1 → B1 et B2 → A2) devient un
  cycle A → B → A : il est gardé et signalé par les avertissements de
  validation, rien n'est perdu en silence. Un fichier ouvert dans une
  version ancienne est enregistré dans la version courante.
- Toutes les erreurs de lecture ou d'écriture héritent de
  `ProjectFileError` (archive invalide, `project.json` absent, JSON
  invalide, contenu invalide, version non prise en charge, image
  manquante) ; seules les erreurs système (`OSError`) sont propagées
  telles quelles.

## Mode présentation

Le mode présentation est une vue de plus sur le même modèle, pas un modèle à
part :

- l'**ordre des étapes** est une fonction pure du `domain`
  (`presentation_order`) : tri de Kahn avec départage par la position des
  nœuds (de gauche à droite, puis de haut en bas ; les nœuds sans position
  passent après, dans l'ordre d'ajout), en deux stratégies
  (`PresentationStrategy`) :
  - **par branche** : une opération par étape ; la branche en cours est
    poursuivie tant que possible, et une branche arrêtée à une jonction
    laisse la place à la dernière branche ouverte ;
  - **par niveau** : les opérations prêtes en même temps forment une étape ;
- chaque niveau de la hiérarchie est ordonné à part (les dépendances ne
  relient que des sœurs). Un **groupe** est présenté d'un bloc : une étape
  l'introduit (titre, description, images), puis son contenu suit. Chaque
  étape (`PresentationStep`) porte les groupes qui la contiennent, du plus
  extérieur au plus proche, pour afficher son contexte ;
- la vue fournit les positions affichées (en disposition automatique, ce ne
  sont pas celles du projet). Un cycle lève `PresentationCycleError` ;
- le **diaporama plein écran** et le **parcours caméra** sur le graphe sont
  deux vues `ui` qui consomment cette même suite d'étapes ;
- l'**export PowerPoint** (`export`) consomme lui aussi cette suite.

Les cycles étant interdits dans l'éditeur, l'ordre existe toujours.

### Diaporama

- Menu **Présentation › Diaporama…** (F5) : une boîte demande la stratégie
  d'ordre (choix gardé pour le lancement suivant), puis
  `ui.slideshow.SlideshowWindow` s'ouvre en plein écran. Elle est modale :
  le projet n'est pas modifié pendant la présentation.
- Chaque étape affiche, pour chacune de ses opérations, le type (et, pour un
  groupe, son nombre d'opérations), le libellé, la description et les
  images, qui prennent toute la hauteur restante. Thème clair, sur fond
  gris. En haut : le fil d'Ariane des groupes englobants ; en bas à droite :
  le numéro de l'étape (n / N).
- En haut à droite, à côté du titre, une **minimap** reprend la vue nodale
  (`NodeScene.item_outlines`) : l'étape affichée ressort, les nœuds déjà
  présentés sont grisés. Un groupe replié représente son contenu ; le cadre
  d'un groupe déplié n'est en cours que sur son étape d'introduction et
  n'est grisé qu'une fois tout son contenu présenté.
- Pas de transition entre les étapes, ni d'aide à la navigation à l'écran.
- Navigation : flèches, Espace, Page préc. / suiv., Début / Fin, Échap pour
  quitter ; clic gauche ou molette vers le bas pour avancer, clic droit ou
  molette vers le haut pour reculer.
- Les positions de départage sont celles affichées par la vue nodale
  (`NodeScene.displayed_positions`), en disposition manuelle comme
  automatique. Un projet vide ou un cycle empêche le lancement, avec un
  message.

### Parcours caméra

- Menu **Présentation › Parcours caméra…** (Maj+F5) : la même boîte demande
  la stratégie d'ordre (choix partagé avec le diaporama), puis
  `ui.camera_tour.CameraTourWindow` s'ouvre en plein écran : une seconde
  vue (`QGraphicsView`) de la même `NodeScene`, sur fond gris clair.
- À chaque étape, la vue se recentre et zoome sur les éléments de l'étape
  par un mouvement animé (`QVariantAnimation` sur le rectangle affiché,
  `fitInView` à chaque image, 0,6 s). Une marge garde un peu de contexte
  autour, et le zoom ne dépasse pas la taille réelle : un nœud seul n'occupe
  pas tout l'écran.
- Une **carte** à gauche de l'écran montre en grand chaque opération de
  l'étape : type (et, pour un groupe, son nombre d'opérations), titre en
  entier (sur plusieurs lignes si besoin, alors qu'il est tronqué sur le
  nœud) et image de couverture (`app.cover_image`), à la place qui reste.
  La caméra cadre l'étape dans le reste de l'écran, à droite de la carte.
- L'étape en cours est entourée en bleu ; les éléments déjà présentés sont
  grisés (teinte grise et transparence), ceux à venir atténués (très
  transparents). Le cadre d'un groupe dont le contenu est en cours reste
  normal ; un groupe replié représente son contenu, comme dans la minimap.
  Les flèches suivent leurs extrémités (atténuées si l'une est à venir).
- Lecture seule : la vue n'est pas interactive (aucun événement n'atteint la
  scène) et la fenêtre est modale. L'apparence des éléments (opacité,
  effet) et la sélection sont changées pendant le parcours et restaurées à
  sa fermeture.
- Même navigation que le diaporama (module `ui.step_navigation`), sans aide
  à l'écran ; numéro « n / N » en bas à droite.

### Export PowerPoint

- Menu **Présentation › Exporter en PowerPoint…** : la même boîte demande la
  stratégie d'ordre (choix partagé avec le diaporama), puis le fichier
  `.pptx` (proposé à côté du projet, extension ajoutée si besoin).
- `export.pptx.export_presentation` écrit le fichier avec **python-pptx**,
  sans Qt : une diapositive de **vue d'ensemble** (titre = nom du fichier
  projet, image du graphe complet), puis une diapositive par étape de
  `presentation_order`, avec la mise en page du diaporama : fond gris clair,
  fil d'Ariane des groupes, type, libellé et description, images qui
  prennent toute la hauteur restante (proportions gardées), minimap en haut
  à droite, numéro « n / N » en bas à droite, sans transitions.
- Les images du graphe sont rendues par l'interface
  (`ui.presentation_export`) et fournies à l'export (`GraphPictures`) :
  le graphe tel qu'affiché dans la vue nodale, sans la sélection, et une
  minimap par étape, dessinée par le widget du diaporama. Les textes qui
  dépendent de la langue sont fournis par `SlideTexts`.
- PowerPoint ne mesure pas les textes à l'écriture : la hauteur des textes
  d'une étape est estimée d'après leur longueur, pour placer les images
  dessous, et plafonnée à 45 % de la diapositive.

### Alignement et répartition

- Menu **Disposition** (et sous-menu du menu contextuel d'un nœud) : aligner à
  gauche, au centre, à droite, en haut, au milieu, en bas (au moins deux
  éléments sélectionnés) ; répartir horizontalement ou verticalement
  (au moins trois).
- Les calculs sont des fonctions pures de `app.arrangement`
  (`alignment_offsets`, `distribution_offsets`) sur les rectangles des
  éléments fournis par la vue. Le premier et le dernier élément d'une
  répartition ne bougent pas.
- Seuls les éléments les plus extérieurs de la sélection comptent. Un cadre
  déplacé, comme un groupe replié, emporte son contenu. Chaque action est une
  seule entrée d'historique.

### Disposition automatique

- Le projet a un **mode de disposition** (`Project.layout_mode`,
  `LayoutMode`) : manuel (par défaut) ou automatique. Il est enregistré
  dans la section `layout` du fichier (`"mode": "manual"` ou
  `"automatic"`) ; un fichier sans cette clé est en mode manuel.
- L'algorithme est une fonction pure de `app.auto_layout`
  (`automatic_layout`), sur les tailles des éléments fournies par la vue
  (`LayoutMetrics`) :
  - disposition en **couches**, de gauche à droite dans le sens des
    dépendances : la couche d'un élément est la longueur du plus long
    chemin qui y mène ;
  - les éléments d'une couche sont **empilés verticalement**, dans un ordre
    qui limite les croisements des flèches (heuristique du barycentre, les
    flèches longues passant par des points virtuels dans les couches
    qu'elles traversent) ;
  - un élément **prolonge la ligne de son prédécesseur** : on ne change de
    ligne qu'à une **fourchette**, où le premier successeur continue tout
    droit et les suivants s'empilent en dessous. À une **jonction**,
    l'élément prolonge la ligne de son prédécesseur le plus haut ; les
    autres branches le rejoignent sans bouger. Les lignes sont ensuite
    remontées aussi haut que leurs voisins de couche le permettent. Le
    haut et le bas suivent l'ordre des couches, qui part de l'ordre des
    opérations et n'est remanié que pour éviter des croisements ;
  - un **lien principal** (`Project.main_links`) impose ce choix : ses deux
    opérations restent sur la même ligne. À une fourchette, son successeur
    passe en premier (sauf si cela ajoute un croisement) et continue tout
    droit ; à une jonction, l'élément suit la ligne de ce prédécesseur.
    Une opération a au plus un lien principal entrant et un sortant : en
    marquer un démarque l'autre, dans la même entrée d'historique
    (`app.set_main_link`). Le marquage est une donnée de présentation,
    supprimée avec sa dépendance et restaurée avec elle par Annuler ;
    insérer une opération sur un lien principal rend principaux les deux
    nouveaux liens ;
  - une flèche longue garde son **couloir** (ses points virtuels occupent
    une place dans les couches traversées) ; elle est dessinée droite sur
    la ligne de son départ et ne s'incurve qu'avant son arrivée, pour ne
    pas passer derrière un nœud ;
  - un **groupe déplié** est disposé récursivement : son contenu est
    organisé dans le cadre, et le cadre est un bloc à son niveau : chaque
    niveau ne tient compte que des dépendances entre ses éléments, qui sont
    sœurs. Un groupe replié est un nœud ; son contenu caché suit son
    déplacement ;
  - un cycle (possible dans un fichier, après la migration de liaisons
    croisées entre sous-groupes) est rompu pour la disposition ;
  - la disposition part de l'origine de la scène.
- Menu **Disposition** (et sous-menu du menu contextuel) :
  - « Disposition automatique » (case à cocher) : les positions affichées
    sont recalculées à chaque modification et ne sont pas enregistrées ; on
    ne déplace pas les nœuds à la main, et l'alignement, la répartition et
    « Organiser » sont désactivés. Les positions manuelles enregistrées
    restent dans le projet ;
  - la décocher repasse en mode manuel en enregistrant les positions
    calculées, point de départ de la disposition manuelle ;
  - « Organiser » (mode manuel) applique la disposition automatique une
    fois ;
  - chacune de ces actions est une seule entrée d'historique
    (`app.set_layout_mode`, `app.organize`).
