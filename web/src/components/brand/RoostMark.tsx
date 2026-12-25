export interface RoostMarkProps {
  size?: number;
  /** Hidden from screen readers when a visible "Roost" already names it. */
  decorative?: boolean;
}

// Roost's mark, logo B (owner, 2026-11-14): a bot's own computer whose screen is its face,
// two solid dark capsule eyes on the screen (Grok-style, like every bot's; owner 2026-11-15) and a
// stand under it. Coloured by the --brand-* tokens.
export function RoostMark({ size = 32, decorative = false }: RoostMarkProps) {
  const label = decorative ? { "aria-hidden": true } : { role: "img", "aria-label": "Roost" };
  return (
    <svg className="roost-mark" width={size} height={size} viewBox="0 0 96 96" {...label}>
      <rect className="roost-mark__screen" x="10" y="16" width="76" height="56" rx="14" />
      <rect className="roost-mark__eye" x="30.5" y="32" width="11" height="24" rx="5.5" />
      <rect className="roost-mark__eye" x="54.5" y="32" width="11" height="24" rx="5.5" />
      <rect className="roost-mark__stand" x="38" y="76" width="20" height="5" rx="2.5" />
    </svg>
  );
}
