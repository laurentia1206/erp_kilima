"""Service à table (mode salle du POS) : tables nommées par point de vente,
addition ouverte côté serveur (elle survit au changement de poste), ajout de
lignes au fil du service, transfert et fusion de tables, puis encaissement de
l'addition par le circuit de vente POS."""
from django.test import TestCase
from rest_framework.test import APIClient

from core.config_views import _inserer_affectation
from core.models import Societe, Utilisateur, Role
from apps.commercial.models import AdditionTable, LigneAddition, PointVente, TableSalle
from apps.stocks.models import Article
from apps.tresorerie.models import Caisse


class TablesSalleTests(TestCase):
    def setUp(self):
        self.soc = Societe.objects.create(code='QS', nom='Resto salle')
        self.dfi = Utilisateur.objects.create(email='dfi@salle.local', nom='DFI',
                                              password_hash='unused')
        role, _ = Role.objects.get_or_create(code='DFI', defaults={'libelle': 'DFI'})
        _inserer_affectation(self.dfi.id, self.soc.id, role.id)
        self.client = APIClient()
        self.client.force_authenticate(self.dfi)
        self.caisse = Caisse.objects.create(societe_id=self.soc.id, libelle='Caisse bar',
                                            compte_comptable='5711', est_principale=True)
        self.pv = PointVente.objects.create(societe_id=self.soc.id, code='BAR',
                                            libelle='Bar', caisse_id=self.caisse.id)
        self.plat = Article.objects.create(societe_id=self.soc.id, code='PLAT1',
                                           designation='Poulet mayo', nature='plat',
                                           prix_vente=12, gere_stock=False,
                                           assujetti_tva=False)
        self.base = f'societe_id={self.soc.id}'

    def _table(self, libelle='T1'):
        r = self.client.post(f'/api/commercial/pos/tables?{self.base}',
                             {'point_vente_id': str(self.pv.id), 'libelle': libelle},
                             format='json')
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def _ouvrir(self, table_id, **extra):
        r = self.client.post(f'/api/commercial/pos/additions?{self.base}',
                             {'table_id': table_id, **extra}, format='json')
        return r

    def test_tables_configurables_et_doublon_refuse(self):
        t = self._table('Terrasse 1')
        # Doublon (même point de vente, même nom) : refusé.
        r = self.client.post(f'/api/commercial/pos/tables?{self.base}',
                             {'point_vente_id': str(self.pv.id),
                              'libelle': 'terrasse 1'}, format='json')
        self.assertEqual(r.status_code, 409, r.content)
        # Renommage et désactivation.
        r = self.client.patch(f"/api/commercial/pos/tables/{t['id']}?{self.base}",
                              {'libelle': 'Terrasse 2', 'actif': False}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['libelle'], 'Terrasse 2')
        self.assertFalse(r.json()['actif'])
        # Une table désactivée ne reçoit pas d'addition.
        self.assertEqual(self._ouvrir(t['id']).status_code, 409)

    def test_addition_ouverture_lignes_et_statut_en_grille(self):
        t = self._table()
        r = self._ouvrir(t['id'], couverts=4)
        self.assertEqual(r.status_code, 201, r.content)
        addition = r.json()
        self.assertEqual(addition['statut'], 'ouverte')
        self.assertEqual(addition['couverts'], 4)
        # Une seule addition ouverte par table.
        self.assertEqual(self._ouvrir(t['id']).status_code, 409)
        # Ajout de lignes au fil du service (remplacement du contenu).
        r = self.client.put(
            f"/api/commercial/pos/additions/{addition['id']}/lignes?{self.base}",
            {'lignes': [{'article_id': str(self.plat.id), 'qte': 2}],
             'note': 'Sans piment'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        corps = r.json()
        self.assertEqual(corps['nb_lignes'], 1)
        self.assertEqual(corps['total_ttc'], 24.0)
        self.assertEqual(corps['note'], 'Sans piment')
        self.assertEqual(corps['lignes'][0]['prix'], 12.0)  # prix serveur
        # La grille des tables montre la table occupée avec le total.
        r = self.client.get(f'/api/commercial/pos/tables?{self.base}'
                            f'&point_vente_id={self.pv.id}')
        self.assertEqual(r.status_code, 200, r.content)
        carte = r.json()[0]
        self.assertEqual(carte['addition']['total_ttc'], 24.0)
        # Une matière première reste invendable en salle.
        farine = Article.objects.create(societe_id=self.soc.id, code='FAR',
                                        designation='Farine',
                                        nature='matiere_premiere', compte_stock='32')
        r = self.client.put(
            f"/api/commercial/pos/additions/{addition['id']}/lignes?{self.base}",
            {'lignes': [{'article_id': str(farine.id), 'qte': 1}]}, format='json')
        self.assertEqual(r.status_code, 400, r.content)

    def test_transfert_et_fusion_de_tables(self):
        t1, t2, t3 = self._table('T1'), self._table('T2'), self._table('T3')
        a1 = self._ouvrir(t1['id']).json()
        self.client.put(f"/api/commercial/pos/additions/{a1['id']}/lignes?{self.base}",
                        {'lignes': [{'article_id': str(self.plat.id), 'qte': 1}]},
                        format='json')
        # Transfert vers une table libre.
        r = self.client.post(
            f"/api/commercial/pos/additions/{a1['id']}/transferer?{self.base}",
            {'table_id': t2['id']}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['table_id'], t2['id'])
        # Transfert vers une table occupée : refusé (fusion exigée).
        a3 = self._ouvrir(t3['id']).json()
        r = self.client.post(
            f"/api/commercial/pos/additions/{a1['id']}/transferer?{self.base}",
            {'table_id': t3['id']}, format='json')
        self.assertEqual(r.status_code, 409, r.content)
        # Fusion : les lignes rejoignent l'addition cible, la source se ferme.
        self.client.put(f"/api/commercial/pos/additions/{a3['id']}/lignes?{self.base}",
                        {'lignes': [{'article_id': str(self.plat.id), 'qte': 3}]},
                        format='json')
        r = self.client.post(
            f"/api/commercial/pos/additions/{a1['id']}/fusionner?{self.base}",
            {'table_id': t3['id']}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        corps = r.json()
        self.assertEqual(corps['id'], a3['id'])
        self.assertEqual(corps['nb_lignes'], 2)
        self.assertEqual(corps['total_ttc'], 48.0)
        source = AdditionTable.objects.get(id=a1['id'])
        self.assertEqual(source.statut, 'fusionnee')
        self.assertEqual(str(source.fusion_addition_id), a3['id'])
        self.assertEqual(LigneAddition.objects.filter(addition_id=a1['id']).count(), 0)
        # La table T2 est redevenue libre.
        r = self.client.get(f'/api/commercial/pos/tables?{self.base}')
        libres = {c['libelle']: c['addition'] for c in r.json()}
        self.assertIsNone(libres['T1'])
        self.assertIsNone(libres['T2'])
        self.assertIsNotNone(libres['T3'])

    def test_annulation_et_encaissement_soldent_l_addition(self):
        t1, t2 = self._table('T1'), self._table('T2')
        # Annulation : la table se libère, rien n'est encaissé.
        a = self._ouvrir(t1['id']).json()
        r = self.client.post(
            f"/api/commercial/pos/additions/{a['id']}/annuler?{self.base}",
            {'motif': 'Client parti'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['statut'], 'annulee')
        # Encaissement par le circuit de vente POS : session de caisse requise.
        a = self._ouvrir(t2['id']).json()
        self.client.put(f"/api/commercial/pos/additions/{a['id']}/lignes?{self.base}",
                        {'lignes': [{'article_id': str(self.plat.id), 'qte': 2}]},
                        format='json')
        r = self.client.post(f'/api/caisse/{self.caisse.id}/ouvrir',
                             {'fond_initial_usd': 100, 'fond_initial_cdf': 0,
                              'billetage_usd': {'100': 1}}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        vente = {'point_vente_id': str(self.pv.id), 'addition_id': a['id'],
                 'lignes': [{'article_id': str(self.plat.id), 'qte': 2}],
                 'paiements': [{'mode': 'espece', 'devise': 'USD', 'montant': 24}]}
        r = self.client.post(f'/api/commercial/pos/vente?{self.base}', vente,
                             format='json')
        self.assertEqual(r.status_code, 201, r.content)
        ticket = r.json()
        self.assertEqual(ticket['total_ttc'], 24.0)
        solde = AdditionTable.objects.get(id=a['id'])
        self.assertEqual(solde.statut, 'encaissee')
        self.assertEqual(str(solde.facture_id), ticket['id'])
        # Une addition encaissée ne se réencaisse pas.
        r = self.client.post(f'/api/commercial/pos/vente?{self.base}', vente,
                             format='json')
        self.assertEqual(r.status_code, 409, r.content)
        # La table est libre pour le service suivant.
        self.assertEqual(self._ouvrir(t2['id']).status_code, 201)
