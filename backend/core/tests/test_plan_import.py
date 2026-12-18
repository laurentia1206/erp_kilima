"""Import du plan de comptes (Excel/CSV) et compte dédié des tiers :
préparation de la mise en production (demande de Laurent)."""
import io
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.comptabilite.models import Compte, LigneEcriture
from apps.comptabilite import services as comptabilite
from core.config_views import _inserer_affectation
from core.models import Role, Societe, Tiers, Utilisateur


class PlanImportTests(TestCase):
    def setUp(self):
        self.soc = Societe.objects.create(code='KAK', nom='KAKO SARL')
        user = Utilisateur.objects.create(email='dfi@test.local', nom='DFI',
                                          password_hash='unused')
        role, _ = Role.objects.get_or_create(code='DFI', defaults={'libelle': 'DFI'})
        _inserer_affectation(user.id, self.soc.id, role.id)
        self.client = APIClient()
        self.client.force_authenticate(user)

    def _importer(self, contenu: bytes, nom='plan.csv'):
        return self.client.post(
            f'/api/comptabilite/plan-comptable/importer?societe_id={self.soc.id}',
            {'file': SimpleUploadedFile(nom, contenu)}, format='multipart')

    def test_import_csv_idempotent_et_rejets(self):
        Compte.objects.create(societe_id=self.soc.id, numero='601',
                              intitule='Achats existants', classe='6')
        csv = ("Numéro;Intitulé\n"
               "4111001;Client BRALIMA\n"
               "601;Achats de marchandises\n"      # déjà présent : conservé
               "7011;Ventes de ciment\n"
               "70AB;Compte invalide\n"            # rejeté
               ";\n"                               # vide : ignorée
               "7012;\n").encode('utf-8')          # sans intitulé : rejetée
        r = self._importer(csv)
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual(d['comptes_crees'], 2)
        self.assertEqual(d['deja_presents'], 1)
        self.assertEqual(d['rejets_total'], 2)
        # L'existant n'est pas écrasé ; le sous-compte client est auxiliaire
        self.assertEqual(Compte.objects.get(societe_id=self.soc.id,
                                            numero='601').intitule,
                         'Achats existants')
        c = Compte.objects.get(societe_id=self.soc.id, numero='4111001')
        self.assertTrue(c.auxiliaire)
        self.assertEqual(c.classe, '4')
        # Réimport : rien de neuf, aucune erreur
        r2 = self._importer(csv)
        self.assertEqual(r2.json()['comptes_crees'], 0)

    def test_import_xlsx(self):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(['Numéro', 'Intitulé'])
        ws.append([571, 'Caisse siège'])           # numérique Excel
        ws.append(['4011002', 'Fournisseur GECAMINES'])
        buf = io.BytesIO()
        wb.save(buf)
        r = self._importer(buf.getvalue(), nom='plan.xlsx')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['comptes_crees'], 2)
        self.assertTrue(Compte.objects.filter(societe_id=self.soc.id,
                                              numero='571').exists())

    def test_fichier_invalide(self):
        r = self._importer(b'nimporte quoi', nom='plan.pdf')
        self.assertEqual(r.status_code, 422)

    def test_compte_dedie_du_tiers_utilise_dans_les_ecritures(self):
        tiers = Tiers.objects.create(societe_id=self.soc.id, type='client',
                                     code='BRA', nom='BRALIMA',
                                     compte_auxiliaire='4111001')
        ecr = comptabilite.post_ecriture(
            self.soc.id, 'VE', 'Ventes', 'vente', date.today(), 'Test',
            [{'sens': 'D',
              'compte': comptabilite._compte_tiers(tiers, 'compte_client',
                                                   self.soc.id),
              'montant_usd': 100, 'tiers_id': tiers.id, 'libelle': 'Client'},
             {'sens': 'C', 'compte': '701', 'montant_usd': 100,
              'libelle': 'Vente'}],
            'test', 'facture', tiers.id, 'T-1', None, statut='valide')
        l = LigneEcriture.objects.get(ecriture_id=ecr.id, sens='D')
        self.assertEqual(l.compte_numero, '4111001')
        # Le compte dédié a été ajouté au plan, auxiliaire, intitulé = tiers
        c = Compte.objects.get(societe_id=self.soc.id, numero='4111001')
        self.assertTrue(c.auxiliaire)
        self.assertEqual(c.intitule, 'BRALIMA')
