import { useEffect, useMemo, useState } from 'react'
import { adaptDashboard } from './dashboardAdapter'
import { demoResponses, finalMinute, initialMinute, recoveryMinute, type Scenario } from './demo'

export function useDemoDashboard(enabled = true) {
  const [scenario, setScenario] = useState<Scenario>('quiet')
  const [minute, setMinute] = useState(initialMinute)
  const [playing, setPlaying] = useState(false)
  const active = enabled && playing && minute < finalMinute
  const snapshot = useMemo(() => adaptDashboard(demoResponses(scenario, minute)), [scenario, minute])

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

  const interrupted = scenario === 'interruption' && minute < recoveryMinute
  return { data: { ...snapshot, interrupted }, scenario, active, finished: minute === finalMinute, changeScenario, togglePlayback, restart }
}
