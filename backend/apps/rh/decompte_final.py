"""Décompte final complet — portage fidèle de l'application autonome
« Décompte RH » (Projects/decompte-rh, server/rh.js), législation sociale RDC.

Références :
- Code du travail (loi 015/2002 modifiée par loi 16/010 de 2016) :
  art. 63 (indemnité compensatoire de préavis), art. 64 (préavis 14 j.o.
  + 7 j.o./année ; démission = moitié), art. 69-70 (CDD), art. 71 (essai),
  art. 72 (faute lourde), art. 140-145 (congés), art. 100 (paiement 2 j.o.).
- Arrêté 12/CAB.MIN/TPS/117/2005 : maîtrise 1 mois + 9 j.o./an,
  cadres 3 mois + 16 j.o./an.
- CCIN : congés 1,5 j.o./mois (18 j/an), +2 j.o. par tranche de 5 ans.
- Décret 18/041 (CNSS) : part salariale 5 %.
- OL 69/009 modifiée (IPR) : barème mensuel 4 tranches (3/15/30/40 %),
  réduction 2 %/personne à charge (max 9), plafond 30 %, minimum 2 000 FC.
- ONEM 0,5 % et INPP 1-3 % : charges patronales (information).

Le résultat garde la structure (clés camelCase, version 3) de l'application
autonome : le document imprimable du navigateur est le même gabarit.
"""
import json
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

D = Decimal
CENT = D('0.01')

PARAMS_DEFAUT = {
    'diviseurJournalier': 26,
    'debutMoisPaie': 27,               # mois de paie du 27 au 26 (1 = mois civil)
    'congesJoursParAn': 18,
    'congesMajoration5Ans': 2,
    'preavis': {
        'classifie': {'base': 14, 'parAnnee': 7},
        'maitrise': {'base': 26, 'parAnnee': 9},
        'cadre': {'base': 78, 'parAnnee': 16},
    },
    'cnssSalariePct': '0.05',
    'baremeIPRMensuelCDF': [
        {'jusqua': 162000, 'taux': '0.03'},
        {'jusqua': 1800000, 'taux': '0.15'},
        {'jusqua': 3600000, 'taux': '0.30'},
        {'jusqua': None, 'taux': '0.40'},
    ],
    'iprReductionParDependant': '0.02',
    'iprMaxDependants': 9,
    'iprPlafondPct': '0.30',
    'iprMinimumCDF': 2000,
    'logementExonerePctMax': '0.30',
    'transportExonere': True,
    'indemniteSortie': {
        'actif': True,
        'moisParAnnee': '0.25',
        'typesEligibles': ['licenciement', 'retraite', 'deces', 'fin_cdd',
                           'rupture_cdd_employeur', 'commun_accord'],
    },
    'chargesPatronales': {'cnss': '0.13', 'onem': '0.005', 'inpp': '0.03'},
}

TYPES_RUPTURE = {
    'licenciement': 'Licenciement (motif valable)',
    'demission': 'Démission',
    'faute_lourde': 'Licenciement pour faute lourde',
    'fin_cdd': 'Fin de CDD (arrivée du terme)',
    'rupture_cdd_employeur': "Rupture anticipée du CDD par l'employeur",
    'deces': "Décès de l'agent",
    'retraite': 'Retraite',
    'essai': "Résiliation pendant la période d'essai",
    'commun_accord': "Rupture d'un commun accord",
}

LIB_CATEGORIE = {'classifie': 'classifié', 'maitrise': 'agent de maîtrise', 'cadre': 'cadre'}


def params_decompte(societe_id=None):
    """Paramètres légaux, surchargés par le paramètre société `rh.decompte`."""
    p = deepcopy(PARAMS_DEFAUT)
    if societe_id:
        from core import services
        try:
            extra = json.loads(services.get_parametre('rh.decompte', societe_id, '{}') or '{}')
        except ValueError:
            extra = {}
        if isinstance(extra, dict):
            for k, v in extra.items():
                if k in p:
                    p[k] = v
    return p


def arr2(n):
    return float(D(str(n)).quantize(CENT, rounding=ROUND_HALF_UP))


def _d(v):
    try:
        return D(str(v if v not in (None, '') else 0))
    except Exception:
        return D(0)


def _vrai(v):
    return v in (True, 1, '1', 'oui', 'true')


def _vide(v):
    return v is None or v == ''


def _date(s):
    return date.fromisoformat(str(s)[:10])


# ---------- Dates ----------

def annees_entieres(debut, fin):
    d, f = _date(debut), _date(fin)
    if f <= d:
        return 0
    ans = f.year - d.year
    anniv = _ajouter_annees(d, ans)
    if anniv > f:
        ans -= 1
    return max(0, ans)


def _ajouter_annees(d, n):
    try:
        return d.replace(year=d.year + n)
    except ValueError:                    # 29 février
        return d.replace(year=d.year + n, day=28)


def _ajouter_mois(d, n):
    # Même convention que Date.setMonth : le dépassement déborde sur le mois suivant.
    mois0 = d.month - 1 + n
    annee = d.year + mois0 // 12
    mois = mois0 % 12 + 1
    jours_mois = [31, 29 if annee % 4 == 0 and (annee % 100 != 0 or annee % 400 == 0) else 28,
                  31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mois - 1]
    if d.day > jours_mois:
        deborde = d.day - jours_mois
        if mois == 12:
            return date(annee + 1, 1, deborde)
        return date(annee, mois + 1, deborde)
    return date(annee, mois, d.day)


