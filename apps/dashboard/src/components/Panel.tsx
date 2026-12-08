import { useId, type ReactNode } from 'react'
import { Icon, type IconName } from './Icon'

export function Panel({ title, icon, action, className = '', children }: {
  title: string
  icon: IconName
  action?: ReactNode
  className?: string
  children: ReactNode
}) {
  const headingId = useId()
  return (
    <section className={`panel ${className}`} aria-labelledby={headingId}>
      <header className="panel-heading">
        <h2 id={headingId}><Icon name={icon} />{title}</h2>
        {action}
      </header>
      {children}
    </section>
  )
}
