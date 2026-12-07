/* Emblème « Kilima 360 » : la colline (kilima) dans un anneau quasi
   complet qui dessine le 360. Couleurs de la charte de l'application. */
export function Kilima360Mark({ size = 38, light = false }: { size?: number; light?: boolean }) {
  const ring = light ? '#2AA18F' : '#176B61';
  const hill = light ? '#ffffff' : '#183342';
  const shade = light ? '#D7E6E2' : '#2B4A5E';
  return <svg width={size} height={size} viewBox="0 0 100 100" role="img" aria-label="Kilima 360">
    <circle cx="50" cy="50" r="36" fill="none" stroke={light ? '#3A5568' : '#E3ECEA'} strokeWidth="9" opacity=".55" />
    <path d="M 50 14 A 36 36 0 1 1 15.3 59.6" fill="none" stroke={ring} strokeWidth="9" strokeLinecap="round" />
    <circle cx="50" cy="14" r="5" fill={ring} />
    <path d="M 29 68 L 44 40 L 52 51 L 61 36 L 75 68 Z" fill={hill} />
    <path d="M 29 68 L 44 40 L 52 51 L 46 68 Z" fill={shade} />
  </svg>;
}
