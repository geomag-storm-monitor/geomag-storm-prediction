export function Status({ text, tone = 'neutral' }: {
  text: string
  tone?: 'positive' | 'negative' | 'neutral' | 'fresh' | 'stale'
}) {
  return <span className={`status status--${tone}`}><i aria-hidden="true" />{text}</span>
}
