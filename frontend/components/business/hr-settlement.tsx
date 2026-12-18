'use client';
/* Décomptes finals RH — calcul législation RDC et document identiques à
   l'application autonome « Décompte RH » (le serveur porte le même calcul). */
import { ScreenTitle } from './screen-presentation';
import { Fragment, useCallback, useState, type ReactNode } from 'react';
import { DataTable } from './data-table';
import { rhPath, type Employee, type EmployeeFile, type HrContract } from './hr-personnel';
import { ChooseEmployee } from './hr-simulation';
import { OperationForm, type Values } from './operation-form';
import type { FormField } from './resource-editor';
import { Dialog, ErrorNotice, ReportPreview, message, useResource, type Report, type ScreenProps } from './shared';

interface IprTranche { de: number; a: number | null; taux: number; assiette: number; impot: number }
interface SettlementLine { code: string; libelle: string; reference?: string; baseLibelle: string; base: number; nombre: number; unite: string; montant: number; imposable: number; etapes: string[] }
interface SalaryLine { code: string; libelle: string; baseMensuelle: number | null; jours: number | null; detail: string; montant: number; imposable: number; note: string }
export interface SettlementResult {
  version: number; typeRupture: string; libelleRupture: string; dateFin: string;
  anciennete: { annees: number; jours: number; detail: { annees: number; mois: number; jours: number } };
  remuneration: { elements: { libelle: string; note: string; mensuel: number; journalier: number; exonereMensuel: number; imposableMensuel: number }[]; brutMensuel: number; imposableMensuel: number; exonereMensuel: number; tauxJournalier: number; diviseur: number };
  salaireMois: { mois: string; debut: string; fin: string; periodeDebut: string; periodeFin: string; jourDebutMois: number; joursPrestes: number; diviseur: number; dejaPaye: boolean; lignes: SalaryLine[]; brut: number; imposable: number; cnss: number; tauxCnss: number; baseIPR: number; baseIPRCDF: number; ipr: number; iprCDF: number; net: number };
  indemnites: { lignes: SettlementLine[]; brut: number; imposable: number; cnss: number; ipr: number; net: number };
  ipr: { nbDependants: number; tauxReduction: number; plafondPct: number; minimumCDF: number; imposableTotal: number; cnssTotal: number; baseTotale: number; baseTotaleCDF: number; tranches: IprTranche[]; brutCDF: number; reductionCDF: number; totalCDF: number; total: number; surSalaire: number; surIndemnites: number };
  autresRetenues: { libelle: string; detail: string; montant: number }[]; totalAutresRetenues: number;
  recap: { salaireBrut: number; salaireRetenues: number; salaireNet: number; salaireDejaPaye: boolean; indemnitesBrut: number; indemnitesRetenues: number; indemnitesNet: number; autresRetenues: number; netAPayer: number };
  netEnLettres: string; preavis: { joursTheoriques: number; joursPrestes: number; joursNonPrestes: number; dateNotification: string };
  devise: string; tauxChangeCDF: number;
  chargesPatronales: { assiette: number; cnss: number; onem: number; inpp: number; taux: { cnss: number; onem: number; inpp: number }; total: number };
}
interface SettlementAgent { nom: string; matricule: string; fonction: string; categorie: string; typeContrat: string; dateEngagement: string; devise: string; personnesACharge?: number | string }
export interface Settlement { id: string; date_depart: string; motif: string; statut: string; created_at?: string; parametres: Record<string, unknown> & { agent?: SettlementAgent }; resultat: SettlementResult & { nom?: string; matricule?: string; reference_contrat?: string; annees_service?: number; indemnite_conges?: number; indemnite_preavis?: number; total_droits_bruts?: number; alertes?: string[] } }

const CATEGORIES: Record<string, string> = { classifie: 'Classifié (cat. 1-5)', maitrise: 'Agent de maîtrise', cadre: 'Cadre' };
const CONTRATS: Record<string, string> = { cdi: 'Contrat à durée indéterminée (CDI)', cdd: 'Contrat à durée déterminée (CDD)' };
const RUPTURES: [string, string][] = [['licenciement', 'Licenciement (motif valable)'], ['demission', 'Démission'], ['faute_lourde', 'Licenciement pour faute lourde'], ['fin_cdd', 'Fin de CDD (arrivée du terme)'], ['rupture_cdd_employeur', 'Rupture anticipée du CDD par l’employeur'], ['deces', 'Décès de l’agent'], ['retraite', 'Retraite'], ['essai', 'Résiliation pendant la période d’essai'], ['commun_accord', 'Rupture d’un commun accord']];
const fmt = (n: number | null | undefined) => Number(n || 0).toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nb = (n: number | null | undefined) => Number(n || 0).toLocaleString('fr-FR', { maximumFractionDigits: 2 });
const pct = (t: number) => Number((t || 0) * 100).toLocaleString('fr-FR', { maximumFractionDigits: 3 });
const fd = (d?: string) => d ? String(d).slice(0, 10).split('-').reverse().join('/') : '';

