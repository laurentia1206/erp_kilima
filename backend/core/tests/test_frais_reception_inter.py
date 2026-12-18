"""Frais accessoires d'achat sur la réception intersociété (demande de
Laurent) : le transport du groupe (provision 408 soldée par la facture
miroir) et les dépenses du circuit réquisition→ordre sont incorporés au
coût d'entrée en stock — la comptabilité n'est plus biaisée."""
from datetime import date

from django.test import TestCase
from rest_framework.test import APIClient

from apps.approbations.models import OrdreDepense
from apps.commercial.models import Commande, Facture, LigneCommande, LigneDevis
from apps.comptabilite.models import LigneEcriture
from apps.groupe import services as intersociete_lib
from apps.groupe.models import FraisReceptionInter
from apps.stocks.models import Article, StockDepot
from apps.transport.models import Camion
from core.config_views import _inserer_affectation
from core.models import Role, Societe, Tiers, Utilisateur


def _solde_compte(societe_id, prefixe):
    """Solde créditeur (C - D) des comptes commençant par `prefixe`."""
    total = 0.0
    for l in LigneEcriture.objects.filter(societe_id=societe_id,
                                          compte_numero__startswith=prefixe):
        total += float(l.montant_usd) * (1 if l.sens == "C" else -1)
    return round(total, 2)


