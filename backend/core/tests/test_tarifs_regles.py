"""Règles de prix datées (lot tarification ciment) : grille par tranches,
prix par lieu de livraison, prix négocié client, prix CDF TTC → HT USD,
application au devis et trace des prix forcés."""
from datetime import date, datetime

from django.test import TestCase
from rest_framework.test import APIClient

from core.config_views import _inserer_affectation
from core.models import AuditLog, Role, Societe, TauxChange, Tiers, Utilisateur
from apps.commercial import tarifs as tarifs_lib
from apps.commercial.models import LigneDevis, TarifRegle
from apps.stocks.models import Article


class TarifsReglesTests(TestCase):
    def setUp(self):
        self.soc = Societe.objects.create(code='TR', nom='Société tarifs')
        self.dfi = Utilisateur.objects.create(email='dfi@tarifs.local', nom='DFI',
                                              password_hash='unused')
        role, _ = Role.objects.get_or_create(code='DFI', defaults={'libelle': 'DFI'})
        _inserer_affectation(self.dfi.id, self.soc.id, role.id)
        # Ciment : prix du marché TTC en CDF, TVA 5 % incluse.
        self.ciment = Article.objects.create(
            societe_id=self.soc.id, code='CIM50', designation='Ciment 50 kg',
            nature='marchandise', gere_stock=False, prix_vente=13,
            assujetti_tva=True, taux_tva=5)
        self.kako = Tiers.objects.create(societe_id=self.soc.id, type='client',
                                         code='KAKO', nom='KAKO SARL')
        TauxChange.objects.create(date_taux=date(2026, 1, 3), devise='CDF',
                                  taux_usd=2300, defini_par_id=self.dfi.id)
        self.client = APIClient()
        self.client.force_authenticate(self.dfi)
        self.q = f'societe_id={self.soc.id}'

    def _regle(self, **kw):
        base = dict(societe_id=self.soc.id, article_id=self.ciment.id,
                    date_effet=datetime(2026, 1, 1), devise='CDF', prix_ttc=True)
        base.update(kw)
        return TarifRegle.objects.create(**base)

    def _grille_janvier(self):
        self._regle(qte_min=1, qte_max=100, prix=30000)
        self._regle(qte_min=101, qte_max=300, prix=29000)
        self._regle(qte_min=301, prix=28000)

    def test_grille_tranches_et_conversion_cdf_ttc(self):
        self._grille_janvier()
        # 150 sacs → tranche 101–300 : 29 000 CDF TTC → HT USD.
        res = tarifs_lib.resoudre_prix(self.ciment, 150,
                                       quand=datetime(2026, 1, 3, 12))
        self.assertEqual(res['source'], 'grille')
        self.assertAlmostEqual(res['prix'], round(29000 / 2300 / 1.05, 2))
        # La tranche s'applique à TOUTE la vente (pas de dégressif par palier).
        res1 = tarifs_lib.resoudre_prix(self.ciment, 100,
                                        quand=datetime(2026, 1, 3, 12))
        self.assertAlmostEqual(res1['prix'], round(30000 / 2300 / 1.05, 2))

    def test_nouvelle_grille_datee_sans_toucher_l_ancienne(self):
        self._grille_janvier()
        # Nouvelle grille au 04/01 : seule la plus récente s'applique après.
        self._regle(date_effet=datetime(2026, 1, 4), qte_min=1, qte_max=100,
                    prix=31000)
        TauxChange.objects.create(date_taux=date(2026, 1, 5), devise='CDF',
                                  taux_usd=2300, defini_par_id=self.dfi.id)
        avant = tarifs_lib.resoudre_prix(self.ciment, 50,
                                         quand=datetime(2026, 1, 3, 12))
        apres = tarifs_lib.resoudre_prix(self.ciment, 50,
                                         quand=datetime(2026, 1, 5, 12))
        self.assertAlmostEqual(avant['prix'], round(30000 / 2300 / 1.05, 2))
        self.assertAlmostEqual(apres['prix'], round(31000 / 2300 / 1.05, 2))
        # La nouvelle grille ne couvre que 1–100 : au-delà, plus de tranche
        # en vigueur → aucun prix de grille (retombe sur le défaut).
        self.assertIsNone(tarifs_lib.resoudre_prix(self.ciment, 200,
                                                   quand=datetime(2026, 1, 5, 12)))

    def test_priorite_client_puis_lieu_puis_grille(self):
        self._grille_janvier()
        self._regle(lieu='Kambove', devise='USD', prix_ttc=False, prix=14.5)
        self._regle(tiers_id=self.kako.id, devise='USD', prix_ttc=False, prix=14)
        quand = datetime(2026, 1, 3, 12)
        self.assertEqual(tarifs_lib.resoudre_prix(
            self.ciment, 150, tiers_id=self.kako.id, lieu='Kambove',
            quand=quand)['prix'], 14)
        self.assertEqual(tarifs_lib.resoudre_prix(
            self.ciment, 150, lieu='kambove', quand=quand)['prix'], 14.5)
        self.assertEqual(tarifs_lib.resoudre_prix(
            self.ciment, 150, quand=quand)['source'], 'grille')

    def test_taux_cdf_absent_refuse_proprement(self):
        self._grille_janvier()
        with self.assertRaises(tarifs_lib.TarifIntrouvable):
            tarifs_lib.resoudre_prix(self.ciment, 10,
                                     quand=datetime(2026, 2, 1, 9))

    def test_endpoint_crud_et_prix(self):
        r = self.client.post(f'/api/commercial/tarifs-regles?{self.q}', {
            'article_id': str(self.ciment.id), 'date_effet': '2026-01-01',
            'qte_min': 1, 'qte_max': 100, 'devise': 'CDF', 'prix': 30000,
            'prix_ttc': True}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        # Client ET lieu sur la même règle : refusé.
        r2 = self.client.post(f'/api/commercial/tarifs-regles?{self.q}', {
            'article_id': str(self.ciment.id), 'date_effet': '2026-01-01',
            'tiers_id': str(self.kako.id), 'lieu': 'Kambove', 'prix': 14},
            format='json')
        self.assertEqual(r2.status_code, 422)
        # Résolution par l'endpoint prix (50 sacs au 03/01).
        r3 = self.client.get(f'/api/commercial/articles/{self.ciment.id}/prix'
                             f'?qte=50&date=2026-01-03')
        self.assertEqual(r3.status_code, 200, r3.content)
        self.assertEqual(r3.json()['source'], 'grille')
        self.assertAlmostEqual(r3.json()['prix'], round(30000 / 2300 / 1.05, 2))
        # Une règle ne se modifie pas (sauf désactivation / note).
        rid = r.json()['id']
        r4 = self.client.patch(f'/api/commercial/tarifs-regles/{rid}?{self.q}',
                               {'prix': 99}, format='json')
        self.assertEqual(r4.status_code, 422)
        r5 = self.client.patch(f'/api/commercial/tarifs-regles/{rid}?{self.q}',
                               {'actif': False}, format='json')
        self.assertEqual(r5.status_code, 200)
        self.assertFalse(TarifRegle.objects.get(id=rid).actif)

    def test_devis_applique_regle_et_trace_prix_force(self):
        self._regle(tiers_id=self.kako.id, devise='USD', prix_ttc=False, prix=14)
        # Ligne SANS prix saisi → le prix client s'applique.
        r = self.client.post(f'/api/ventes/devis?{self.q}', {
            'tiers_id': str(self.kako.id), 'date_devis': '2026-01-03',
            'lignes': [{'article_id': str(self.ciment.id), 'qte': 10}]},
            format='json')
        self.assertEqual(r.status_code, 201, r.content)
        ligne = LigneDevis.objects.get(devis_id=r.json()['id'])
        self.assertEqual(float(ligne.prix_unitaire), 14)
        # Ligne AVEC prix saisi différent → appliquée mais tracée PRIX_FORCE.
        r2 = self.client.post(f'/api/ventes/devis?{self.q}', {
            'tiers_id': str(self.kako.id), 'date_devis': '2026-01-03',
            'lignes': [{'article_id': str(self.ciment.id), 'qte': 10,
                        'prix_unitaire': 12}]}, format='json')
        self.assertEqual(r2.status_code, 201, r2.content)
        trace = AuditLog.objects.filter(action='PRIX_FORCE').first()
        self.assertIsNotNone(trace)

    def test_devis_lieu_livraison(self):
        self._regle(lieu='Fungurume', devise='USD', prix_ttc=False, prix=15)
        r = self.client.post(f'/api/ventes/devis?{self.q}', {
            'tiers_id': str(self.kako.id), 'date_devis': '2026-01-03',
            'lieu_livraison': 'Fungurume',
            'lignes': [{'article_id': str(self.ciment.id), 'qte': 10}]},
            format='json')
        self.assertEqual(r.status_code, 201, r.content)
        corps = r.json()
        ligne = LigneDevis.objects.get(devis_id=corps['id'])
        self.assertEqual(float(ligne.prix_unitaire), 15)
        self.assertIn('Livraison : Fungurume', corps.get('conditions') or '')