def mois_entiers(debut, fin):
    d, f = _date(debut), _date(fin)
    if f <= d:
        return 0
    mois = (f.year - d.year) * 12 + (f.month - d.month)
    if _ajouter_mois(d, mois) > f:
        mois -= 1
    return max(0, mois)


def detail_anciennete(debut, fin):
    d, f = _date(debut), _date(fin)
    if f <= d:
        return {'annees': 0, 'mois': 0, 'jours': 0, 'totalJours': 0}
    annees = annees_entieres(debut, fin)
    apres_annees = _ajouter_annees(d, annees)
    mois = (f.year - apres_annees.year) * 12 + (f.month - apres_annees.month)
    apres_mois = _ajouter_mois(apres_annees, mois)
    if apres_mois > f:
        mois -= 1
        apres_mois = _ajouter_mois(apres_annees, mois)
    return {'annees': annees, 'mois': max(0, mois), 'jours': max(0, (f - apres_mois).days),
            'totalJours': (f - d).days}


def ajouter_jours(iso, nb):
    return (_date(iso) + timedelta(days=nb)).isoformat()


def jours_ouvrables_entre(debut, fin):
    """Jours ouvrables (lundi à samedi) entre deux dates, bornes incluses."""
    if not debut or not fin or str(fin) < str(debut):
        return 0
    d, f = _date(debut), _date(fin)
    nb = 0
    garde = 0
    while d <= f and garde < 4000:
        if d.weekday() != 6:              # dimanche exclu
            nb += 1
        d += timedelta(days=1)
        garde += 1
    return nb


def periode_paie(jour_iso, jour_debut):
    """Mois de paie contenant la date (27→26 par défaut ; 1 = mois civil)."""
    MOIS_FR = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet',
               'août', 'septembre', 'octobre', 'novembre', 'décembre']
    j = min(28, max(1, int(round(float(jour_debut or 1)))))
    a, m, jour = (int(x) for x in str(jour_iso)[:10].split('-'))
    if j == 1:
        debut = date(a, m, 1)
        fin = _ajouter_mois(date(a, m, 1), 1) - timedelta(days=1)
    elif jour >= j:
        debut = date(a, m, j)
        fin = _ajouter_mois(debut, 1) - timedelta(days=1)
    else:
        debut = _ajouter_mois(date(a, m, j), -1)
        fin = date(a, m, j) - timedelta(days=1)
    nom = fin if j > 15 else debut
    return {'debut': debut.isoformat(), 'fin': fin.isoformat(), 'jourDebut': j,
            'annee': nom.year, 'mois': nom.month,
            'libelle': f'{MOIS_FR[nom.month - 1]} {nom.year}'}


# ---------- Préavis / congés / IPR ----------

