"""Règles de prix datées — tranches de quantité, lieux de livraison,
prix négociés par client/chantier (inspiré du classeur ciment KAKO).

Résolution par spécificité décroissante : client (chantier d'abord) >
lieu de livraison > grille standard du site. Dans chaque groupe, seules
les lignes de la grille EN VIGUEUR comptent : celles qui partagent la
plus récente date d'effet antérieure ou égale à la vente. La tranche
dont [qte_min, qte_max] contient la quantité donne le prix.

Un prix peut être saisi TTC et/ou en CDF (usage ciment) : il est ramené
en HT USD avec la TVA de l'article et le taux du jour fixé par le DFI.
"""
from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

from core import services

from .models import TarifRegle

ERREUR_TAUX = ("Taux du jour CDF non défini pour le {jour} : demandez au DFI "
               "de le fixer dans Trésorerie → Taux de change avant cette vente.")


class TarifIntrouvable(Exception):
    """Un tarif en devise existe mais ne peut pas être converti (taux absent)."""


def _en_vigueur(regles, quand: datetime):
    """Lignes de la grille en vigueur : plus récente date d'effet <= quand."""
    valides = [r for r in regles if r.date_effet <= quand]
    if not valides:
        return []
    top = max(r.date_effet for r in valides)
    return [r for r in valides if r.date_effet == top]


def _tranche(regles, qte: float):
    for r in sorted(regles, key=lambda r: float(r.qte_min)):
        if float(r.qte_min) <= qte and (r.qte_max is None or qte <= float(r.qte_max)):
            return r
    return None


def _ht_usd(regle: TarifRegle, article, jour: date) -> float:
    prix = float(regle.prix)
    if (regle.devise or "USD") != "USD":
        taux = services.get_taux_jour(jour, regle.devise)
        if not taux:
            raise TarifIntrouvable(ERREUR_TAUX.format(jour=jour.strftime("%d/%m/%Y")))
        prix = prix / float(taux)
    if regle.prix_ttc:
        taux_tva = float(article.taux_tva) if article.assujetti_tva else 0.0
        if taux_tva:
            prix = prix / (1 + taux_tva / 100)
    return round(prix, 2)


def _libelle(regle: TarifRegle, source: str) -> str:
    base = {"client": "Prix client négocié", "chantier": "Prix du chantier",
            "lieu": f"Prix du lieu « {regle.lieu} »",
            "grille": "Grille par tranches"}[source]
    tranche = ""
    if source == "grille" or regle.qte_max is not None or float(regle.qte_min) > 1:
        fin = ("+" if regle.qte_max is None
               else f"–{float(regle.qte_max):g}")
        tranche = f" · tranche {float(regle.qte_min):g}{fin}"
    return (f"{base}{tranche} · en vigueur depuis le "
            f"{regle.date_effet.strftime('%d/%m/%Y')}")


def resoudre_prix(article, qte: float, *, tiers_id=None, lieu: str | None = None,
                  chantier: str | None = None, quand: datetime | None = None):
    """Prix unitaire HT USD selon les règles datées, ou None (aucune règle).

    Retourne {prix, source, libelle, regle_id, devise, prix_affiche, prix_ttc}.
    Lève TarifIntrouvable si la conversion de devise est impossible.
    """
    quand = quand or datetime.now()
    jour = quand.date() if isinstance(quand, datetime) else quand
    if not isinstance(quand, datetime):
        quand = datetime.combine(quand, time.max)
    regles = list(TarifRegle.objects.filter(societe_id=article.societe_id,
                                            article_id=article.id, actif=True))
    if not regles:
        return None
    lieu_n = (lieu or "").strip().lower()
    chantier_n = (chantier or "").strip().lower()
    groupes = []
    if tiers_id:
        du_client = [r for r in regles if r.tiers_id and str(r.tiers_id) == str(tiers_id)]
        if chantier_n:
            groupes.append(("chantier", [r for r in du_client
                                         if (r.chantier or "").strip().lower() == chantier_n]))
        groupes.append(("client", [r for r in du_client if not (r.chantier or "").strip()]))
    if lieu_n:
        groupes.append(("lieu", [r for r in regles if not r.tiers_id
                                 and (r.lieu or "").strip().lower() == lieu_n]))
    groupes.append(("grille", [r for r in regles
                               if not r.tiers_id and not (r.lieu or "").strip()]))
    for source, groupe in groupes:
        r = _tranche(_en_vigueur(groupe, quand), qte)
        if r:
            return {"prix": _ht_usd(r, article, jour), "source": source,
                    "libelle": _libelle(r, source), "regle_id": str(r.id),
                    "devise": r.devise or "USD", "prix_affiche": float(r.prix),
                    "prix_ttc": bool(r.prix_ttc)}
    return None


def tracer_prix_force(user_id, article, document: str, prix_saisi: float,
                      resolution: dict | None):
    """Journalise une dérogation : prix saisi différent du tarif en vigueur."""
    if resolution is None or abs(float(prix_saisi) - resolution["prix"]) <= 0.01:
        return
    services.enregistrer_audit(
        user_id, "PRIX_FORCE", "tarif_regle", resolution["regle_id"], None,
        {"document": document, "article": article.code,
         "prix_tarif_usd": resolution["prix"], "prix_saisi_usd": float(prix_saisi),
         "tarif": resolution["libelle"]})


def regle_dict(r: TarifRegle, tiers_noms: dict | None = None,
               articles: dict | None = None) -> dict:
    art = (articles or {}).get(r.article_id)
    return {"id": str(r.id), "article_id": str(r.article_id),
            "article": art.code if art else None,
            "designation": art.designation if art else None,
            "date_effet": r.date_effet.isoformat(),
            "tiers_id": str(r.tiers_id) if r.tiers_id else None,
            "tiers": (tiers_noms or {}).get(r.tiers_id),
            "chantier": r.chantier or None, "lieu": r.lieu or None,
            "qte_min": float(r.qte_min),
            "qte_max": float(r.qte_max) if r.qte_max is not None else None,
            "devise": r.devise or "USD", "prix": float(r.prix),
            "prix_ttc": bool(r.prix_ttc), "note": r.note or None,
            "actif": bool(r.actif)}
