# Kilima 360 — Inventaire physique (application hors ligne)

Application autonome pour le comptage physique de fin d'année des dépôts
(KAKO Likasi, KAKO Kolwezi, bar et restaurant du Guest House Relax).

## Remise aux agents

Copier **`Kilima360-Inventaire.html`** (un seul fichier) sur l'ordinateur du
gestionnaire — clé USB, WhatsApp, e-mail. Il s'ouvre par **double-clic** dans
n'importe quel navigateur et fonctionne **sans internet**.

## Utilisation par l'agent

1. Choisir le site (les sites KAKO préchargent le catalogue de 526 articles)
   et saisir son nom → « Commencer le comptage ».
2. Rechercher un article (nom, référence, code), appuyer sur **Compter**,
   saisir la quantité et l'emplacement. Un article retrouvé ailleurs dans le
   dépôt se **recompte** : les comptages s'additionnent (chaque ligne garde
   son emplacement et son heure, et peut être retirée).
3. Article introuvable → « + Nouvel article » (référence NV-0001… proposée).
3bis. **Chaque fin de journée**, jusqu'au 31/12 : bouton **« ± Mvt »** sur les
   articles déjà comptés pour noter ce qui a bougé APRÈS le comptage —
   vente (sortie), achat reçu (entrée), casse, retour — avec le n° de
   facture. Le stock final = quantité comptée + achats − ventes ; c'est ce
   stock final que le fichier d'export transmet à Kilima 360, article par
   article, avec le détail des mouvements. Une sortie supérieure au stock
   du jour est refusée.
4. Tout est enregistré automatiquement sur l'ordinateur ; le menu
   « Exporter / outils » permet en plus de **sauvegarder le fichier de
   travail** (clé USB) et de le reprendre sur un autre poste.

## Retour vers Kilima 360

À la fin, l'agent clique **« Fichier pour KILIMA 360 (.json) »** et remet le
fichier au DFI. Dans l'ERP : société concernée → Stocks & inventaires →
Rapports → Inventaires & écarts → **« Importer un comptage (.json) »** →
choisir le dépôt. L'import crée les articles inconnus au catalogue puis un
inventaire **brouillon** ; le stock n'est ajusté qu'à la validation
comptable / DFI (écritures d'écart automatiques). Pour le démarrage en live,
valider l'inventaire fixe le stock initial de chaque dépôt.

Le menu propose aussi un export **CSV** (Excel) et un **rapport imprimable**
avec zones de signature (agent, gestionnaire, DFI).

## Régénérer l'application

`_gabarit.html` est le modèle (le marqueur `__CATALOGUE__` reçoit la liste
d'articles en JSON : `reference`, `designation`, `categorie`, `unite`,
`prix_achat`, `prix_vente`). Pour mettre à jour le catalogue embarqué,
remplacer le JSON et réécrire `Kilima360-Inventaire.html`.