def jours_preavis(categorie, anciennete, type_rupture, params):
    if type_rupture in ('faute_lourde', 'fin_cdd', 'rupture_cdd_employeur',
                        'deces', 'retraite', 'commun_accord'):
        return 0
    if type_rupture == 'essai':
        return 3
    bar = params['preavis'].get(categorie) or params['preavis']['classifie']
    total = bar['base'] + bar['parAnnee'] * anciennete
    if type_rupture == 'demission':
        return -(-total // 2)             # arrondi supérieur
    return total


def jours_conges_dus(date_debut_periode, date_fin, anciennete, jours_deja_pris, params):
    taux_annuel = D(str(params['congesJoursParAn'])) + \
        D(anciennete // 5) * D(str(params['congesMajoration5Ans']))
    mois = mois_entiers(date_debut_periode, date_fin)
    acquis = taux_annuel / 12 * mois
    return {'tauxAnnuel': float(taux_annuel), 'moisComptes': mois, 'acquis': arr2(acquis),
            'dus': max(0.0, arr2(acquis - _d(jours_deja_pris)))}


def calculer_ipr(imposable_cdf, personnes_a_charge, params):
    imposable_cdf = _d(imposable_cdf)
    if imposable_cdf <= 0:
        return {'tranches': [], 'brut': 0, 'reduction': 0, 'nbDependants': 0, 'ipr': 0}
    tranches = []
    precedent = D(0)
    brut = D(0)
    for t in params['baremeIPRMensuelCDF']:
        plafond = None if t['jusqua'] is None else D(str(t['jusqua']))
        haut = imposable_cdf if plafond is None else min(imposable_cdf, plafond)
        largeur = max(D(0), haut - precedent)
        if largeur > 0:
            impot = largeur * D(str(t['taux']))
            tranches.append({'de': float(precedent), 'a': t['jusqua'],
                             'taux': float(D(str(t['taux']))), 'assiette': arr2(largeur),
                             'impot': arr2(impot)})
            brut += impot
        if plafond is None or imposable_cdf <= plafond:
            break
        precedent = plafond
    nb = min(int(personnes_a_charge or 0), int(params['iprMaxDependants']))
    reduction = brut * D(str(params['iprReductionParDependant'])) * nb
    ipr = brut - reduction
    ipr = min(ipr, imposable_cdf * D(str(params['iprPlafondPct'])))
    ipr = max(ipr, min(D(str(params['iprMinimumCDF'])), imposable_cdf))
    return {'tranches': tranches, 'brut': arr2(brut), 'reduction': arr2(reduction),
            'nbDependants': nb, 'ipr': arr2(ipr)}


# ---------- Montant en lettres ----------

UNITES = ['zéro', 'un', 'deux', 'trois', 'quatre', 'cinq', 'six', 'sept', 'huit',
          'neuf', 'dix', 'onze', 'douze', 'treize', 'quatorze', 'quinze', 'seize',
          'dix-sept', 'dix-huit', 'dix-neuf']
DIZAINES = ['', '', 'vingt', 'trente', 'quarante', 'cinquante', 'soixante',
            'soixante', 'quatre-vingt', 'quatre-vingt']


def _moins_de_cent(n):
    if n < 20:
        return UNITES[n]
    d, u = divmod(n, 10)
    if d in (7, 9):
        if d == 7 and u == 1:
            return 'soixante et onze'
        return DIZAINES[d] + '-' + UNITES[10 + u]
    if u == 0:
        return 'quatre-vingts' if d == 8 else DIZAINES[d]
    if u == 1 and d != 8:
        return DIZAINES[d] + ' et un'
    return DIZAINES[d] + '-' + UNITES[u]


def _moins_de_mille(n):
    c, r = divmod(n, 100)
    if c == 0:
        return _moins_de_cent(r)
    cent = 'cent' if c == 1 else UNITES[c] + (' cents' if r == 0 else ' cent')
    return cent if r == 0 else cent + ' ' + _moins_de_cent(r)


def entier_en_lettres(n):
    n = int(abs(n))
    if n == 0:
        return 'zéro'
    parties = []
    milliards, reste = divmod(n, 10 ** 9)
    millions, reste = divmod(reste, 10 ** 6)
    milliers, reste = divmod(reste, 1000)
    if milliards:
        parties.append(_moins_de_mille(milliards) + (' milliards' if milliards > 1 else ' milliard'))
    if millions:
        parties.append(_moins_de_mille(millions) + (' millions' if millions > 1 else ' million'))
    if milliers:
        if milliers == 1:
            parties.append('mille')
        else:
            txt = _moins_de_mille(milliers)
            txt = txt[:-1] if txt.endswith('cents') else txt
            txt = txt[:-1] if txt.endswith('quatre-vingts') else txt
            parties.append(txt + ' mille')
    if reste:
        parties.append(_moins_de_mille(reste))
    return ' '.join(parties)


def montant_en_lettres(montant, devise):
    negatif = montant < 0
    abs_cents = int(round(abs(float(montant)) * 100))
    entier, cents = divmod(abs_cents, 100)
    if devise == 'CDF':
        unite = 'francs congolais' if entier > 1 else 'franc congolais'
        sous = 'centimes' if cents > 1 else 'centime'
    elif devise == 'USD':
        unite = 'dollars américains' if entier > 1 else 'dollar américain'
        sous = 'cents' if cents > 1 else 'cent'
    else:
        unite = devise
        sous = 'cents' if cents > 1 else 'cent'
    texte = entier_en_lettres(entier)
    if texte.endswith(('million', 'millions', 'milliard', 'milliards')):
        texte += ' de'
    texte += ' ' + unite
    if cents:
        texte += ' et ' + entier_en_lettres(cents) + ' ' + sous
    return ('moins ' if negatif else '') + texte


# ---------- Décompte final ----------

def _fr(v):
    """Nombre au format français (comme toLocaleString fr-FR, 2 décimales max)."""
    n = arr2(v)
    entier, frac = divmod(abs(n), 1)
    signe = '-' if n < 0 else ''
    groupe = f'{int(entier):,}'.replace(',', '\u202f')
    cents = round(frac * 100)
    if cents == 0:
        return signe + groupe
    if cents % 10 == 0:
        return signe + groupe + ',' + str(cents // 10)
    return signe + groupe + ',' + f'{cents:02d}'


def _pc(t):
    return _fr(float(D(str(t)) * 100))


def _fr_date(iso):
    p = str(iso)[:10].split('-')
    return f'{p[2]}/{p[1]}/{p[0]}'


def calculer_decompte(donnees, agent, params):
    """Portage fidèle de calculerDecompte (rh.js, version 3).

    `agent` : { nom, matricule, fonction, categorie, typeContrat, dateEngagement,
      devise, salaireBase, primes, indemniteLogement, indemniteTransport,
      autresAvantages, personnesACharge }
    `donnees` : mêmes clés que l'application autonome (typeRupture, dateFin, …).
    """
    erreurs = []
    if donnees.get('typeRupture') not in TYPES_RUPTURE:
        erreurs.append('Type de rupture invalide.')
    if not donnees.get('dateFin'):
        erreurs.append('Date de fin de service obligatoire.')
    if not agent:
        erreurs.append('Agent introuvable.')
    if erreurs:
        return {'erreurs': erreurs}
    if str(agent['dateEngagement']) > str(donnees['dateFin']):
        return {'erreurs': ["La date de fin précède la date d'engagement."]}

    n = lambda v: _d(donnees.get(v))
    devise = agent.get('devise') or 'USD'
    taux_cdf = _d(donnees.get('tauxChangeCDF'))
    if devise != 'CDF' and taux_cdf <= 0:
        return {'erreurs': ["Taux de change vers le CDF obligatoire pour le calcul de l'IPR."]}
    en_cdf = (lambda m: m) if devise == 'CDF' else (lambda m: m * taux_cdf)
    depuis_cdf = (lambda m: m) if devise == 'CDF' else (lambda m: m / taux_cdf)
    diviseur = int(params['diviseurJournalier'])
    fr, pc, lib = _fr, _pc, lambda m: f'{_fr(m)} {devise}'

    # --- I. Rémunération mensuelle de référence ---
    base = _d(agent.get('salaireBase'))
    primes = _d(agent.get('primes'))
    logement = _d(agent.get('indemniteLogement'))
    transport = _d(agent.get('indemniteTransport'))
    autres = _d(agent.get('autresAvantages'))
    brut_mensuel = base + primes + logement + transport + autres
    taux_journalier = brut_mensuel / diviseur

    logement_exonere = min(logement, D(str(params['logementExonerePctMax'])) * (brut_mensuel - logement))
    transport_exonere = transport if params['transportExonere'] else D(0)
    ratio_exonere = (logement_exonere + transport_exonere) / brut_mensuel if brut_mensuel > 0 else D(0)

    elements = []
    for code, libelle, mensuel, exonere, note in [
        ('base', 'Salaire de base', base, D(0), ''),
        ('primes', 'Primes et accessoires', primes, D(0), ''),
        ('logement', 'Indemnité de logement', logement, logement_exonere,
         ('' if not logement else (
             f"Exonérée à hauteur de {pc(params['logementExonerePctMax'])} % du brut hors logement, soit {fr(logement_exonere)}"
             if logement_exonere < logement - D('0.005')
             else f"Exonérée (≤ {pc(params['logementExonerePctMax'])} % du brut hors logement)"))),
        ('transport', 'Indemnité de transport', transport, transport_exonere,
         'Exonérée' if transport_exonere else ''),
        ('autres', 'Autres avantages', autres, D(0), ''),
    ]:
        if code != 'base' and mensuel <= 0:
            continue
        elements.append({
            'code': code, 'libelle': libelle, 'note': note,
            'mensuel': arr2(mensuel), 'journalier': arr2(mensuel / diviseur),
            'exonereMensuel': arr2(exonere), 'imposableMensuel': arr2(mensuel - exonere),
            'partImposable': float((mensuel - exonere) / mensuel) if mensuel > 0 else 1,
        })

    anciennete = annees_entieres(agent['dateEngagement'], donnees['dateFin'])
    anc = detail_anciennete(agent['dateEngagement'], donnees['dateFin'])

    # --- II. Salaire de la dernière période de paie ---
    per = periode_paie(donnees['dateFin'], params['debutMoisPaie'])
    debut_salaire = max(per['debut'], str(agent['dateEngagement'])[:10])
    jours_ouvrables_periode = min(diviseur, jours_ouvrables_entre(debut_salaire, donnees['dateFin']))
    jours_prestes = jours_ouvrables_periode if _vide(donnees.get('joursPrestesMois')) \
        else float(n('joursPrestesMois'))
    deja_paye = _vrai(donnees.get('salaireMoisDejaPaye'))
    sal_lignes = []
    if jours_prestes > 0:
        for e in elements:
            m = arr2(D(str(e['mensuel'])) * D(str(jours_prestes)) / diviseur)
            sal_lignes.append({
                'code': e['code'], 'libelle': e['libelle'], 'baseMensuelle': e['mensuel'],
                'jours': jours_prestes,
                'detail': f"{fr(e['mensuel'])} × {fr(jours_prestes)} / {diviseur}",
                'montant': m, 'imposable': arr2(D(str(m)) * D(str(e['partImposable']))),
                'note': e['note'],
            })
    if n('primeMois') > 0:
        sal_lignes.append({
            'code': 'prime_mois',
            'libelle': (donnees.get('libellePrimeMois') or '').strip() or 'Prime / gain exceptionnel du mois',
            'baseMensuelle': None, 'jours': None, 'detail': 'Montant saisi (imposable)',
            'montant': arr2(n('primeMois')), 'imposable': arr2(n('primeMois')), 'note': '',
        })
    sal_brut = arr2(sum(D(str(x['montant'])) for x in sal_lignes))
    sal_imposable = arr2(sum(D(str(x['imposable'])) for x in sal_lignes))

    # --- III. Indemnités de fin de contrat ---
    ind = []
    autres_retenues = []
    type_rupture = donnees['typeRupture']
    est_demission = type_rupture == 'demission'

    jp = jours_preavis(agent.get('categorie'), anciennete, type_rupture, params)
    notification = donnees.get('dateNotification') or ''
    if notification and str(notification) > str(donnees['dateFin']):
        notification = ''
    if _vide(donnees.get('joursPreavisPrestes')) and notification:
        prestes_declares = jours_ouvrables_entre(ajouter_jours(notification, 1), donnees['dateFin'])
    else:
        prestes_declares = float(n('joursPreavisPrestes'))
    preavis_prestes = min(prestes_declares, jp)
    preavis_restant = max(0, jp - preavis_prestes)
    traitement = donnees.get('preavisNonPreste')
    if traitement not in ('paye', 'dispense', 'retenu'):
        traitement = ('retenu' if _vrai(donnees.get('retenirPreavisDemission')) else 'dispense') \
            if est_demission else 'paye'
    bar = params['preavis'].get(agent.get('categorie')) or params['preavis']['classifie']
    SANS_PREAVIS = {
        'faute_lourde': 'Faute lourde : résiliation immédiate, sans préavis (art. 72)',
        'fin_cdd': 'Fin du CDD à son terme : pas de préavis (art. 69)',
        'rupture_cdd_employeur': 'Rupture anticipée du CDD : réparée par les dommages-intérêts (art. 70), pas de préavis',
        'deces': "Décès de l'agent : pas de préavis",
        'retraite': 'Départ à la retraite : pas de préavis',
        'commun_accord': "Rupture d'un commun accord : pas de préavis",
    }
    etapes = []
    if type_rupture == 'essai':
        etapes.append("Période d'essai : préavis de 3 jours ouvrables (art. 71)")
    elif jp > 0:
        total = bar['base'] + bar['parAnnee'] * anciennete
        etapes.append(f"Catégorie « {LIB_CATEGORIE.get(agent.get('categorie'), agent.get('categorie'))} » : "
                      f"{bar['base']} j.o. + {bar['parAnnee']} j.o. × {anciennete} année(s) entière(s) = {total} j.o.")
        if est_demission:
            etapes.append(f"Démission : moitié du préavis employeur (art. 64) = {jp} j.o. dus par l'agent")
    else:
        etapes.append(SANS_PREAVIS.get(type_rupture, 'Aucun préavis pour ce type de rupture'))
    montant_preavis = D(0)
    if jp > 0:
        if notification:
            etapes.append(f"Notification le {_fr_date(notification)}, dernier jour de travail le {_fr_date(donnees['dateFin'])}")
        etapes.append(f'Préavis presté : {fr(preavis_prestes)} j.o. — non presté : {fr(preavis_restant)} j.o.')
        if preavis_restant > 0:
            valeur = arr2(taux_journalier * D(str(preavis_restant)))
            if traitement == 'paye':
                montant_preavis = D(str(valeur))
                if est_demission:
                    etapes.append("Dispense de prester accordée par l'employeur : les jours non prestés sont payés à l'agent")
                etapes.append(f'{fr(preavis_restant)} j.o. × {fr(taux_journalier)} = {fr(valeur)}')
            elif traitement == 'retenu':
                autres_retenues.append({
                    'code': 'preavis_du', 'libelle': "Préavis non presté dû par l'agent",
                    'detail': f'{fr(preavis_restant)} j.o. × {fr(taux_journalier)} (art. 63 et 64)',
                    'montant': valeur,
                })
                etapes.append(f"Jours non prestés dus par l'agent : {fr(valeur)} retenus (voir « Autres retenues »)")
            else:
                etapes.append('Dispense de prester accordée : jours non prestés ni payés ni retenus')
        else:
            etapes.append("Préavis entièrement presté : ces jours sont rémunérés dans le salaire, "
                          "aucune indemnité compensatoire n'est due")
    ind.append({
        'code': 'preavis', 'libelle': 'Indemnité compensatoire de préavis',
        'reference': 'art. 63 al. 3 et 64 du Code du travail',
        'baseLibelle': 'Taux journalier', 'base': arr2(taux_journalier),
        'nombre': preavis_restant if montant_preavis else 0, 'unite': 'j.o.',
        'montant': arr2(montant_preavis),
        'imposable': arr2(montant_preavis * (1 - ratio_exonere)), 'etapes': etapes,
    })

    # Congés
    debut_periode = donnees.get('dateDebutPeriodeConge') or str(agent['dateEngagement'])[:10]
    cong = jours_conges_dus(debut_periode, donnees['dateFin'], anciennete,
                            n('joursCongesDejaPris'), params)
    conges_manuel = not _vide(donnees.get('joursCongesManuel'))
    jours_conges = float(n('joursCongesManuel')) if conges_manuel else cong['dus']
    m_conges = arr2(taux_journalier * D(str(jours_conges)))
    majoration = (anciennete // 5) * params['congesMajoration5Ans']
    etapes = [
        (f"Droit annuel : {params['congesJoursParAn']} j.o. + {fr(majoration)} j.o. de majoration d'ancienneté "
         f"({anciennete // 5} tranche(s) de 5 ans) = {fr(cong['tauxAnnuel'])} j.o./an") if majoration
        else f"Droit annuel : {fr(cong['tauxAnnuel'])} j.o. par an ({fr(cong['tauxAnnuel'] / 12)} j.o. par mois entier)",
        (f"Période du {_fr_date(debut_periode)} au {_fr_date(donnees['dateFin'])} : {cong['moisComptes']} mois entier(s) "
         f"× {fr(cong['tauxAnnuel'])}/12 = {fr(cong['acquis'])} j.o. acquis"),
        f"Congés déjà pris : {fr(n('joursCongesDejaPris'))} j.o. — solde {fr(cong['dus'])} j.o.",
    ]
    if conges_manuel:
        etapes.append(f'Nombre de jours fixé manuellement : {fr(jours_conges)} j.o.')
    etapes.append(f'{fr(jours_conges)} j.o. × {fr(taux_journalier)} = {fr(m_conges)}'
                  if jours_conges > 0 else 'Aucun jour de congé restant dû')
    ind.append({
        'code': 'conges', 'libelle': 'Indemnité compensatoire de congés',
        'reference': 'art. 141 à 144 du Code du travail',
        'baseLibelle': 'Taux journalier', 'base': arr2(taux_journalier),
        'nombre': jours_conges, 'unite': 'j.o.',
        'montant': m_conges, 'imposable': arr2(D(str(m_conges)) * (1 - ratio_exonere)),
        'etapes': etapes,
    })

    # Indemnité de sortie
    isort = params['indemniteSortie']
    choix = donnees.get('indemniteSortie')
    appliquee = True if choix == 'oui' else (
        False if choix == 'non' else (isort['actif'] and type_rupture in isort['typesEligibles']))
    libelle_sortie = 'Indemnité de fin de carrière' if type_rupture == 'retraite' else 'Indemnité de sortie'
    mois_par_annee = D(str(isort['moisParAnnee']))
    mois_sortie = arr2(mois_par_annee * anciennete) if appliquee else 0
    m_sortie = arr2(brut_mensuel * mois_par_annee * anciennete) if appliquee else 0
    etapes = (['Non appliquée pour ce décompte'] if not appliquee else
              [f"Usage de l'entreprise : {fr(mois_par_annee)} mois de salaire par année complète de service",
               "Moins d'une année complète de service : aucune indemnité"] if anciennete < 1 else
              [f"Usage de l'entreprise : {fr(mois_par_annee)} mois de salaire × {anciennete} année(s) complète(s) = {fr(mois_par_annee * anciennete)} mois",
               f'{fr(mois_par_annee * anciennete)} mois × {fr(brut_mensuel)} = {fr(m_sortie)}'])
    ind.append({
        'code': 'sortie', 'libelle': libelle_sortie,
        'reference': "usage de l'entreprise — la CCIN (art. 37) renvoie aux conventions",
        'baseLibelle': 'Brut mensuel', 'base': arr2(brut_mensuel),
        'nombre': mois_sortie, 'unite': 'mois', 'montant': m_sortie, 'imposable': m_sortie,
        'etapes': etapes,
    })

    # Gratification prorata
    if n('gratificationMois') > 0:
        mois_annee = mois_entiers(str(donnees['dateFin'])[:4] + '-01-01', donnees['dateFin'])
        g = n('gratificationMois')
        m = arr2(brut_mensuel * g * D(mois_annee) / 12)
        ind.append({
            'code': 'gratification', 'libelle': 'Gratification au prorata', 'reference': 'contrat / usage',
            'baseLibelle': 'Brut mensuel', 'base': arr2(brut_mensuel),
            'nombre': arr2(g * D(mois_annee) / 12), 'unite': 'mois', 'montant': m, 'imposable': m,
            'etapes': [f"{fr(g)} mois de gratification × {mois_annee}/12 (mois entiers de l'année en cours)",
                       f'{fr(g * D(mois_annee) / 12)} mois × {fr(brut_mensuel)} = {fr(m)}'],
        })

    # Dommages-intérêts
    di = n('dommagesInterets')
    cdd_rompu = type_rupture == 'rupture_cdd_employeur' and n('moisRestantsCDD') > 0
    if cdd_rompu:
        di = D(str(arr2(brut_mensuel * n('moisRestantsCDD'))))
    if di > 0:
        ind.append({
            'code': 'di', 'libelle': 'Dommages-intérêts',
            'reference': 'art. 70 du Code du travail' if cdd_rompu else 'art. 63 du Code du travail',
            'baseLibelle': 'Brut mensuel' if cdd_rompu else 'Montant',
            'base': arr2(brut_mensuel) if cdd_rompu else arr2(di),
            'nombre': float(n('moisRestantsCDD')) if cdd_rompu else 1,
            'unite': 'mois' if cdd_rompu else '',
            'montant': arr2(di), 'imposable': 0,
            'etapes': [(f"Rupture anticipée du CDD : salaires et avantages jusqu'au terme, soit "
                        f"{fr(n('moisRestantsCDD'))} mois × {fr(brut_mensuel)} = {fr(di)}") if cdd_rompu
                       else 'Réparation du préjudice (maximum 36 mois de rémunération) — non imposable'],
        })

    # Frais funéraires / autres non imposables
    if type_rupture == 'deces' and n('fraisFuneraires') > 0:
        ind.append({
            'code': 'funeraires', 'libelle': "Frais funéraires (à charge de l'employeur)",
            'reference': 'convention / usage', 'baseLibelle': 'Montant',
            'base': arr2(n('fraisFuneraires')), 'nombre': 1, 'unite': '',
            'montant': arr2(n('fraisFuneraires')), 'imposable': 0,
            'etapes': ['Versés aux ayants droit avec le décompte (art. 100) — non imposables'],
        })
    if n('autresIndemnitesNonImposables') > 0:
        ind.append({
            'code': 'autres_ni',
            'libelle': (donnees.get('libelleAutresIndemnites') or '').strip() or 'Autres indemnités non imposables',
            'reference': '', 'baseLibelle': 'Montant',
            'base': arr2(n('autresIndemnitesNonImposables')), 'nombre': 1, 'unite': '',
            'montant': arr2(n('autresIndemnitesNonImposables')), 'imposable': 0,
            'etapes': ['Montant saisi — non imposable'],
        })
    ind_brut = arr2(sum(D(str(x['montant'])) for x in ind))
    ind_imposable = arr2(sum(D(str(x['imposable'])) for x in ind))

    # --- IV. CNSS et IPR ---
    nb_dep = min(int(_d(agent.get('personnesACharge'))), int(params['iprMaxDependants']))
    cnss_pct = D(str(params['cnssSalariePct']))
    imp_total = arr2(D(str(sal_imposable)) + D(str(ind_imposable)))
    cnss_total = arr2(D(str(imp_total)) * cnss_pct)
    cnss_sal = arr2(D(str(sal_imposable)) * cnss_pct)
    cnss_ind = arr2(D(str(cnss_total)) - D(str(cnss_sal)))
    base_ipr_total = max(D(0), D(str(imp_total)) - D(str(cnss_total)))
    base_ipr_sal = max(D(0), D(str(sal_imposable)) - D(str(cnss_sal)))
    ipr_total_calc = calculer_ipr(en_cdf(base_ipr_total), nb_dep, params)
    ipr_sal_calc = calculer_ipr(en_cdf(base_ipr_sal), nb_dep, params)
    ipr_total = arr2(depuis_cdf(D(str(ipr_total_calc['ipr']))))
    ipr_sal = min(ipr_total, arr2(depuis_cdf(D(str(ipr_sal_calc['ipr'])))))
    ipr_ind = arr2(max(0, ipr_total - ipr_sal))

    sal_net = arr2(D(str(sal_brut)) - D(str(cnss_sal)) - D(str(ipr_sal)))
    ind_net = arr2(D(str(ind_brut)) - D(str(cnss_ind)) - D(str(ipr_ind)))

    if n('avances') > 0:
        autres_retenues.append({'code': 'avances', 'libelle': 'Avances et prêts à rembourser',
                                'detail': 'Montant saisi', 'montant': arr2(n('avances'))})
    total_autres_retenues = arr2(sum(D(str(r['montant'])) for r in autres_retenues))

    # --- V. Récapitulatif ---
    sal_a_payer = 0 if deja_paye else sal_net
    net_a_payer = arr2(D(str(sal_a_payer)) + D(str(ind_net)) - D(str(total_autres_retenues)))
    total_brut = arr2((D(0) if deja_paye else D(str(sal_brut))) + D(str(ind_brut)))
    total_imposable = arr2((D(0) if deja_paye else D(str(sal_imposable))) + D(str(ind_imposable)))
    cnss_a_prelever = arr2((D(0) if deja_paye else D(str(cnss_sal))) + D(str(cnss_ind)))
    ipr_a_prelever = arr2((D(0) if deja_paye else D(str(ipr_sal))) + D(str(ipr_ind)))

    cp = params['chargesPatronales']
    charges = {
        'assiette': total_imposable,
        'cnss': arr2(D(str(total_imposable)) * D(str(cp['cnss']))),
        'onem': arr2(D(str(total_imposable)) * D(str(cp['onem']))),
        'inpp': arr2(D(str(total_imposable)) * D(str(cp['inpp']))),
        'taux': {'cnss': float(D(str(cp['cnss']))), 'onem': float(D(str(cp['onem']))),
                 'inpp': float(D(str(cp['inpp'])))},
        'note': ("Charges patronales : à verser par l'employeur, à ne jamais retenir sur l'agent "
                 "(ONEM 0,5 % depuis août 2025 ; INPP selon effectif : 3 % ≤50 agents, 2 % 51-300, 1 % >300)."),
    }
    charges['total'] = arr2(D(str(charges['cnss'])) + D(str(charges['onem'])) + D(str(charges['inpp'])))

    lignes = []
    if sal_lignes:
        lignes.append({
            'code': 'salaire',
            'libelle': f"Salaire du mois de paie de {per['libelle']}" + (' (déjà payé — pour mémoire)' if deja_paye else ''),
            'detail': (f'{fr(jours_prestes)} jour(s) × {fr(taux_journalier)} '
                       f'(brut mensuel {fr(brut_mensuel)} / {diviseur})') if jours_prestes > 0 else '',
            'montant': 0 if deja_paye else sal_brut, 'imposable': 0 if deja_paye else sal_imposable,
        })
    for l in ind:
        lignes.append({'code': l['code'], 'libelle': l['libelle'], 'detail': ' ; '.join(l['etapes']),
                       'montant': l['montant'], 'imposable': l['imposable']})
    retenues = []
    if cnss_a_prelever > 0:
        retenues.append({'code': 'cnss', 'libelle': f'CNSS part salariale ({pc(cnss_pct)} %)',
                         'detail': f'{lib(total_imposable)} × {pc(cnss_pct)} % — décret 18/041 du 24/11/2018',
                         'montant': cnss_a_prelever})
    if ipr_a_prelever > 0:
        retenues.append({
            'code': 'ipr', 'libelle': 'IPR (barème progressif)',
            'detail': (f'Base du mois {fr(base_ipr_total)} {devise} = {fr(en_cdf(base_ipr_total))} CDF — '
                       f"{nb_dep} personne(s) à charge, plafond {pc(params['iprPlafondPct'])} %"),
            'montant': ipr_a_prelever, 'tranches': ipr_total_calc['tranches'],
            'brutCDF': ipr_total_calc['brut'], 'reductionCDF': ipr_total_calc['reduction'],
            'iprCDF': ipr_total_calc['ipr'],
        })
    for r in autres_retenues:
        retenues.append({'code': r['code'], 'libelle': r['libelle'], 'detail': r['detail'], 'montant': r['montant']})
    total_retenues = arr2(sum(D(str(r['montant'])) for r in retenues))

    return {
        'version': 3,
        'typeRupture': type_rupture,
        'libelleRupture': TYPES_RUPTURE[type_rupture],
        'dateFin': str(donnees['dateFin'])[:10],
        'anciennete': {'annees': anciennete, 'jours': anc['totalJours'], 'detail': anc},
        'base': {'brutMensuel': arr2(brut_mensuel), 'tauxJournalier': arr2(taux_journalier),
                 'diviseur': diviseur, 'ratioExonere': arr2(ratio_exonere),
                 'logementExonere': arr2(logement_exonere), 'transportExonere': arr2(transport_exonere)},
        'remuneration': {
            'elements': elements, 'brutMensuel': arr2(brut_mensuel),
            'imposableMensuel': arr2(brut_mensuel - logement_exonere - transport_exonere),
            'exonereMensuel': arr2(logement_exonere + transport_exonere),
            'tauxJournalier': arr2(taux_journalier), 'diviseur': diviseur,
        },
        'salaireMois': {
            'mois': per['libelle'], 'debut': debut_salaire, 'fin': str(donnees['dateFin'])[:10],
            'periodeDebut': per['debut'], 'periodeFin': per['fin'], 'jourDebutMois': per['jourDebut'],
            'joursOuvrablesPeriode': jours_ouvrables_periode,
            'joursPrestes': jours_prestes, 'diviseur': diviseur, 'dejaPaye': deja_paye,
            'lignes': sal_lignes, 'brut': sal_brut, 'imposable': sal_imposable,
            'cnss': cnss_sal, 'tauxCnss': float(cnss_pct),
            'baseIPR': arr2(base_ipr_sal), 'baseIPRCDF': arr2(en_cdf(base_ipr_sal)),
            'ipr': ipr_sal, 'iprCDF': ipr_sal_calc['ipr'],
            'totalRetenues': arr2(D(str(cnss_sal)) + D(str(ipr_sal))), 'net': sal_net,
        },
        'indemnites': {
            'lignes': ind, 'brut': ind_brut, 'imposable': ind_imposable,
            'nonImposable': arr2(D(str(ind_brut)) - D(str(ind_imposable))),
            'cnss': cnss_ind, 'ipr': ipr_ind,
            'totalRetenues': arr2(D(str(cnss_ind)) + D(str(ipr_ind))), 'net': ind_net,
        },
        'ipr': {
            'nbDependants': nb_dep, 'tauxReduction': float(D(str(params['iprReductionParDependant']))),
            'plafondPct': float(D(str(params['iprPlafondPct']))), 'minimumCDF': params['iprMinimumCDF'],
            'imposableTotal': imp_total, 'cnssTotal': cnss_total,
            'baseTotale': arr2(base_ipr_total), 'baseTotaleCDF': arr2(en_cdf(base_ipr_total)),
            'tranches': ipr_total_calc['tranches'], 'brutCDF': ipr_total_calc['brut'],
            'reductionCDF': ipr_total_calc['reduction'], 'totalCDF': ipr_total_calc['ipr'],
            'total': ipr_total, 'surSalaire': ipr_sal, 'surIndemnites': ipr_ind,
        },
        'autresRetenues': autres_retenues, 'totalAutresRetenues': total_autres_retenues,
        'recap': {
            'salaireBrut': sal_brut, 'salaireRetenues': arr2(D(str(cnss_sal)) + D(str(ipr_sal))),
            'salaireNet': sal_net, 'salaireDejaPaye': deja_paye, 'salaireAPayer': sal_a_payer,
            'indemnitesBrut': ind_brut, 'indemnitesRetenues': arr2(D(str(cnss_ind)) + D(str(ipr_ind))),
            'indemnitesNet': ind_net, 'autresRetenues': total_autres_retenues, 'netAPayer': net_a_payer,
        },
        'netEnLettres': montant_en_lettres(net_a_payer, devise),
        'preavis': {'joursTheoriques': jp, 'joursPrestes': preavis_prestes,
                    'joursNonPrestes': preavis_restant, 'traitement': traitement,
                    'dateNotification': notification,
                    'joursIndemnises': preavis_restant if montant_preavis else 0},
        'conges': cong,
        'lignes': lignes, 'totalBrut': total_brut, 'totalImposable': total_imposable,
        'retenues': retenues, 'totalRetenues': total_retenues, 'netAPayer': net_a_payer,
        'devise': devise, 'tauxChangeCDF': 1 if devise == 'CDF' else float(taux_cdf),
        'chargesPatronales': charges,
    }
