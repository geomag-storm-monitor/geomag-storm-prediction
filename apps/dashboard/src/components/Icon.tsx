import type { ReactNode } from 'react'

const icons = {
  orbit: <><circle cx="12" cy="12" r="3" /><ellipse cx="12" cy="12" rx="11" ry="6" transform="rotate(-45 12 12)" /></>,
  overview: <><rect x="3" y="3" width="7" height="9" rx="1" /><rect x="14" y="3" width="7" height="5" rx="1" /><rect x="14" y="12" width="7" height="9" rx="1" /><rect x="3" y="16" width="7" height="5" rx="1" /></>,
  measurements: <path d="M2 12h5l3-7 4 14 3-7h5" />,
  history: <><path d="M3 12a9 9 0 1 1 2.6 6.4M3 6v6h6" /><path d="M12 7v5l3 2" /></>,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
  forecast: <><path d="M3 3v18h18M7 15l4-5 4 2 5-6" /><path d="M16 6h4v4" /></>,
  signal: <><path d="M3 20h18M5 16v-3m5 3V9m5 7V5m5 11V2" /></>,
  bolt: <path d="m13 2-9 12h7l-1 8 10-12h-7z" />,
  speed: <><path d="M4.6 17a8 8 0 1 1 14.8 0M12 13l4-4M7 17h10" /><circle cx="12" cy="13" r="1" /></>,
  density: <><circle cx="7" cy="7" r="2" /><circle cx="17" cy="8" r="2" /><circle cx="10" cy="17" r="2" /><circle cx="17" cy="17" r="1" /></>,
  play: <path d="m8 5 12 7-12 7z" />,
  pause: <><path d="M9 5v14M15 5v14" /></>,
  reset: <><path d="M3 10a9 9 0 1 1 2 8M3 4v6h6" /></>,
  arrow: <path d="M4 12h15m-6-6 6 6-6 6" />,
  info: <><circle cx="12" cy="12" r="9" /><path d="M12 11v5m0-8h.01" /></>,
} satisfies Record<string, ReactNode>

export type IconName = keyof typeof icons

export function Icon({ name }: { name: IconName }) {
  return (
    <svg aria-hidden="true" className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      {icons[name]}
    </svg>
  )
}