/* ---------- Document (gabarit de l'application Décompte RH) ---------- */
export function SettlementDocument({ doc, companyName, apercu }: { doc: { id?: string; created_at?: string; agent: SettlementAgent; resultat: SettlementResult }; companyName: string; apercu?: boolean }) {
  const r = doc.resultat, a = doc.agent, dev = r.devise;
  const sal = r.salaireMois, ind = r.indemnites, ipr = r.ipr, rec = r.recap, rem = r.remuneration, anc = r.anciennete.detail;
  const ayantsDroit = r.typeRupture === 'deces';
  const etabli = (doc.created_at ? new Date(doc.created_at) : new Date()).toLocaleDateString('fr-FR');
  const ROMAINS = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII'];
  let rang = 3;
  const nAutres = r.autresRetenues.length ? ROMAINS[rang++] : null;
  const nIPR = ipr.tranches.length ? ROMAINS[rang++] : null;
  const nRecap = ROMAINS[rang++];
  const L = ({ l, v }: { l: string; v?: ReactNode }) => <div><span>{l}</span><span>{v || '—'}</span></div>;
  return <div className="document decompte-final">
    <div className="entete">
      <div className="societe"><div><strong>{companyName}</strong></div></div>
      <div className="titre-bloc"><div className="titre">DÉCOMPTE FINAL</div><div className="periode">{r.libelleRupture}</div>
        <div className="petit">{apercu ? `Aperçu — simulation du ${etabli}` : `N° ${(doc.id || '').slice(0, 8).toUpperCase()} — établi le ${etabli}`}</div></div>
    </div>
    <div className="bloc">
      <h2 className="section">Identification de l’agent</h2>
      <div className="identite">
        <L l="Nom de l’agent" v={<strong>{a.nom}</strong>} /><L l="Matricule" v={a.matricule} />
        <L l="Fonction" v={a.fonction} /><L l="Catégorie professionnelle" v={CATEGORIES[a.categorie] || a.categorie} />
        <L l="Type de contrat" v={CONTRATS[a.typeContrat] || a.typeContrat} /><L l="Motif de fin de contrat" v={r.libelleRupture} />
        <L l="Date d’engagement" v={fd(a.dateEngagement)} /><L l="Dernier jour de travail" v={fd(r.dateFin)} />
        {r.preavis.dateNotification ? <L l="Date de notification" v={fd(r.preavis.dateNotification)} /> : null}
        {r.preavis.joursTheoriques ? <L l="Préavis" v={`${r.preavis.joursTheoriques} j.o. dus — ${nb(r.preavis.joursPrestes)} presté(s)`} /> : null}
        <L l="Ancienneté" v={`${anc.annees} an(s), ${anc.mois} mois, ${anc.jours} jour(s)`} />
        <L l="Années entières retenues" v={`${r.anciennete.annees} (${r.anciennete.jours} jours calendaires)`} />
        <L l="Personnes à charge (IPR)" v={String(ipr.nbDependants)} />
        <L l="Devise de paie" v={dev + (dev !== 'CDF' ? ` — 1 ${dev} = ${fmt(r.tauxChangeCDF)} CDF` : '')} />
      </div>
    </div>
    <div className="bloc">
      <h2 className="section">I. Rémunération mensuelle de référence</h2>
      <table><thead><tr><th style={{ width: '40%' }}>Élément</th><th className="num">Mensuel ({dev})</th><th className="num">Par jour (÷ {rem.diviseur})</th><th className="num">Exonéré</th><th className="num">Imposable</th></tr></thead>
        <tbody>
          {rem.elements.map((x, i) => <tr key={i}><td>{x.libelle}{x.note && <span className="detail-calcul">{x.note}</span>}</td><td className="num">{fmt(x.mensuel)}</td><td className="num">{fmt(x.journalier)}</td><td className="num">{x.exonereMensuel ? fmt(x.exonereMensuel) : '—'}</td><td className="num">{fmt(x.imposableMensuel)}</td></tr>)}
          <tr className="ligne-total"><td>RÉMUNÉRATION BRUTE MENSUELLE</td><td className="num">{fmt(rem.brutMensuel)}</td><td className="num">{fmt(rem.tauxJournalier)}</td><td className="num">{rem.exonereMensuel ? fmt(rem.exonereMensuel) : '—'}</td><td className="num">{fmt(rem.imposableMensuel)}</td></tr>
        </tbody></table>
      <p className="note-section">Taux journalier = rémunération brute mensuelle ÷ {rem.diviseur} jours ouvrables = <strong>{fmt(rem.tauxJournalier)} {dev}</strong>. Il sert au salaire des jours prestés, au préavis et aux congés (rémunération et avantages, art. 63 et 142).</p>
    </div>
    <div className="bloc">
      <h2 className="section">II. Salaire de la dernière période de paie — {sal.mois}{sal.lignes.length ? <span className={`statut ${sal.dejaPaye ? 'paye' : 'apayer'}`}>{sal.dejaPaye ? 'DÉJÀ PAYÉ' : 'À PAYER'}</span> : null}</h2>
      {sal.jourDebutMois > 1 && <p className="note-section">Dans l’entreprise, le mois de paie va du {sal.jourDebutMois} au {sal.jourDebutMois - 1} du mois suivant : le mois de paie de {sal.mois} couvre la période du {fd(sal.periodeDebut)} au {fd(sal.periodeFin)}. Les périodes antérieures ont été réglées avec les paies mensuelles.</p>}
      {sal.lignes.length ? <><p className="note-section">Du {fd(sal.debut)} au {fd(sal.fin)} : <strong>{nb(sal.joursPrestes)} jour(s) presté(s)</strong> sur {sal.diviseur} jours ouvrables{r.preavis.joursPrestes ? ', jours de préavis prestés compris' : ''}. {sal.dejaPaye ? 'Ce salaire a déjà été réglé : il est détaillé pour mémoire et n’entre pas dans le net à payer, mais il compte dans la base de l’IPR du mois.' : 'Ce salaire n’a pas encore été réglé : il est payé avec le présent décompte.'}</p>
        <table><thead><tr><th style={{ width: '40%' }}>Désignation</th><th className="num">Base mensuelle</th><th className="num">Jours</th><th className="num">Montant ({dev})</th><th className="num">Dont imposable</th></tr></thead>
          <tbody>
            {sal.lignes.map((l, i) => <tr key={i}><td>{l.libelle}<span className="detail-calcul">{l.detail}{l.note ? ' — ' + l.note : ''}</span></td><td className="num">{l.baseMensuelle == null ? '—' : fmt(l.baseMensuelle)}</td><td className="num">{l.jours == null ? '—' : `${nb(l.jours)} / ${sal.diviseur}`}</td><td className="num">{fmt(l.montant)}</td><td className="num">{fmt(l.imposable)}</td></tr>)}
            <tr className="ligne-total"><td colSpan={3}>SALAIRE BRUT DU MOIS</td><td className="num">{fmt(sal.brut)}</td><td className="num">{fmt(sal.imposable)}</td></tr>
            <tr><td colSpan={3}>CNSS part salariale<span className="detail-calcul">{fmt(sal.imposable)} × {pct(sal.tauxCnss)} %</span></td><td className="num">− {fmt(sal.cnss)}</td><td /></tr>
            <tr><td colSpan={3}>IPR sur le salaire du mois<span className="detail-calcul">Base {fmt(sal.baseIPR)} {dev}{dev !== 'CDF' ? ` = ${fmt(sal.baseIPRCDF)} CDF` : ''} — barème progressif, {ipr.nbDependants} personne(s) à charge{dev !== 'CDF' ? ` — ${fmt(sal.iprCDF)} CDF` : ''}</span></td><td className="num">− {fmt(sal.ipr)}</td><td /></tr>
            <tr className="ligne-sous-net"><td colSpan={3}>SALAIRE NET DU MOIS {sal.dejaPaye ? '— déjà payé, repris pour mémoire' : '— à payer avec le décompte'}</td><td className="num">{fmt(sal.net)}</td><td /></tr>
          </tbody></table></> : <p className="aucun">Aucun salaire à régler dans ce décompte pour le mois de paie de {sal.mois}.</p>}
    </div>
    <div className="bloc">
      <h2 className="section">III. Indemnités de fin de contrat</h2>
      {ind.lignes.length ? <table><thead><tr><th style={{ width: '46%' }}>Désignation et calcul</th><th className="num">Base</th><th className="num">Nombre</th><th className="num">Montant ({dev})</th><th className="num">Dont imposable</th></tr></thead>
        <tbody>
          {ind.lignes.map((l, i) => <tr key={i}><td>{l.libelle}{l.reference && <span className="detail-calcul">{l.reference}</span>}{l.etapes.map((x, j) => <span key={j} className="detail-calcul">• {x}</span>)}</td><td className="num">{fmt(l.base)}<span className="detail-calcul">{l.baseLibelle}</span></td><td className="num">{l.nombre || l.montant ? `${nb(l.nombre)} ${l.unite}` : '—'}</td><td className="num">{fmt(l.montant)}</td><td className="num">{l.imposable ? fmt(l.imposable) : (l.montant ? <span className="exo">exonéré</span> : '—')}</td></tr>)}
          <tr className="ligne-total"><td colSpan={3}>TOTAL DES INDEMNITÉS</td><td className="num">{fmt(ind.brut)}</td><td className="num">{fmt(ind.imposable)}</td></tr>
          <tr><td colSpan={3}>CNSS part salariale sur les indemnités imposables<span className="detail-calcul">{fmt(ind.imposable)} × {pct(sal.tauxCnss)} %</span></td><td className="num">− {fmt(ind.cnss)}</td><td /></tr>
          <tr><td colSpan={3}>IPR complémentaire sur les indemnités<span className="detail-calcul">IPR sur l’ensemble du mois {fmt(ipr.total)} − IPR sur le salaire seul {fmt(ipr.surSalaire)}{nIPR ? ` (détail en section ${nIPR})` : ''}</span></td><td className="num">− {fmt(ind.ipr)}</td><td /></tr>
          <tr className="ligne-sous-net"><td colSpan={3}>NET DES INDEMNITÉS</td><td className="num">{fmt(ind.net)}</td><td /></tr>
        </tbody></table> : <p className="aucun">Aucune indemnité de fin de contrat n’est due pour ce type de rupture.</p>}
    </div>
    {r.autresRetenues.length ? <div className="bloc">
      <h2 className="section">{nAutres}. Autres retenues</h2>
      <table><thead><tr><th style={{ width: '74%' }}>Désignation</th><th className="num">Montant ({dev})</th></tr></thead>
        <tbody>
          {r.autresRetenues.map((x, i) => <tr key={i}><td>{x.libelle}<span className="detail-calcul">{x.detail}</span></td><td className="num">− {fmt(x.montant)}</td></tr>)}
          <tr className="ligne-total"><td>TOTAL DES AUTRES RETENUES</td><td className="num">− {fmt(r.totalAutresRetenues)}</td></tr>
        </tbody></table>
    </div> : null}
    {ipr.tranches.length ? <div className="bloc">
      <h2 className="section">{nIPR}. Détail du calcul de l’IPR du mois</h2>
      <div className="identite compact">
        <L l="Revenus imposables du mois (salaire + indemnités)" v={`${fmt(ipr.imposableTotal)} ${dev}`} />
        <L l={`CNSS part salariale (${pct(sal.tauxCnss)} %)`} v={`− ${fmt(ipr.cnssTotal)} ${dev}`} />
        <L l="Base imposable à l’IPR" v={`${fmt(ipr.baseTotale)} ${dev}`} />
        <L l="Base convertie en francs congolais" v={dev === 'CDF' ? '—' : `${fmt(ipr.baseTotaleCDF)} CDF (1 ${dev} = ${fmt(r.tauxChangeCDF)} CDF)`} />
      </div>
      <table><thead><tr><th>Tranche mensuelle (CDF)</th><th className="num">Taux</th><th className="num">Assiette (CDF)</th><th className="num">Impôt (CDF)</th></tr></thead>
        <tbody>
          {ipr.tranches.map((t, i) => <tr key={i}><td>De {fmt(t.de)} à {t.a == null ? 'plus' : fmt(t.a)}</td><td className="num">{pct(t.taux)} %</td><td className="num">{fmt(t.assiette)}</td><td className="num">{fmt(t.impot)}</td></tr>)}
          <tr><td colSpan={3}>Impôt selon le barème</td><td className="num">{fmt(ipr.brutCDF)}</td></tr>
          <tr><td colSpan={3}>Réduction pour charges de famille : {ipr.nbDependants} personne(s) × {pct(ipr.tauxReduction)} %</td><td className="num">− {fmt(ipr.reductionCDF)}</td></tr>
          <tr className="ligne-total"><td colSpan={3}>IPR DU MOIS (plafond {pct(ipr.plafondPct)} % de la base, minimum {fmt(ipr.minimumCDF)} CDF)</td><td className="num">{fmt(ipr.totalCDF)} CDF</td></tr>
        </tbody></table>
      <div className="identite compact">
        <L l="IPR total du mois" v={`${fmt(ipr.total)} ${dev}`} />
        <L l={`dont IPR sur le salaire du mois${sal.dejaPaye ? ' (déjà retenu)' : ''}`} v={`${fmt(ipr.surSalaire)} ${dev}`} />
        <L l="dont IPR complémentaire sur les indemnités" v={`${fmt(ipr.surIndemnites)} ${dev}`} />
      </div>
    </div> : null}
    <div className="bloc insecable">
      <h2 className="section">{nRecap}. Récapitulatif</h2>
      <table className="recap"><thead><tr><th style={{ width: '46%' }}>Rubrique</th><th className="num">Brut</th><th className="num">CNSS + IPR</th><th className="num">Net ({dev})</th></tr></thead>
        <tbody>
          <tr><td>Salaire du mois de paie de {sal.mois}{rec.salaireDejaPaye && sal.lignes.length ? <span className="detail-calcul">déjà payé — non repris dans le net à payer</span> : null}</td><td className="num">{fmt(rec.salaireBrut)}</td><td className="num">− {fmt(rec.salaireRetenues)}</td><td className="num">{rec.salaireDejaPaye && sal.lignes.length ? <Fragment><span className="barre">{fmt(rec.salaireNet)}</span> 0,00</Fragment> : fmt(rec.salaireNet)}</td></tr>
          <tr><td>Indemnités de fin de contrat</td><td className="num">{fmt(rec.indemnitesBrut)}</td><td className="num">− {fmt(rec.indemnitesRetenues)}</td><td className="num">{fmt(rec.indemnitesNet)}</td></tr>
          {r.autresRetenues.length ? <tr><td>Autres retenues (avances, préavis dû)</td><td className="num" /><td className="num" /><td className="num">− {fmt(rec.autresRetenues)}</td></tr> : null}
          <tr className="ligne-net"><td colSpan={3}>NET À PAYER{ayantsDroit ? ' AUX AYANTS DROIT' : ''}</td><td className="num">{fmt(rec.netAPayer)} {dev}</td></tr>
        </tbody></table>
      <p className="en-lettres">Arrêté le présent décompte à la somme de : <strong>{r.netEnLettres}</strong>.</p>
      {rec.netAPayer < 0 && <p className="note-section" style={{ color: '#b33' }}>Le solde est négatif : les retenues dépassent les sommes dues, le reliquat reste dû par l’agent.</p>}
    </div>
    <div className="bloc insecable">
      <table className="charges"><thead><tr><th style={{ width: '46%' }}>Charges patronales (à la charge de l’employeur)</th><th className="num">Assiette</th><th className="num">Taux</th><th className="num">Montant ({dev})</th></tr></thead>
        <tbody>
          <tr><td>CNSS employeur</td><td className="num">{fmt(r.chargesPatronales.assiette)}</td><td className="num">{pct(r.chargesPatronales.taux.cnss)} %</td><td className="num">{fmt(r.chargesPatronales.cnss)}</td></tr>
          <tr><td>ONEM</td><td className="num">{fmt(r.chargesPatronales.assiette)}</td><td className="num">{pct(r.chargesPatronales.taux.onem)} %</td><td className="num">{fmt(r.chargesPatronales.onem)}</td></tr>
          <tr><td>INPP</td><td className="num">{fmt(r.chargesPatronales.assiette)}</td><td className="num">{pct(r.chargesPatronales.taux.inpp)} %</td><td className="num">{fmt(r.chargesPatronales.inpp)}</td></tr>
          <tr className="ligne-total"><td colSpan={3}>Total des charges patronales</td><td className="num">{fmt(r.chargesPatronales.total)}</td></tr>
        </tbody></table>
    </div>
    <div className="bloc insecable">
      <div className="signatures">
        <div>L’agent{ayantsDroit ? ' (ayants droit)' : ''}<div className="trait">Signature précédée de « Lu et approuvé »</div></div>
        <div>Pour l’employeur<div className="trait">Nom, fonction et signature</div></div>
      </div>
      <div className="mention">
        Le décompte final est payable dans les deux jours ouvrables suivant la fin du contrat (art. 100 du Code du travail).
        La quittance pour solde de tout compte n’implique aucune renonciation aux droits de l’agent (art. 77 et 104).
        Références : loi 015/2002 modifiée par la loi 16/010 (Code du travail), arrêté 12/CAB.MIN/TPS/117/2005 (préavis),
        décret 18/041 (CNSS), ordonnance-loi 69/009 modifiée (IPR) ; indemnités de transport et de logement (≤ 30 % du brut) et dommages-intérêts non imposables.
      </div>
    </div>
  </div>;
}

