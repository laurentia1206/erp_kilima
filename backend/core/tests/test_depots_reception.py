"""Dépôt de réception des achats et dépôts de transit (demande de Laurent) :
le stock suit le flux physique — une livraison au point de vente entre dans
SON dépôt, une vente directe (achetée au groupe, livrée au client final)
transite par un dépôt « transit » qui doit revenir à zéro."""
from datetime import date

from django.test import TestCase
from rest_framework.test import APIClient

from apps.commercial.models import Commande, Facture, LigneCommande, LigneDevis
from apps.groupe import services as intersociete_lib
from apps.stocks.models import Article, Depot, InventaireDepot, MouvementStock, StockDepot
from core.config_views import _inserer_affectation
from core.models import Role, Societe, Tiers, Utilisateur


def _solde(depot_id, article_id):
    sd = StockDepot.objects.filter(depot_id=depot_id, article_id=article_id).first()
    return float(sd.qte) if sd else 0.0


class DepotReceptionTests(TestCase):
    def setUp(self):
        self.soc = Societe.objects.create(code='KAK', nom='KAKO SARL')
        user = Utilisateur.objects.create(email='dfi@test.local', nom='DFI',
                                          password_hash='unused')
        role, _ = Role.objects.get_or_create(code='DFI', defaults={'libelle': 'DFI'})
        _inserer_affectation(user.id, self.soc.id, role.id)
        self.client = APIClient()
        self.client.force_authenticate(user)
        self.user = user
        self.art = Article.objects.create(societe_id=self.soc.id, code='CIM',
                                          designation='Ciment 42.5N', unite='Sac',
                                          taux_tva=0, gere_stock=True)
        self.fournisseur = Tiers.objects.create(societe_id=self.soc.id,
                                                type='fournisseur', code='FRS',
                                                nom='Fournisseur externe')

    def _depot(self, code, libelle, type_depot='dedie'):
        r = self.client.post(f'/api/stock/depots?societe_id={self.soc.id}',
                             {'code': code, 'libelle': libelle, 'type': type_depot},
                             format='json')
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def test_reception_au_depot_du_point_de_vente(self):
        pv_depot = self._depot('PV-KOLWEZI', 'Magasin Kolwezi')
        r = self.client.post(f'/api/commercial/commandes?societe_id={self.soc.id}', {
            'tiers_id': str(self.fournisseur.id),
            'depot_reception_id': pv_depot['id'],
            'lignes': [{'article_id': str(self.art.id), 'designation': 'Ciment 42.5N',
                        'qte': 100, 'prix_unitaire': 10, 'taux_tva': 0}],
        }, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        cmd = r.json()
        self.assertEqual(cmd['depot_reception'], 'Magasin Kolwezi')
        ligne_id = cmd['lignes'][0]['id']
        r = self.client.post(f"/api/commercial/commandes/{cmd['id']}/receptionner", {
            'lignes': [{'ligne_commande_id': ligne_id, 'qte_recue': 100}],
        }, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        central = Depot.objects.get(societe_id=self.soc.id, type='central')
        self.assertEqual(_solde(pv_depot['id'], self.art.id), 100.0)
        self.assertEqual(_solde(central.id, self.art.id), 0.0)

    def test_depot_invalide_refuse(self):
        autre = Societe.objects.create(code='AUT', nom='Autre société')
        intrus = Depot.objects.create(societe_id=autre.id, code='X',
                                      libelle='Dépôt intrus')
        r = self.client.post(f'/api/commercial/commandes?societe_id={self.soc.id}', {
            'tiers_id': str(self.fournisseur.id),
            'depot_reception_id': str(intrus.id),
            'lignes': [{'designation': 'Ciment', 'qte': 1, 'prix_unitaire': 1}],
        }, format='json')
        self.assertEqual(r.status_code, 400, r.content)

    def test_vente_directe_via_transit_puis_solde(self):
        transit = self._depot('TRANSIT', 'Transit — ventes directes', 'transit')
        # Achat intersociété reçu au transit
        ven = Societe.objects.create(code='DAK', nom='DAKAM Sarl')
        _inserer_affectation(self.user.id, ven.id,
                             Role.objects.get(code='DFI').id)
        frs_groupe = Tiers.objects.create(societe_id=self.soc.id, type='fournisseur',
                                          code='DAK', nom='DAKAM Sarl',
                                          intra_groupe=True, societe_liee_id=ven.id)
        cmd = Commande.objects.create(societe_id=self.soc.id, numero='PO-T1',
                                      tiers_id=frs_groupe.id,
                                      date_commande=date.today(),
                                      depot_reception_id=transit['id'])
        LigneCommande.objects.create(commande_id=cmd.id, article_id=self.art.id,
                                     designation='Ciment 42.5N', qte=300,
                                     prix_unitaire=10, taux_tva=0)
        devis = intersociete_lib.creer_devis_miroir_commande(cmd, self.user.id)
        devis.statut = 'confirme'
        devis.save(update_fields=['statut'])
        LigneDevis.objects.filter(devis_id=devis.id).update(qte_livree=300)
        r = self.client.post(f'/api/intersociete/commandes/{cmd.id}/receptionner', {
            'lignes': [{'ligne_commande_id': str(
                LigneCommande.objects.get(commande_id=cmd.id).id),
                'qte_bon': 300, 'qte_mauvais': 0, 'qte_manquante': 0}],
        }, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(_solde(transit['id'], self.art.id), 300.0)
        # Le rapport signale le transit non soldé
        r = self.client.get(f'/api/stock/transit?societe_id={self.soc.id}').json()
        self.assertEqual(r['valeur_totale'], 3000.0)
        self.assertFalse(r['depots'][0]['solde'])
        # Vente au client final depuis le transit → transit soldé
        client_final = Tiers.objects.create(societe_id=self.soc.id, type='client',
                                            code='CLI', nom='Client final')
        r = self.client.post(f'/api/commercial/factures?societe_id={self.soc.id}', {
            'type': 'vente', 'tiers_id': str(client_final.id),
            'depot_id': transit['id'],
            'lignes': [{'article_id': str(self.art.id), 'designation': 'Ciment 42.5N',
                        'qte': 300, 'prix_unitaire': 12, 'taux_tva': 0}],
        }, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(_solde(transit['id'], self.art.id), 0.0)
        r = self.client.get(f'/api/stock/transit?societe_id={self.soc.id}').json()
        self.assertEqual(r['valeur_totale'], 0.0)
        self.assertTrue(r['depots'][0]['solde'])

    def test_exploitation_par_point_de_vente(self):
        pv_depot = self._depot('PV-LIK', 'Magasin Likasi')
        r = self.client.post(f'/api/commercial/points-vente?societe_id={self.soc.id}',
                             {'code': 'PVL', 'libelle': 'PV Likasi',
                              'depot_id': pv_depot['id']}, format='json')
        if r.status_code != 201:   # la route peut différer : création directe
            from apps.commercial.models import PointVente
            pv = PointVente.objects.create(societe_id=self.soc.id, code='PVL',
                                           libelle='PV Likasi',
                                           depot_id=pv_depot['id'])
        else:
            from apps.commercial.models import PointVente
            pv = PointVente.objects.get(societe_id=self.soc.id, code='PVL')
        jour = date.today()
        Facture.objects.create(societe_id=self.soc.id, type='vente', numero='FV-X1',
                               tiers_id=self.fournisseur.id, date_facture=jour,
                               point_vente_id=pv.id, total_ht=500, statut='payee')
        MouvementStock.objects.create(societe_id=self.soc.id, article_id=self.art.id,
                                      depot_id=pv_depot['id'], date_mvt=jour,
                                      sens='sortie', qte=30, cout_unitaire=10,
                                      valeur=300, type_operation='vente',
                                      reference='FV-X1')
        InventaireDepot.objects.create(societe_id=self.soc.id, numero='INV-1',
                                       depot_id=pv_depot['id'], date_inventaire=jour,
                                       statut='valide', ecart_valeur=-25)
        r = self.client.get(f'/api/stock/exploitation-pv?societe_id={self.soc.id}')
        self.assertEqual(r.status_code, 200, r.content)
        ligne = next(l for l in r.json()['lignes'] if l['point_vente'] == 'PV Likasi')
        self.assertEqual(ligne['ca_ht'], 500.0)
        self.assertEqual(ligne['cout_marchandises'], 300.0)
        self.assertEqual(ligne['marge'], 200.0)
        self.assertEqual(ligne['ecarts_inventaire'], -25.0)
        self.assertEqual(ligne['resultat'], 175.0)
