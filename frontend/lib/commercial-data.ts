export type CommercialRow = Record<string, string>;
// L’API conserve la remise effective, qui inclut déjà la remise globale.
export function lineDiscountForEdit(effective: number, global: number) {
  if (global >= 100) return 0;
  return Math.max(0, Math.min(100, Math.round((1 - (1 - effective / 100) / (1 - global / 100)) * 100000000) / 1000000));
}
export function commercialNumber(value: string | number, name: string, max = Infinity) {
  if (String(value).trim() === '' || !Number.isFinite(Number(value)) || Number(value) < 0 || Number(value) > max) throw new Error(`${name} : valeur invalide.`);
  return Number(value);
}
export function commercialLines(rows: CommercialRow[], discount = false) {
  if (!rows.length) throw new Error('Ajoutez au moins une ligne.');
  return rows.map((r, i) => {
    const qte = commercialNumber(r.qte, `Quantité, ligne ${i + 1}`);
    if (!qte || !r.designation.trim()) throw new Error(`Complétez la désignation et la quantité de la ligne ${i + 1}.`);
    if (r.article_id && (r.compte || '').trim()) throw new Error(`Ligne ${i + 1} : le compte ne se choisit que sur une ligne libre — l’article porte déjà ses comptes.`);
    return { article_id: r.article_id || null, designation: r.designation.trim(), qte, prix_unitaire: commercialNumber(r.prix_unitaire, 'Prix unitaire'), taux_tva: commercialNumber(r.taux_tva, 'TVA', 100), ...(!r.article_id && (r.compte || '').trim() ? { compte: r.compte.trim() } : {}), ...(discount ? { remise_pct: commercialNumber(r.remise_pct || '0', 'Remise', 100) } : {}) };
  });
}
// ── Règles de prix datées (tranches, lieux, clients) ────────────────
// Miroir de la résolution serveur (apps/commercial/tarifs.py) pour
// l'affichage en direct ; le serveur reste l'autorité à l'enregistrement.
export interface TarifRegle { id: string; article_id: string; article?: string | null; designation?: string | null; date_effet: string; tiers_id: string | null; tiers?: string | null; chantier: string | null; lieu: string | null; qte_min: number; qte_max: number | null; devise: string; prix: number; prix_ttc: boolean; note?: string | null; actif: boolean }
export interface TarifContexte { tiersId?: string | null; lieu?: string | null; chantier?: string | null; quand?: string; tauxCdf?: number | null; tauxTva?: number; assujetti?: boolean }
export interface TarifResolu { prix: number; source: 'chantier' | 'client' | 'lieu' | 'grille'; libelle: string; regle: TarifRegle; tauxManquant?: boolean }
function enVigueur(regles: TarifRegle[], quand: string) {
  const valides = regles.filter(r => r.date_effet.slice(0, 19) <= quand);
  if (!valides.length) return [];
  const top = valides.reduce((m, r) => (r.date_effet > m ? r.date_effet : m), valides[0].date_effet);
  return valides.filter(r => r.date_effet === top);
}
function tranche(regles: TarifRegle[], qte: number) {
  return [...regles].sort((a, b) => a.qte_min - b.qte_min).find(r => r.qte_min <= qte && (r.qte_max == null || qte <= r.qte_max)) || null;
}
export function resolveTarif(regles: TarifRegle[], articleId: string, qte: number, ctx: TarifContexte = {}): TarifResolu | null {
  const quand = (ctx.quand ? `${ctx.quand}T23:59:59` : new Date().toISOString().slice(0, 19));
  const donnees = regles.filter(r => r.actif && r.article_id === articleId);
  if (!donnees.length) return null;
  const lieu = (ctx.lieu || '').trim().toLowerCase(), chantier = (ctx.chantier || '').trim().toLowerCase();
  const duClient = ctx.tiersId ? donnees.filter(r => r.tiers_id === ctx.tiersId) : [];
  const groupes: [TarifResolu['source'], TarifRegle[]][] = [
    ...(chantier ? [['chantier', duClient.filter(r => (r.chantier || '').trim().toLowerCase() === chantier)] as [TarifResolu['source'], TarifRegle[]]] : []),
    ['client', duClient.filter(r => !(r.chantier || '').trim())],
    ...(lieu ? [['lieu', donnees.filter(r => !r.tiers_id && (r.lieu || '').trim().toLowerCase() === lieu)] as [TarifResolu['source'], TarifRegle[]]] : []),
    ['grille', donnees.filter(r => !r.tiers_id && !(r.lieu || '').trim())],
  ];
  for (const [source, groupe] of groupes) {
    const r = tranche(enVigueur(groupe, quand), qte);
    if (!r) continue;
    let prix = r.prix, tauxManquant = false;
    if (r.devise !== 'USD') {
      if (ctx.tauxCdf) prix = prix / ctx.tauxCdf; else tauxManquant = true;
    }
    if (r.prix_ttc) {
      const tva = ctx.assujetti === false ? 0 : (ctx.tauxTva || 0);
      if (tva) prix = prix / (1 + tva / 100);
    }
    const fin = r.qte_max == null ? '+' : `–${r.qte_max}`;
    const portee = source === 'grille' ? `Grille · tranche ${r.qte_min}${fin}` : source === 'lieu' ? `Prix du lieu « ${r.lieu} »` : source === 'chantier' ? `Prix du chantier ${r.chantier}` : 'Prix client négocié';
    return { prix: Math.round(prix * 100) / 100, source, libelle: `${portee} · depuis le ${r.date_effet.slice(0, 10)}`, regle: r, ...(tauxManquant ? { tauxManquant } : {}) };
  }
  return null;
}
export function commercialTotals(rows: CommercialRow[], globalDiscount = '0') {
  const g = commercialNumber(globalDiscount, 'Remise globale', 100), round = (n: number) => Math.round((n + Number.EPSILON) * 100) / 100;
  let brut = 0, ht = 0, tva = 0;
  for (const r of commercialLines(rows, true)) {
    const base = round(r.qte * r.prix_unitaire), net = round(base * (1 - (r.remise_pct || 0) / 100) * (1 - g / 100));
    brut += base; ht += net; tva += round(net * r.taux_tva / 100);
  }
  return { ht: round(ht), tva: round(tva), ttc: round(ht + tva), remise: round(brut - ht) };
}
