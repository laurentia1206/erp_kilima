"""Référentiels de trésorerie : suppression d'une caisse ou d'un point de
vente créés par erreur, gestion des comptes bancaires (demande de Laurent)."""
from django.test import TestCase
from rest_framework.test import APIClient

from apps.commercial.models import PointVente, TableSalle
from apps.comptabilite.models import Compte
from apps.tresorerie.models import Caisse, CompteBancaire, MouvementCaisse
from core.config_views import _inserer_affectation
from core.models import Role, Societe, Utilisateur


class ReferentielsTresorerieTests(TestCase):
    def setUp(self):
        self.soc = Societe.objects.create(code='KAK', nom='KAKO SARL')
        user = Utilisateur.objects.create(email='dfi@test.local', nom='DFI',
                                          password_hash='unused')
        role, _ = Role.objects.get_or_create(code='DFI', defaults={'libelle': 'DFI'})
        _inserer_affectation(user.id, self.soc.id, role.id)
        self.client = APIClient()
        self.client.force_authenticate(user)
        self.q = f'?societe_id={self.soc.id}'

    # ── Caisses ──────────────────────────────────────────────────────

    def test_suppression_caisse_jamais_servie(self):
        c = Caisse.objects.create(societe_id=self.soc.id, libelle='Caisse erreur',
                                  compte_comptable='5712')
        r = self.client.delete(f'/api/caisses/{c.id}')
        self.assertEqual(r.status_code, 204, r.content)
        self.assertFalse(Caisse.objects.filter(id=c.id).exists())

    def test_suppression_caisse_refusee_si_utilisee_ou_liee(self):
        principale = Caisse.objects.create(societe_id=self.soc.id,
                                           libelle='Principale',
                                           compte_comptable='571',
                                           est_principale=True)
        r = self.client.delete(f'/api/caisses/{principale.id}')
        self.assertEqual(r.status_code, 409)

        utilisee = Caisse.objects.create(societe_id=self.soc.id, libelle='Bar',
                                         compte_comptable='5713')
        MouvementCaisse.objects.create(caisse_id=utilisee.id, sens='entree',
                                       montant=5, montant_usd=5)
        r = self.client.delete(f'/api/caisses/{utilisee.id}')
        self.assertEqual(r.status_code, 409)
        self.assertIn('déjà servi', r.json()['detail'])

        liee = Caisse.objects.create(societe_id=self.soc.id, libelle='Boutique',
                                     compte_comptable='5714')
        pv = PointVente.objects.create(societe_id=self.soc.id, code='BTQ',
                                       libelle='Boutique', caisse_id=liee.id)
        r = self.client.delete(f'/api/caisses/{liee.id}')
        self.assertEqual(r.status_code, 409)
        self.assertIn('Boutique', r.json()['detail'])

        # Une fois le point de vente supprimé, la caisse se supprime
        r = self.client.delete(f'/api/commercial/points-vente/{pv.id}')
        self.assertEqual(r.status_code, 204, r.content)
        r = self.client.delete(f'/api/caisses/{liee.id}')
        self.assertEqual(r.status_code, 204, r.content)

    # ── Points de vente ──────────────────────────────────────────────

    def test_suppression_point_vente_et_tables(self):
        pv = PointVente.objects.create(societe_id=self.soc.id, code='KIO',
                                       libelle='Kiosque')
        TableSalle.objects.create(societe_id=self.soc.id, point_vente_id=pv.id,
                                  libelle='Terrasse 1')
        r = self.client.delete(f'/api/commercial/points-vente/{pv.id}')
        self.assertEqual(r.status_code, 204, r.content)
        self.assertFalse(PointVente.objects.filter(id=pv.id).exists())
        self.assertFalse(TableSalle.objects.filter(point_vente_id=pv.id).exists())

    def test_suppression_point_vente_refusee_si_ventes(self):
        from datetime import date

        from apps.commercial.models import Facture
        from core.models import Tiers
        pv = PointVente.objects.create(societe_id=self.soc.id, code='POS',
                                       libelle='Comptoir')
        tiers = Tiers.objects.create(societe_id=self.soc.id, nom='Client X',
                                     type='client')
        Facture.objects.create(societe_id=self.soc.id, numero='FV-1',
                               type='vente', point_vente_id=pv.id,
                               tiers_id=tiers.id, date_facture=date.today(),
                               total_ht=10, total_ttc=10)
        r = self.client.delete(f'/api/commercial/points-vente/{pv.id}')
        self.assertEqual(r.status_code, 409)

    # ── Comptes bancaires ────────────────────────────────────────────

    def test_cycle_compte_bancaire(self):
        # Création : compte 521x attribué et créé au plan
        r = self.client.post(f'/api/comptes-bancaires{self.q}',
                             {'banque': 'Rawbank', 'numero_compte': '0012345',
                              'devise': 'usd'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        d = r.json()
        self.assertEqual(d['compte_comptable'], '5211')
        self.assertEqual(d['devise'], 'USD')
        self.assertTrue(Compte.objects.filter(societe_id=self.soc.id,
                                              numero='5211').exists())

        # Liste : clés attendues par les sélecteurs existants
        r = self.client.get(f'/api/comptes-bancaires{self.q}')
        self.assertEqual(len(r.json()), 1)
        self.assertEqual(r.json()[0]['libelle'], 'Rawbank — 0012345')

        # Doublon refusé
        r2 = self.client.post(f'/api/comptes-bancaires{self.q}',
                              {'banque': 'rawbank', 'numero_compte': '0012345'},
                              format='json')
        self.assertEqual(r2.status_code, 409)

        # Modification : compte hors 52x refusé, désactivation possible
        bid = d['id']
        r = self.client.patch(f'/api/comptes-bancaires/{bid}',
                              {'compte_comptable': '571'}, format='json')
        self.assertEqual(r.status_code, 422)
        r = self.client.patch(f'/api/comptes-bancaires/{bid}',
                              {'actif': False}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get(f'/api/comptes-bancaires{self.q}')
                         .json(), [])
        self.assertEqual(len(self.client.get(
            f'/api/comptes-bancaires{self.q}&toutes=1').json()), 1)

        # Suppression d'un compte jamais utilisé
        r = self.client.delete(f'/api/comptes-bancaires/{bid}')
        self.assertEqual(r.status_code, 204, r.content)
        self.assertFalse(CompteBancaire.objects.filter(id=bid).exists())

    def test_suppression_banque_refusee_si_utilisee(self):
        b = CompteBancaire.objects.create(societe_id=self.soc.id,
                                          banque='Equity', devise='USD',
                                          compte_comptable='5212')
        from apps.tresorerie.models import Transfert
        Transfert.objects.create(numero='TR-1', societe_id=self.soc.id,
                                 source_type='banque', source_id=b.id,
                                 dest_type='caisse', dest_id=self.soc.id,
                                 montant=10, montant_usd=10,
                                 initie_par=Utilisateur.objects.first().id)
        r = self.client.delete(f'/api/comptes-bancaires/{b.id}')
        self.assertEqual(r.status_code, 409)
        self.assertIn('déjà servi', r.json()['detail'])
