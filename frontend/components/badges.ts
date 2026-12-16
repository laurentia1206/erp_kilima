'use client';
import { useEffect, useState } from 'react';

declare global { interface Window { __k360Badges?: Record<string, number> } }

/** Compteurs d'opérations en attente publiés par le noyau (approbations,
 * pièces comptables, flux intersociétés). Affichés en pastilles sur les
 * items de menu, les groupes de modules et les tuiles de l'accueil. */
export function useBadges(): Record<string, number> {
  const [badges, setBadges] = useState<Record<string, number>>(() => ({ ...(typeof window !== 'undefined' && window.__k360Badges || {}) }));
  useEffect(() => {
    const update = (event: Event) => setBadges({ ...(event as CustomEvent<Record<string, number>>).detail });
    window.addEventListener('kilima:badges', update);
    setBadges({ ...(window.__k360Badges || {}) });
    return () => window.removeEventListener('kilima:badges', update);
  }, []);
  return badges;
}