class FraisReceptionInterTests(TestCase):
    def setUp(self):
        self.ach = Societe.objects.create(code='KAK', nom='KAKO SARL')
        self.ven = Societe.objects.create(code='DAK', nom='DAKAM Sarl')
        self.tra = Societe.objects.create(code='KLG', nom='KAKO LOGISTICS')
        user = Utilisateur.objects.create(email='dfi@test.local', nom='DFI',
                                          password_hash='unused')
        role, _ = Role.objects.get_or_create(code='DFI', defaults={'libelle': 'DFI'})
        for s in (self.ach, self.ven, self.tra):
            _inserer_affectation(user.id, s.id, role.id)
        self.client = APIClient()
        self.client.force_authenticate(user)
        self.user = user
        self.art = Article.objects.create(societe_id=self.ach.id, code='CIM',
                                          designation='Ciment 42.5N', unite='Sac',
                                          taux_tva=0, gere_stock=True)
        fournisseur = Tiers.objects.create(societe_id=self.ach.id, type='fournisseur',
                                           code='DAK', nom='DAKAM Sarl',
                                           intra_groupe=True,
                                           societe_liee_id=self.ven.id)
        self.cmd = Commande.objects.create(
            societe_id=self.ach.id, numero='PO-F1', tiers_id=fournisseur.id,
            date_commande=date.today(), destination='Likasi',
            transporteur_societe_id=self.tra.id)
        self.ligne = LigneCommande.objects.create(
            commande_id=self.cmd.id, article_id=self.art.id,
            designation='Ciment 42.5N', qte=100, prix_unitaire=10, taux_tva=0)
        self.devis = intersociete_lib.creer_devis_miroir_commande(self.cmd, user.id)
        self.devis.statut = 'confirme'
        self.devis.save(update_fields=['statut'])
        self.course = intersociete_lib.creer_demande_course(self.cmd, user.id)
        self.camion = Camion.objects.create(societe_id=self.tra.id,
                                            immatriculation='KLG-01',
                                            capacite_tonnes=40)
        # Course au sac : 100 sacs × 0,60 USD = 60 USD de transport convenu
        r = self.client.post(
            f'/api/transport/courses/{self.course.id}/prendre-en-charge',
            {'camion_id': str(self.camion.id), 'tarif_mode': 'unite',
             'prix_unitaire': 0.6}, format='json')
        assert r.status_code == 200, r.content
        assert self.client.post(
            f'/api/transport/courses/{self.course.id}/valider', {},
            format='json').status_code == 200
        assert self.client.post(
            f'/api/transport/courses/{self.course.id}/depart', {},
            format='json').status_code == 200
        LigneDevis.objects.filter(devis_id=self.devis.id).update(qte_livree=100)
        assert self.client.post(
            f'/api/transport/courses/{self.course.id}/arrivee', {},
            format='json').status_code == 200
        # Manutention déchargement : dépense du circuit, déjà exécutée
        self.od = OrdreDepense.objects.create(
            numero='OD-MAN-1', requisition_id=self.cmd.id,  # uuid quelconque
            societe_id=self.ach.id, beneficiaire_tiers_id=fournisseur.id,
            motif='Manutention déchargement ciment', montant_autorise=25,
            montant_autorise_usd=25, montant_paye_usd=25, statut='execute')

    def _receptionner(self, qte_bon=95, qte_manquante=5, frais=None):
        return self.client.post(
            f'/api/intersociete/commandes/{self.cmd.id}/receptionner',
            {'lignes': [{'ligne_commande_id': str(self.ligne.id),
                         'qte_bon': qte_bon, 'qte_mauvais': 0,
                         'qte_manquante': qte_manquante}],
             'frais': frais or {}}, format='json')

    def test_cout_acquisition_complet_et_fnp_soldee(self):
        # Le détail commande propose les frais : transport + dépense exécutée
        d = self.client.get(f'/api/commercial/commandes/{self.cmd.id}').json()
        dispo = d['intersociete']['frais_dispo']
        self.assertEqual(dispo['transport']['prix_unitaire'], 0.6)
        self.assertIn('OD-MAN-1', [x['numero'] for x in dispo['depenses']])

        r = self._receptionner(frais={'transport': True,
                                      'ordres': [str(self.od.id)]})
        self.assertEqual(r.status_code, 201, r.content)
        # Transport dû : seuls les 95 sacs livrés — 95 × 0,60 = 57 (les 3 USD
        # de transport des 5 manquants ne sont pas dus au transporteur).
        # Manutention : 25, tout au stock. Stock = 95×10 + 57 + 25 = 1032.
        sd = StockDepot.objects.filter(article_id=self.art.id).first()
        self.assertEqual(float(sd.qte), 95.0)
        self.assertEqual(float(sd.valeur), 1032.0)
        self.assertEqual(_solde_compte(self.ach.id, '408'), 57.0)
        frais = list(FraisReceptionInter.objects.all().order_by('source'))
        self.assertEqual([f.source for f in frais], ['depense', 'transport'])
        self.assertEqual(float(frais[1].montant_usd), 57.0)
        self.assertEqual(float(frais[1].montant_stock_usd), 57.0)
        self.assertIn('3 USD de transport des manquants', frais[1].libelle)
        self.assertEqual(frais[1].statut_fnp, 'ouvert')

        # L'ordre ne se rattache pas deux fois
        r2 = self._receptionner(qte_bon=0, qte_manquante=0,
                                frais={'ordres': [str(self.od.id)]})
        self.assertEqual(r2.status_code, 400, r2.content)

        # Confirmation transporteur, retour, facturation de la course
        rec_id = intersociete_lib.reception_po_resume(self.cmd)['receptions'][0]['id']
        self.assertEqual(self.client.post(
            f'/api/intersociete/receptions/{rec_id}/confirmer', {},
            format='json').status_code, 200)
        self.assertEqual(self.client.post(
            f'/api/transport/courses/{self.course.id}/retour',
            {'tonnage_livre': 100}, format='json').status_code, 200)
        r = self.client.post(f'/api/transport/facturer?societe_id={self.tra.id}',
                             {'course_ids': [str(self.course.id)]}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        # Facture définitive = 95 livrés × 0,60 = 57 (les 5 manquants ne sont
        # pas facturés) = provision → 408 soldé, pas de double charge.
        fac_transp = Facture.objects.filter(societe_id=self.tra.id,
                                            type='vente').first()
        self.assertEqual(float(fac_transp.total_ht), 57.0)
        from apps.commercial.models import LigneFacture
        des = LigneFacture.objects.filter(facture_id=fac_transp.id).first().designation
        self.assertIn('manquants : transport déduit −3 $', des)
        self.assertEqual(_solde_compte(self.ach.id, '408'), 0.0)
        f = FraisReceptionInter.objects.get(source='transport')
        self.assertEqual(f.statut_fnp, 'solde')
        miroir = Facture.objects.filter(societe_id=self.ach.id, type='achat',
                                        intra_groupe=True).first()
        self.assertIsNotNone(miroir)
        self.assertEqual(float(miroir.total_ht), 57.0)
        # La charge 611 nette = provision 57 (rien de plus après le miroir) :
        # le coût des 95 sacs porte bien la facture définitive du transport.
        self.assertEqual(_solde_compte(self.ach.id, '611'), -57.0)

    def test_annulation_extourne_la_provision_et_libere_l_ordre(self):
        r = self._receptionner(frais={'transport': True,
                                      'ordres': [str(self.od.id)]})
        self.assertEqual(r.status_code, 201, r.content)
        rec_id = intersociete_lib.reception_po_resume(self.cmd)['receptions'][0]['id']
        r = self.client.delete(f'/api/intersociete/receptions/{rec_id}')
        self.assertEqual(r.status_code, 200, r.content)
        sd = StockDepot.objects.filter(article_id=self.art.id).first()
        self.assertEqual(float(sd.qte if sd else 0), 0.0)
        self.assertEqual(float(sd.valeur if sd else 0), 0.0)
        self.assertEqual(_solde_compte(self.ach.id, '408'), 0.0)
        self.assertEqual(FraisReceptionInter.objects.count(), 0)
        # L'ordre redevient rattachable pour la prochaine réception
        d = self.client.get(f'/api/commercial/commandes/{self.cmd.id}').json()
        self.assertIn('OD-MAN-1', [x['numero'] for x in
                                   d['intersociete']['frais_dispo']['depenses']])
