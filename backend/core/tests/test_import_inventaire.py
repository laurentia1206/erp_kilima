"""Import du fichier de l'application hors ligne « Kilima 360 — Inventaire » :
création des articles inconnus puis inventaire brouillon dans le dépôt choisi."""
from django.test import TestCase
from rest_framework.test import APIClient

from core.config_views import _inserer_affectation
from core.models import Societe, Utilisateur, Role
from apps.stocks.models import Article, Depot


def fichier(lignes):
    return {'app': 'kilima360-inventaire', 'version': 1, 'site': 'KAKO SARL — Dépôt Likasi',
            'agent': 'MALIGIJA Jacques', 'exporte': '2026-12-15T10:00:00Z', 'lignes': lignes}


class ImportInventaireTests(TestCase):
    def setUp(self):
        self.soc = Societe.objects.create(code='QI', nom='Société import')
        self.dfi = Utilisateur.objects.create(email='dfi@imp.local', nom='DFI',
                                              password_hash='unused')
        role, _ = Role.objects.get_or_create(code='DFI', defaults={'libelle': 'DFI'})
        _inserer_affectation(self.dfi.id, self.soc.id, role.id)
        self.depot = Depot.objects.create(societe_id=self.soc.id, code='CEN',
                                          libelle='Dépôt central', type='central')
        self.existant = Article.objects.create(societe_id=self.soc.id, code='BR-9290',
                                               designation='PROJECTEUR 1000W',
                                               nature='marchandise', gere_stock=True)
        self.client = APIClient()
        self.client.force_authenticate(self.dfi)
        self.url = f'/api/stock/inventaires/importer?societe_id={self.soc.id}'

    def _poster(self, lignes, **extra):
        return self.client.post(self.url, {'depot_id': str(self.depot.id),
                                           'fichier': fichier(lignes), **extra}, format='json')

    def test_import_cree_articles_et_brouillon(self):
        r = self._poster([
            {'reference': 'br-9290', 'designation': 'PROJECTEUR 1000W', 'unite': 'Unités',
             'quantite': 13, 'comptages': [{'quantite': 10}, {'quantite': 3}]},
            {'reference': 'NV-0001', 'designation': 'TUYAU PVC 110MM', 'categorie': 'Plomberie',
             'unite': 'Unités', 'quantite': 25, 'prix_achat': 4.5, 'prix_vente': 7,
             'nouveau': True},
            # La même référence deux fois : les quantités se cumulent.
            {'reference': 'NV-0001', 'designation': 'TUYAU PVC 110MM', 'quantite': 5},
        ])
        self.assertEqual(r.status_code, 201, r.content)
        corps = r.json()
        self.assertEqual(corps['statut'], 'brouillon')
        self.assertEqual(corps['articles_crees'], 1)
        self.assertEqual(corps['lignes_importees'], 2)
        nouveau = Article.objects.get(societe_id=self.soc.id, code='NV-0001')
        self.assertEqual(nouveau.categorie, 'Plomberie')
        self.assertEqual(float(nouveau.prix_achat), 4.5)
        self.assertTrue(nouveau.gere_stock)
        # L'inventaire liste bien 2 lignes avec les quantités cumulées.
        from apps.stocks.models import LigneInventaireDepot
        par_article = {str(l.article_id): float(l.qte_reelle)
                       for l in LigneInventaireDepot.objects.all()}
        self.assertEqual(par_article[str(self.existant.id)], 13.0)
        self.assertEqual(par_article[str(nouveau.id)], 30.0)

    def test_fichier_invalide_refuse(self):
        r = self.client.post(self.url, {'depot_id': str(self.depot.id),
                                        'fichier': {'app': 'autre', 'lignes': []}},
                             format='json')
        self.assertEqual(r.status_code, 400, r.content)
        r = self._poster([{'reference': 'X1', 'designation': 'Test', 'quantite': -4}])
        self.assertEqual(r.status_code, 400, r.content)