function DocumentDialog({ doc, companyName, apercu, onClose, footer, ...props }: ScreenProps & { doc: { id?: string; created_at?: string; agent: SettlementAgent; resultat: SettlementResult }; companyName: string; apercu?: boolean; onClose: () => void; footer?: ReactNode }) {
  return <Dialog bridge={props.bridge} title={apercu ? 'Aperçu du décompte final — simulation' : 'Décompte final'} onClose={onClose} footer={close => <><button type="button" className="btn" onClick={close}>Fermer</button><button type="button" className="btn" onClick={() => window.print()}><i className="ti ti-printer" aria-hidden="true" /> Imprimer / PDF</button>{footer}</>}>
    <article className="business-print"><SettlementDocument doc={doc} companyName={companyName} apercu={apercu} /></article>
  </Dialog>;
}

/* ---------- Formulaire ---------- */
function FinalSettlementEditor({ employee, onClose, onSaved, ...props }: ScreenProps & { employee: Employee; onClose: () => void; onSaved: () => void }) {
  const load = useCallback(() => props.bridge.api<EmployeeFile>(rhPath(`agents/${employee.id}/dossier`, props.state.companyId)), [props.bridge, props.state.companyId, employee.id]), result = useResource(load);
  const [preview, setPreview] = useState<{ body: Record<string, unknown>; agent: SettlementAgent; resultat: SettlementResult } | null>(null);
  const [saving, setSaving] = useState(false), [error, setError] = useState('');
  if (!result.data || result.busy || result.error) return <Dialog bridge={props.bridge} title="Contrats de l’agent" onClose={onClose}><ErrorNotice error={result.error} />{result.busy ? <p>Lecture…</p> : <button className="btn" onClick={result.refresh}>Réessayer</button>}</Dialog>;
  const contrats = result.data.contrats;
  const compo = (c?: HrContract): Values => { const p = c?.remuneration?.parametres || {}; return { salaireBase: String(p.brut_base ?? c?.salaire ?? ''), primes: String(p.primes ?? '0'), indemniteLogement: String(p.logement ?? '0'), indemniteTransport: String(p.transport ?? '0'), autresAvantages: '0' }; };
  const fields: FormField[] = [
    { key: 'contrat_id', label: 'Contrat concerné', required: true, options: [['', 'Choisir'], ...contrats.map(c => [c.id, `${c.reference} · ${c.type_contrat} · ${c.devise}`] as [string, string])] },
    { key: 'categorie', label: 'Catégorie professionnelle (préavis)', required: true, options: [['classifie', 'Classifié (cat. 1-5)'], ['maitrise', 'Agent de maîtrise'], ['cadre', 'Cadre / direction']] },
    { key: 'personnesACharge', label: 'Personnes à charge (IPR, max 9)', type: 'number', min: 0, max: 9 },
    { key: 'salaireBase', label: 'Salaire de base mensuel', type: 'number', min: 0, required: true },
    { key: 'primes', label: 'Primes et accessoires mensuels', type: 'number', min: 0 },
    { key: 'indemniteLogement', label: 'Indemnité de logement mensuelle', type: 'number', min: 0 },
    { key: 'indemniteTransport', label: 'Indemnité de transport mensuelle', type: 'number', min: 0 },
    { key: 'autresAvantages', label: 'Autres avantages mensuels', type: 'number', min: 0 },
    { key: 'typeRupture', label: 'Type de rupture', required: true, options: [['', 'Choisir'], ...RUPTURES] },
    { key: 'dateFin', label: 'Dernier jour de travail', type: 'date', required: true },
    { key: 'dateNotification', label: 'Date de notification du préavis' , type: 'date' },
    { key: 'tauxChangeCDF', label: 'Taux : CDF pour 1 unité de la devise de paie', type: 'number', min: 0, required: true },
    { key: 'salaireMoisDejaPaye', label: 'Salaire du dernier mois de paie', options: [['non', 'À payer avec le décompte'], ['oui', 'Déjà payé (repris pour mémoire)']] },
    { key: 'joursPrestesMois', label: 'Jours prestés du mois (vide = jours ouvrables de la période)', type: 'number', min: 0, max: 31 },
    { key: 'primeMois', label: 'Prime / gain exceptionnel du mois', type: 'number', min: 0 },
    { key: 'libellePrimeMois', label: 'Libellé de cette prime' },
    { key: 'joursPreavisPrestes', label: 'Jours de préavis prestés (vide = depuis la notification)', type: 'number', min: 0 },
    { key: 'preavisNonPreste', label: 'Jours de préavis non prestés', options: [['', 'Selon le type de rupture (payés ; dispense si démission)'], ['paye', 'Payés à l’agent (indemnité compensatoire)'], ['dispense', 'Dispense : ni payés ni retenus'], ['retenu', 'Dus par l’agent (retenus du décompte)']] },
    { key: 'dateDebutPeriodeConge', label: 'Début de la période de congés non soldée (vide = engagement)', type: 'date' },
    { key: 'joursCongesDejaPris', label: 'Jours de congés déjà pris sur la période', type: 'number', min: 0 },
    { key: 'joursCongesManuel', label: 'Jours de congés à indemniser (vide = calcul automatique)', type: 'number', min: 0 },
    { key: 'indemniteSortie', label: 'Indemnité de sortie', options: [['', 'Selon le type de rupture (usage de l’entreprise)'], ['oui', 'Appliquer'], ['non', 'Ne pas appliquer']] },
    { key: 'gratificationMois', label: 'Gratification : mois de salaire (prorata annuel)', type: 'number', min: 0 },
    { key: 'dommagesInterets', label: 'Dommages-intérêts (montant, non imposable)', type: 'number', min: 0 },
    { key: 'moisRestantsCDD', label: 'CDD rompu : mois restants jusqu’au terme', type: 'number', min: 0 },
    { key: 'fraisFuneraires', label: 'Frais funéraires (décès)', type: 'number', min: 0 },
    { key: 'autresIndemnitesNonImposables', label: 'Autres indemnités non imposables', type: 'number', min: 0 },
    { key: 'libelleAutresIndemnites', label: 'Libellé de ces indemnités' },
    { key: 'avances', label: 'Avances et prêts à rembourser (retenue)', type: 'number', min: 0 },
  ];
  const initial: Values = { contrat_id: contrats.length === 1 ? contrats[0].id : '', categorie: 'classifie', personnesACharge: '0', ...compo(contrats.length === 1 ? contrats[0] : undefined), typeRupture: '', dateFin: '', dateNotification: '', tauxChangeCDF: '', salaireMoisDejaPaye: 'non', joursPrestesMois: '', primeMois: '', libellePrimeMois: '', joursPreavisPrestes: '', preavisNonPreste: '', dateDebutPeriodeConge: '', joursCongesDejaPris: '0', joursCongesManuel: '', indemniteSortie: '', gratificationMois: '', dommagesInterets: '', moisRestantsCDD: '', fraisFuneraires: '', autresIndemnitesNonImposables: '', libelleAutresIndemnites: '', avances: '' };
  const corps = (v: Values) => {
    const donnees: Record<string, unknown> = { typeRupture: v.typeRupture, dateFin: v.dateFin, salaireMoisDejaPaye: v.salaireMoisDejaPaye === 'oui' };
    for (const k of ['dateNotification', 'tauxChangeCDF', 'joursPrestesMois', 'primeMois', 'libellePrimeMois', 'joursPreavisPrestes', 'preavisNonPreste', 'dateDebutPeriodeConge', 'joursCongesDejaPris', 'joursCongesManuel', 'indemniteSortie', 'gratificationMois', 'dommagesInterets', 'moisRestantsCDD', 'fraisFuneraires', 'autresIndemnitesNonImposables', 'libelleAutresIndemnites', 'avances']) if (v[k] !== '' && v[k] != null) donnees[k] = v[k];
    return { societe_id: props.state.companyId, agent_id: employee.id, contrat_id: v.contrat_id, agent: { categorie: v.categorie, personnesACharge: v.personnesACharge || 0, salaireBase: v.salaireBase || 0, primes: v.primes || 0, indemniteLogement: v.indemniteLogement || 0, indemniteTransport: v.indemniteTransport || 0, autresAvantages: v.autresAvantages || 0 }, donnees };
  };
  if (preview) return <DocumentDialog {...props} doc={{ agent: preview.agent, resultat: preview.resultat }} companyName={props.state.companies.find(c => c.id === props.state.companyId)?.nom || ''} apercu onClose={() => setPreview(null)}
    footer={<><ErrorNotice error={error} /><button type="button" className="btn" disabled={saving} onClick={() => setPreview(null)}>Ajuster la saisie</button><button type="button" className="btn btn-primary" disabled={saving} onClick={async () => { setSaving(true); setError(''); try { await props.bridge.api(rhPath('decomptes', props.state.companyId), { method: 'POST', body: preview.body }); onSaved(); } catch (e) { setError(message(e)); } finally { setSaving(false); } }}>{saving ? 'Enregistrement…' : 'Enregistrer le décompte'}</button></>} />;
  return <OperationForm bridge={props.bridge} title={`Décompte final · ${employee.nom}`} onClose={onClose} initial={initial} fields={fields}
    note={contrats.length ? 'Vérifiez chaque rubrique sur l’aperçu : préavis, congés, indemnité de sortie, CNSS et IPR sont calculés selon la législation (Code du travail, CCIN, décret CNSS, barème IPR). Les champs laissés vides suivent les automatismes (jours ouvrables, préavis depuis la notification, congés acquis).' : 'Enregistrez d’abord le contrat de cet agent.'}
    onChange={(v, key, value) => { const next = { ...v, [key]: value }; if (key === 'contrat_id') { const c = contrats.find(x => x.id === value); return { ...next, ...compo(c) }; } return next; }}
    submitLabel="Simuler le décompte" save={async v => { const body = corps(v); const rep = await props.bridge.api<{ agent: SettlementAgent; resultat: SettlementResult }>(rhPath('decomptes/simuler', props.state.companyId), { method: 'POST', body }); setPreview({ body, agent: rep.agent, resultat: rep.resultat }); }} />;
}

