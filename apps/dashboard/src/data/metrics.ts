import type { Metric } from './types'

export const metrics = {
  bz: { name: 'Pole magnetyczne Bz', unit: 'nT', digits: 1, scale: [-20, 10] },
  speed: { name: 'Prędkość wiatru', unit: 'km/s', digits: 0, scale: [300, 740] },
  density: { name: 'Gęstość protonów', unit: 'cm⁻³', digits: 1, scale: [0, 20] },
} as const

export const metricKeys: Metric[] = ['bz', 'speed', 'density']
