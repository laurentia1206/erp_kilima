"""TVA et articles non assujettis : un taux saisi sur un article marqué
« non assujetti » est refusé avec un message clair (commande fournisseur et
factures), au lieu d'être écrasé à 0 sans prévenir — c'est ce silence qui
faisait « passer » les commandes de ciment sans la TVA saisie."""
from django.test import TestCase
from rest_framework.test import APIClient

from core.config_views import _inserer_affectation
from core.models import Societe, Utilisateur, Role, Tiers
from apps.stocks.models import Article
from apps.commercial.models import LigneCommande


class TvaNonAssujettiTests(TestCase):
    def setUp(self):
        self.soc = Societe.objects.create(code='QT', nom='Societe TVA')
        self.dfi = Utilisateur.objects.create(email='dfi-tva@test.local', nom='DFI',
                                              password_hash='unused')
        role, _ = Role.objects.get_or_create(code='DFI', defaults={'libelle': 'DFI'})
        _inserer_affectation(self.dfi.id, self.soc.id, role.id)
        self.client = APIClient()
        self.client.force_authenticate(self.dfi)
        self.fournisseur = Tiers.objects.create(societe_id=self.soc.id,
                                                type='fournisseur', code='F1',
                                                nom='Fournisseur')
        self.exonere = Article.objects.create(
            societe_id=self.soc.id, code='CIM', designation='Ciment test',
            assujetti_tva=False, taux_tva=0, prix_achat=11)
        self.assujetti = Article.objects.create(
            societe_id=self.soc.id, code='FER', designation='Fer test',
            assujetti_tva=True, taux_tva=5, prix_achat=20)

    def _poster_commande(self, ligne):
        return self.client.post(
            f'/api/commercial/commandes?societe_id={self.soc.id}',
            {'tiers_id': str(self.fournisseur.id), 'lignes': [ligne]},
            format='json')

    def test_commande_taux_sur_article_exonere_refusee(self):
        r = self._poster_commande({'article_id': str(self.exonere.id),
                                   'qte': 10, 'prix_unitaire': 11, 'taux_tva': 5})
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn('non assujetti', r.content.decode('utf-8'))
        # Rien n'a été créé (rollback complet).
        self.assertFalse(LigneCommande.objects.exists())

    def test_commande_article_exonere_a_zero_acceptee(self):
        r = self._poster_commande({'article_id': str(self.exonere.id),
                                   'qte': 10, 'prix_unitaire': 11, 'taux_tva': 0})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(float(LigneCommande.objects.get().taux_tva), 0.0)

    def test_commande_article_assujetti_prend_son_taux(self):
        # Sans taux envoyé, la fiche article fait foi (5 %).
        r = self._poster_commande({'article_id': str(self.assujetti.id),
                                   'qte': 2, 'prix_unitaire': 20})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(float(LigneCommande.objects.get().taux_tva), 5.0)
        # Et un taux saisi est conservé tel quel.
        LigneCommande.objects.all().delete()
        r = self._poster_commande({'article_id': str(self.assujetti.id),
                                   'qte': 2, 'prix_unitaire': 20, 'taux_tva': 7})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(float(LigneCommande.objects.get().taux_tva), 7.0)

    def test_facture_achat_taux_sur_article_exonere_refusee(self):
        r = self.client.post(
            f'/api/commercial/factures?societe_id={self.soc.id}',
            {'type': 'achat', 'tiers_id': str(self.fournisseur.id),
             'lignes': [{'article_id': str(self.exonere.id), 'qte': 1,
                         'prix_unitaire': 11, 'taux_tva': 16}]},
            format='json')
        self.assertEqual(r.status_code, 422, r.content)
        self.assertIn('non assujetti', r.content.decode('utf-8'))
