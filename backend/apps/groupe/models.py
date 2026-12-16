"""Modèles : Opérations intersociétés. Noms de tables historiques conservés."""
from __future__ import annotations
import uuid
from django.db import models


class ReceptionInter(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    societe_id = models.UUIDField()
    commande_id = models.UUIDField()
    numero = models.CharField(max_length=32)
    date_reception = models.DateField()
    note = models.CharField(max_length=255, null=True, blank=True)
    statut = models.CharField(max_length=16, default="confirmee")
    confirme_par = models.UUIDField(null=True, blank=True)
    date_confirmation = models.DateTimeField(null=True, blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = True
        db_table = "reception_inter"


class LigneReceptionInter(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reception_id = models.UUIDField()
    ligne_commande_id = models.UUIDField()
    qte_bon = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    qte_mauvais = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    qte_manquante = models.DecimalField(max_digits=18, decimal_places=3, default=0)

    class Meta:
        managed = True
        db_table = "ligne_reception_inter"



class FraisReceptionInter(models.Model):
    """Frais accessoires d'achat incorpores au cout d'entree d'une reception
    intersociete (OHADA : cout d'acquisition = prix d'achat + frais).
    Deux sources : le transport du groupe au prix convenu de la course
    (charge 611 / provision 408 « factures non parvenues », soldee par la
    facture miroir du transporteur) et une depense du circuit
    requisition -> ordre execute (deja comptabilisee a l'execution : seule
    la valorisation du stock la reprend, le 603 la neutralise)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reception_id = models.UUIDField()
    societe_id = models.UUIDField()
    source = models.CharField(max_length=16)  # 'transport' | 'depense'
    libelle = models.CharField(max_length=255)
    montant_usd = models.DecimalField(max_digits=18, decimal_places=2)
    # Part incorporee au stock (transport : hors quote-part des manquants).
    montant_stock_usd = models.DecimalField(max_digits=18, decimal_places=2,
                                            default=0)
    course_id = models.UUIDField(null=True, blank=True)
    ordre_id = models.UUIDField(null=True, blank=True)
    statut_fnp = models.CharField(max_length=16, null=True, blank=True)
    ecriture_id = models.UUIDField(null=True, blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = True
        db_table = "frais_reception_inter"