/* ---------- Écran ---------- */
export function HrFinalSettlements(props: ScreenProps) {
  const load = useCallback(() => props.bridge.api<Settlement[]>(rhPath('decomptes', props.state.companyId)), [props.bridge, props.state.companyId]), result = useResource(load);
  const [creating, setCreating] = useState(false), [employee, setEmployee] = useState<Employee | null>(null), [doc, setDoc] = useState<Settlement | null>(null), [report, setReport] = useState<Report | null>(null), [success, setSuccess] = useState('');
  const companyName = props.state.companies.find(c => c.id === props.state.companyId)?.nom || '';
  const libelleMotif = (m: string) => RUPTURES.find(r => r[0] === m)?.[1] || m;
  return <><div className="audit-head"><ScreenTitle>Décomptes finals</ScreenTitle><button className="btn btn-primary" onClick={() => setCreating(true)}>Préparer un décompte</button></div>
    <p className="banner">Calcul complet selon la législation sociale (préavis, congés, indemnité de sortie, CNSS, IPR), simulé puis figé : modifier l’agent ou les paramètres ensuite ne change pas les décomptes établis. Le paiement suit le circuit de décaissement habituel.</p>
    <ErrorNotice error={result.error} />{success && <p role="status">{success}</p>}{result.busy && <p>Lecture des décomptes…</p>}
    {result.data && !result.busy && !result.error && <DataTable {...props} title="Décomptes établis" subtitle="Société active · documents figés" columns={['Agent', 'Départ', 'Motif', 'Net à payer', 'Devise', 'Statut']}
      rows={result.data.map(d => [d.resultat.version === 3 ? d.parametres.agent?.nom || '' : String(d.resultat.nom || ''), d.date_depart, libelleMotif(d.motif), d.resultat.version === 3 ? d.resultat.recap.netAPayer : Number(d.resultat.total_droits_bruts || 0), d.resultat.devise, d.resultat.version === 3 ? 'Établi' : 'Préparation (ancien format)'])}
      actions={(_, i) => { const d = result.data![i]; return d.resultat.version === 3 ? <button className="btn" onClick={() => setDoc(d)}>Document</button> : <button className="btn" onClick={() => setReport(ancienReport(d))}>Détail</button>; }} />}
    {creating && !employee && <ChooseEmployee {...props} title="Choisir l’agent concerné par le départ" onClose={() => setCreating(false)} onSelected={setEmployee} />}
    {creating && employee && <FinalSettlementEditor {...props} employee={employee} onClose={() => { setCreating(false); setEmployee(null); }} onSaved={() => { setCreating(false); setEmployee(null); setSuccess('Décompte enregistré et figé. Ouvrez « Document » pour l’imprimer.'); result.refresh(); }} />}
    {doc && doc.parametres.agent && <DocumentDialog {...props} doc={{ id: doc.id, created_at: doc.created_at, agent: doc.parametres.agent, resultat: doc.resultat }} companyName={companyName} onClose={() => setDoc(null)} />}
    {report && <ReportPreview {...props} report={report} onClose={() => setReport(null)} />}</>;
}

function ancienReport(d: Settlement): Report {
  const p = d.parametres as Record<string, string | number>, r = d.resultat;
  return { title: `Préparation du décompte final · ${r.nom}`, subtitle: `${r.matricule} · Contrat ${r.reference_contrat} · ${d.date_depart} · ${d.motif}`, columns: ['Élément', 'Détail'], rows: [['Années de service', r.annees_service ?? ''], ['Rémunération brute de référence', `${r.devise} ${p.remuneration_reference ?? ''}`], ['Indemnité de congés', `${r.indemnite_conges ?? ''} ${r.devise}`], ['Indemnité de préavis', `${r.indemnite_preavis ?? ''} ${r.devise}`], ['TOTAL DROITS BRUTS', `${r.total_droits_bruts ?? ''} ${r.devise}`], ...(r.alertes || []).map(a => ['À contrôler', a] as [string, string])], note: 'Ancien format de préparation — les nouveaux décomptes utilisent le document complet.' };
}
