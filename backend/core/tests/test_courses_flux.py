"""Flux d'une course intersociété : le camion part AVANT le chargement
(il va se faire charger chez le producteur), et l'arrivée à destination
attend la déclaration de chargement du vendeur (demande de Laurent)."""
from datetime import date

from django.test import TestCase
from rest_framework.test import APIClient

from apps.commercial.models import Commande, LigneCommande, LigneDevis
from apps.groupe import services as intersociete_lib
from apps.transport.models import Camion, Course
from core.config_views import _inserer_affectation
from core.models import Role, Societe, Tiers, Utilisateur


class CourseFluxTests(TestCase):
    def setUp(self):
        self.ach = Societe.objects.create(code='ACH', nom='Acheteur (KAKO)')
        self.ven = Societe.objects.create(code='VEN', nom='Vendeur (DAKAM)')
        self.tra = Societe.objects.create(code='TRA', nom='Transporteur (DAKO)')
        user = Utilisateur.objects.create(email='dispatch@test.local', nom='Dispatch',
                                          password_hash='unused')
        role, _ = Role.objects.get_or_create(code='DFI', defaults={'libelle': 'DFI'})
        for s in (self.ach, self.ven, self.tra):
            _inserer_affectation(user.id, s.id, role.id)
        self.client = APIClient()
        self.client.force_authenticate(user)
        self.user = user
        # PO de l'acheteur chez le vendeur du groupe, transport par le groupe
        fournisseur = Tiers.objects.create(societe_id=self.ach.id, type='fournisseur',
                                           code='VEN', nom='Vendeur (DAKAM)',
                                           intra_groupe=True, societe_liee_id=self.ven.id)
        self.cmd = Commande.objects.create(
            societe_id=self.ach.id, numero='PO-1', tiers_id=fournisseur.id,
            date_commande=date.today(), destination='Likasi',
            reference_fournisseur='REF-PROD-77', transporteur_societe_id=self.tra.id)
        LigneCommande.objects.create(commande_id=self.cmd.id, designation='Ciment 42.5N',
                                     qte=600, prix_unitaire=10, taux_tva=0)
        self.devis = intersociete_lib.creer_devis_miroir_commande(self.cmd, user.id)
        self.devis.statut = 'confirme'
        self.devis.save(update_fields=['statut'])
        self.course = intersociete_lib.creer_demande_course(self.cmd, user.id)
        self.camion = Camion.objects.create(societe_id=self.tra.id, immatriculation='TRA-01',
                                            capacite_tonnes=40)

    def _poste(self, action, body=None):
        return self.client.post(f'/api/transport/courses/{self.course.id}/{action}',
                                body or {}, format='json')

    def test_demande_reprend_unite_et_reference_producteur(self):
        self.assertEqual(self.course.statut, 'demande')
        r = self.client.get(f'/api/transport/courses?societe_id={self.tra.id}').json()
        self.assertEqual(r[0]['reference_producteur'], 'REF-PROD-77')
        self.assertEqual(float(self.course.tonnage_prevu), 600.0)

    def test_depart_avant_chargement_et_arrivee_apres(self):
        # Prise en charge : prix au SAC (600 sacs à 0.5 USD), pas à la tonne
        r = self._poste('prendre-en-charge', {'camion_id': str(self.camion.id),
                                              'tarif_mode': 'unite',
                                              'prix_unitaire': 0.5})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['recette_usd'], 300.0)   # 600 × 0.5, pas un forfait
        self.assertEqual(self._poste('valider').status_code, 200)
        # Le camion part à vide vers le producteur : AUCUN blocage de chargement
        r = self._poste('depart')
        self.assertEqual(r.status_code, 200, r.content)
        # Mais il ne peut pas « arriver à destination » sans chargement déclaré
        r = self._poste('arrivee')
        self.assertEqual(r.status_code, 409)
        self.assertIn('chargement', r.json()['detail'])
        # Le vendeur déclare le chargement → l'arrivée passe
        LigneDevis.objects.filter(devis_id=self.devis.id).update(qte_livree=600)
        self.assertEqual(self._poste('arrivee').status_code, 200)
        etapes = intersociete_lib.etapes_po(self.cmd)['etapes']
        cles = [e['cle'] for e in etapes]
        self.assertLess(cles.index('depart'), cles.index('chargement'))

    def test_forfait_au_voyage_reste_un_forfait(self):
        self._poste('prendre-en-charge', {'camion_id': str(self.camion.id),
                                          'tarif_mode': 'voyage',
                                          'prix_unitaire': 450})
        self.course.refresh_from_db()
        r = self.client.get(f'/api/transport/courses?societe_id={self.tra.id}').json()
        self.assertEqual(r[0]['recette_usd'], 450.0)
