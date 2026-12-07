"""Contrôles d'espèces renforcés : billetage d'ouverture tracé, contrôle de
caisse en cours de session (écart justifié), rapport Z listant les comptages,
et code PIN de verrouillage du POS."""
from django.test import TestCase
from rest_framework.test import APIClient

from core.config_views import _inserer_affectation
from core.models import Societe, Utilisateur, Role
from apps.tresorerie.models import Caisse


class ControleCaisseTests(TestCase):
    def setUp(self):
        self.soc = Societe.objects.create(code='QK', nom='Société caisse')
        self.dfi = Utilisateur.objects.create(email='dfi@caisse.local', nom='DFI',
                                              password_hash='unused')
        role, _ = Role.objects.get_or_create(code='DFI', defaults={'libelle': 'DFI'})
        _inserer_affectation(self.dfi.id, self.soc.id, role.id)
        self.caisse = Caisse.objects.create(societe_id=self.soc.id, libelle='Caisse test',
                                            compte_comptable='5711', est_principale=True)
        self.client = APIClient()
        self.client.force_authenticate(self.dfi)

    def _ouvrir(self, **extra):
        return self.client.post(f'/api/caisse/{self.caisse.id}/ouvrir',
                                {'fond_initial_usd': 100, 'fond_initial_cdf': 0, **extra},
                                format='json')

    def test_billetage_ouverture_verifie_et_trace(self):
        # Billetage incohérent avec le fond déclaré : refusé.
        r = self._ouvrir(billetage_usd={'50': 1})
        self.assertEqual(r.status_code, 400, r.content)
        # Billetage exact : la session s'ouvre et le comptage est tracé.
        r = self._ouvrir(billetage_usd={'50': 2})
        self.assertEqual(r.status_code, 201, r.content)
        j = self.client.get(f'/api/caisse/{self.caisse.id}/journal').json()
        self.assertEqual(len(j['controles']), 1)
        self.assertEqual(j['controles'][0]['type'], 'ouverture')
        self.assertEqual(j['controles'][0]['billetage']['USD'], {'50': 2})

    def test_controle_en_session_et_rapport_z(self):
        self.assertEqual(self._ouvrir(billetage_usd={'100': 1}).status_code, 201)
        url = f'/api/caisse/{self.caisse.id}/controle'
        # Écart sans explication : refusé.
        r = self.client.post(url, {'physique_usd': 90, 'physique_cdf': 0}, format='json')
        self.assertEqual(r.status_code, 400, r.content)
        # Écart expliqué : enregistré, et l'écart dépasse le seuil (5 USD) → alerte.
        r = self.client.post(url, {'physique_usd': 90, 'physique_cdf': 0,
                                   'commentaire': 'Monnaie rendue non enregistrée'},
                             format='json')
        self.assertEqual(r.status_code, 201, r.content)
        corps = r.json()
        self.assertEqual(corps['ecart']['USD'], -10.0)
        self.assertTrue(corps['alerte_dfi'])
        # Comptage juste : pas d'alerte, pas de commentaire exigé.
        r = self.client.post(url, {'physique_usd': 100, 'physique_cdf': 0}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertFalse(r.json()['alerte_dfi'])
        # La clôture produit un rapport Z qui liste les comptages de la session.
        r = self.client.post(f'/api/caisse/{self.caisse.id}/cloturer',
                             {'physique_usd': 100, 'physique_cdf': 0}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        types = [c['type'] for c in r.json()['controles']]
        self.assertEqual(types, ['ouverture', 'controle', 'controle'])

    def test_pin_pos(self):
        base = f'societe_id={self.soc.id}'
        # PIN invalide refusé ; déverrouillage sans PIN défini : 409.
        self.assertEqual(self.client.post(f'/api/commercial/pos/pin?{base}',
                                          {'pin': '12'}, format='json').status_code, 422)
        self.assertEqual(self.client.post(f'/api/commercial/pos/deverrouiller?{base}',
                                          {'pin': '1234'}, format='json').status_code, 409)
        # Définition puis vérification.
        self.assertEqual(self.client.post(f'/api/commercial/pos/pin?{base}',
                                          {'pin': '2468'}, format='json').status_code, 200)
        self.assertEqual(self.client.post(f'/api/commercial/pos/deverrouiller?{base}',
                                          {'pin': '0000'}, format='json').status_code, 403)
        r = self.client.post(f'/api/commercial/pos/deverrouiller?{base}',
                             {'pin': '2468'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
