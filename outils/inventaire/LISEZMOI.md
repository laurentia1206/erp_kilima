# Kilima 360 — Inventaire physique (application hors ligne)

Application autonome pour le comptage physique de fin d'année des dépôts
(KAKO Likasi, KAKO Kolwezi, bar et restaurant du Guest House Relax).

## Remise aux agents

Copier **`Kilima360-Inventaire.html`** (un seul fichier) sur l'ordinateur du
gestionnaire — clé USB, WhatsApp, e-mail. Il s'ouvre par **double-clic** dans
n'importe quel navigateur et fonctionne **sans internet**.

> ⚠ **Ne pas travailler dans un aperçu.** Si le fichier est ouvert par un lien
> (aperçu Claude, WhatsApp, Drive…), rien n'est enregistré et les
> téléchargements peuvent être bloqués : l'application affiche alors un bandeau
> rouge qui explique quoi faire — télécharger le fichier (bouton ⬇ de
> l'aperçu), le retrouver dans Téléchargements, puis l'ouvrir par double-clic.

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
4. En fin de journée, bouton **« 💾 Enregistrer la journée »** (en haut) :
   télécharge la copie de secours du travail (à garder sur clé USB). Tout
   est de toute façon enregistré automatiquement sur l'ordinateur, site par
   site ; le menu « Exporter / outils » permet aussi de reprendre un fichier
   de travail sur un autre poste.
5. Bouton **« ⟵ Changer de site »** (en haut) : retour à l'écran de
   démarrage sans rien perdre — chaque site garde son comptage sur
   l'ordinateur, et l'écran de démarrage liste les comptages en cours avec
   un bouton « Continuer ».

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
