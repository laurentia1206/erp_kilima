"""Héritage des rôles au centre d'approbation, profils exécutant/approbateur
et menus choisis par rôle (bogues des tests grandeur nature + évolution)."""
import bcrypt
from django.db import transaction
from django.test import TestCase
from rest_framework.test import APIClient

from core.auth import creer_token
from core.config_views import _inserer_affectation
from core.models import (PalierApprobateur, PalierValidation, Role, Societe,
                         Utilisateur)


class ProfilsEtMenusTests(TestCase):
    def setUp(self):
        self.soc = Societe.objects.create(code="TST", nom="Société de recette")
        self.roles = {}
        self.users = {}
        self.clients = {}
        for code in ["DFI", "DG", "ADMIN", "COMPTABLE"]:
            self._agent(code, code)
        palier = PalierValidation.objects.create(
            societe_id=self.soc.id, type_document="requisition", etape="demande",
            montant_min_usd=0, montant_max_usd=None, libelle="Validation")
        for code in ["DG", "ADMIN"]:
            PalierApprobateur.objects.create(palier=palier, role=self.roles[code],
                                             mode="conjoint")

    def _agent(self, nom, role_code, herite_de=None):
        role = self.roles.get(role_code)
        if role is None:
            role = Role.objects.create(code=role_code, libelle=role_code,
                                       herite_de=herite_de)
            self.roles[role_code] = role
        user = Utilisateur.objects.create(
            email=nom.lower() + "@test.local", nom=nom,
            password_hash=bcrypt.hashpw(b"pw", bcrypt.gensalt(rounds=4)).decode())
        _inserer_affectation(user.id, self.soc.id, role.id)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + creer_token(user.id))
        self.users[nom] = user
        self.clients[nom] = client
        return user

    def _req(self, methode, nom, path, data=None, status=200):
        with transaction.atomic():
            fn = getattr(self.clients[nom], methode)
            r = fn("/api/" + path, data, format="json")
        self.assertEqual(r.status_code, status, r.content)
        return r.json()

    def _nouvelle_requisition(self, nom="COMPTABLE", status=201):
        return self._req("post", nom, "requisitions", {
            "societe_id": str(self.soc.id), "objet": "Achat fournitures",
            "devise": "USD",
            "lignes": [{"description": "Fournitures", "quantite": 1,
                        "prix_unitaire": 100}]}, status)

    def test_role_herite_voit_et_valide_au_centre(self):
        """Un rôle personnalisé héritant du rôle du palier doit voir la pièce
        au centre d'approbation ET pouvoir la valider (bogue KAKO LOGISTICS)."""
        self._agent("valideur", "VALIDEUR_KL", herite_de="DG")
        req = self._nouvelle_requisition()
        centre = self._req("get", "valideur", "approbations")
        ids = [r["id"] for s in centre["societes"]
               for r in s.get("requisitions", [])] if "societes" in centre else []
        if not ids:  # structure plate éventuelle
            ids = [r["id"] for r in centre.get("requisitions", [])]
        self.assertIn(req["id"], ids, centre)
        rep = self._req("post", "valideur",
                        f"requisitions/{req['id']}/valider-demande",
                        {"decision": "valide"})
        self.assertIn(rep["statut"], ("soumise", "demande_validee"))

    def test_profil_executant_ne_valide_pas(self):
        req = self._nouvelle_requisition()
        Utilisateur.objects.filter(id=self.users["DG"].id).update(
            profil="executant")
        detail = self._req("post", "DG",
                           f"requisitions/{req['id']}/valider-demande",
                           {"decision": "valide"}, status=403)
        self.assertIn("exécutant", detail["detail"])
        centre = self._req("get", "DG", "approbations")
        pieces = [r for s in centre.get("societes", [])
                  for r in s.get("requisitions", [])]
        self.assertEqual(pieces, [], centre)

    def test_profil_approbateur_n_initie_pas(self):
        Utilisateur.objects.filter(id=self.users["COMPTABLE"].id).update(
            profil="approbateur")
        detail = self._nouvelle_requisition(status=403)
        self.assertIn("approbateur", detail["detail"])

    def test_menus_par_role_et_profil_exposes(self):
        """`/config/roles` accepte les modules, `/societes` publie la
        restriction, `/me` publie le profil."""
        self._agent("acheteur", "ACHETEUR", herite_de="COMPTABLE")
        role = self.roles["ACHETEUR"]
        self._req("patch", "DFI", f"config/roles/{role.id}",
                  {"modules": ["commercial", "approbations"]})
        self._req("patch", "DFI", f"config/roles/{role.id}",
                  {"modules": ["inconnu"]}, status=400)
        roles = self._req("get", "DFI", "config/roles")
        mods = next(r["modules"] for r in roles if r["code"] == "ACHETEUR")
        self.assertEqual(mods, ["approbations", "commercial"])
        societes = self._req("get", "acheteur", "societes")
        self.assertEqual(societes[0]["modules_autorises"],
                         ["approbations", "commercial"])
        # Un rôle système sans liste = aucune restriction.
        societes = self._req("get", "DG", "societes")
        self.assertIsNone(societes[0]["modules_autorises"])
        Utilisateur.objects.filter(id=self.users["acheteur"].id).update(
            profil="executant")
        me = self._req("get", "acheteur", "auth/me")
        self.assertEqual(me["profil"], "executant")
        agents = self._req("get", "DFI", "config/utilisateurs")
        profil = next(u["profil"] for u in agents
                      if u["email"] == "acheteur@test.local")
        self.assertEqual(profil, "executant")
