import { useEffect, useMemo, useState } from 'react'
import { demoMetadata, finalMinute, getForecasts, getSamples, initialMinute, recoveryMinute, type Scenario } from './demo'
import type { DashboardData } from './types'

export function useDemoDashboard() {
  const [scenario, setScenario] = useState<Scenario>('quiet')
  const [minute, setMinute] = useState(initialMinute)
  const [playing, setPlaying] = useState(false)
  const forecasts = useMemo(() => getForecasts(scenario), [scenario])
  const samples = useMemo(() => getSamples(scenario), [scenario])
  const active = playing && minute < finalMinute

  useEffect(() => {
    if (!active) return
    const timer = window.setInterval(() => setMinute((current) => Math.min(current + 1, finalMinute)), 1000)

    return () => window.clearInterval(timer)
  }, [active])

  function restart() {
    setPlaying(false)
    setMinute(initialMinute)
  }

  function togglePlayback() {
    if (minute === finalMinute) setMinute(initialMinute)
    setPlaying(!active)
  }

  function changeScenario(next: Scenario) {
    setScenario(next)
    restart()
  }

  const data: DashboardData = {
    ...demoMetadata,
    forecasts,
    samples,
    now: minute,
    interrupted: scenario === 'interruption' && minute < recoveryMinute,
  }

  return { data, scenario, active, finished: minute === finalMinute, changeScenario, togglePlayback, restart }
}
