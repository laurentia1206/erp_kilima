"""Décompte final complet (portage de l'application autonome Décompte RH).
Les montants attendus ont été produits par l'application de référence
(decompte-rh/server/rh.js) sur le même cas — vérification croisée."""
import bcrypt
from django.db import transaction
from django.test import TestCase
from rest_framework.test import APIClient

from core.auth import creer_token
from core.config_views import _inserer_affectation
from core.models import Role, Societe, Utilisateur
from apps.rh.models import RHAgent, RHContrat


CAS = {
    'agent': {'categorie': 'cadre', 'salaireBase': 800, 'primes': 100,
              'indemniteLogement': 250, 'indemniteTransport': 60,
              'autresAvantages': 0, 'personnesACharge': 4},
    'donnees': {'typeRupture': 'licenciement', 'dateFin': '2026-11-20',
                'dateNotification': '2026-10-01', 'tauxChangeCDF': 2850,
                'joursCongesDejaPris': 6, 'avances': 120,
                'salaireMoisDejaPaye': False},
}


class DecompteFinalTests(TestCase):
    def setUp(self):
        self.soc = Societe.objects.create(code="TST", nom="Société de recette")
        role = Role.objects.create(code="DFI", libelle="DFI")
        user = Utilisateur.objects.create(
            email="dfi@test.local", nom="DFI",
            password_hash=bcrypt.hashpw(b"pw", bcrypt.gensalt(rounds=4)).decode())
        _inserer_affectation(user.id, self.soc.id, role.id)
        self.client_api = APIClient()
        self.client_api.credentials(HTTP_AUTHORIZATION="Bearer " + creer_token(user.id))
        self.agent = RHAgent.objects.create(
            societe_id=self.soc.id, matricule="T-001", nom="AGENT TEST",
            nom_normalise="agent test", poste="Chef comptable",
            date_engagement="2019-03-15", created_by=user.id, updated_by=user.id)
        self.contrat = RHContrat.objects.create(
            societe_id=self.soc.id, agent=self.agent, reference="CT-001",
            type_contrat="CDI", debut="2019-03-15", salaire=800,
            base_salaire="brut", devise="USD", created_by=user.id,
            updated_by=user.id)

    def _req(self, methode, path, data=None, status=200):
        with transaction.atomic():
            r = getattr(self.client_api, methode)(
                f"/api/{path}?societe_id={self.soc.id}", data, format="json")
        self.assertEqual(r.status_code, status, r.content)
        return r.json()

    def _body(self):
        return {'societe_id': str(self.soc.id), 'agent_id': str(self.agent.id),
                'contrat_id': str(self.contrat.id), 'agent': dict(CAS['agent']),
                'donnees': dict(CAS['donnees'])}

    def test_simulation_identique_a_lapplication(self):
        r = self._req('post', 'rh/decomptes/simuler', self._body())['resultat']
        self.assertEqual(r['version'], 3)
        # Valeurs produites par rh.js (application de référence) :
        self.assertEqual(r['netAPayer'], 12341.44)
        self.assertEqual(r['salaireMois']['brut'], 1023.85)
        self.assertEqual(r['salaireMois']['net'], 879.53)
        self.assertEqual(r['salaireMois']['joursPrestes'], 22)
        self.assertEqual(r['indemnites']['brut'], 15815.16)
        self.assertEqual(r['indemnites']['net'], 11581.91)
        self.assertEqual(r['ipr']['total'], 3724.2)
        self.assertEqual(r['ipr']['totalCDF'], 10613978.55)
        self.assertEqual(r['preavis']['joursTheoriques'], 190)
        self.assertEqual(r['preavis']['joursNonPrestes'], 147)
        self.assertEqual(r['conges']['dus'], 147.33)
        self.assertEqual(r['totalBrut'], 16839.01)
        self.assertEqual(r['totalRetenues'], 4497.57)
        self.assertEqual(r['chargesPatronales']['total'], 2156.12)
        self.assertEqual(r['netEnLettres'],
                         'douze mille trois cent quarante et un dollars '
                         'américains et quarante-quatre cents')
        # Identité reprise du dossier, pas de la saisie.
        self.assertEqual(self._req('post', 'rh/decomptes/simuler',
                                   self._body())['agent']['nom'], 'AGENT TEST')

    def test_enregistrement_fige(self):
        cree = self._req('post', 'rh/decomptes', self._body(), status=201)
        self.assertEqual(cree['statut'], 'etabli')
        self.assertEqual(cree['motif'], 'licenciement')
        self.assertEqual(cree['date_depart'], '2026-11-20')
        self.assertEqual(cree['resultat']['netAPayer'], 12341.44)
        liste = self._req('get', 'rh/decomptes')
        self.assertEqual(len(liste), 1)
        self.assertEqual(liste[0]['resultat']['version'], 3)

    def test_demission_preavis_retenu(self):
        body = self._body()
        body['donnees'].update({'typeRupture': 'demission', 'dateNotification': '',
                                'joursPreavisPrestes': 0,
                                'retenirPreavisDemission': 'oui', 'avances': 0})
        r = self._req('post', 'rh/decomptes/simuler', body)['resultat']
        # Démission d'un cadre, 7 ans : (78 + 16×7)/2 arrondi sup = 95 j.o. dus.
        self.assertEqual(r['preavis']['joursTheoriques'], 95)
        self.assertEqual(r['preavis']['traitement'], 'retenu')
        self.assertEqual(r['autresRetenues'][0]['code'], 'preavis_du')
        # Pas d'indemnité de sortie pour une démission (types éligibles).
        sortie = next(l for l in r['indemnites']['lignes'] if l['code'] == 'sortie')
        self.assertEqual(sortie['montant'], 0)

    def test_erreurs(self):
        body = self._body()
        body['agent']['categorie'] = 'autre'
        self._req('post', 'rh/decomptes/simuler', body, status=400)
        body = self._body()
        body['donnees']['tauxChangeCDF'] = 0
        self._req('post', 'rh/decomptes/simuler', body, status=400)
