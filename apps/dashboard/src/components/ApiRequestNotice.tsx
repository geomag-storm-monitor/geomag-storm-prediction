import type { ApiRequestState } from '../data/useApiRequest'
import { Time } from './Time'

function errorMessage(error: ApiRequestState<unknown>['error'], storage: string) {
  switch (error) {
    case 422: return 'API odrzuciło parametry zapytania (422).'
    case 503: return `Magazyn ${storage} jest niedostępny (503).`
    case 'timeout': return 'API nie odpowiedziało w ciągu 10 sekund.'
    case 'network':
    case 502:
    case 504: return 'Brak połączenia z API.'
    case 'response': return 'API zwróciło nieprawidłową odpowiedź.'
    default: return `Błąd API (${error}).`
  }
}

export function ApiRequestNotice({ label, result, storage = 'pomiarów' }: {
  label: string
  result: ApiRequestState<{ now: number }> & { retry: () => void }
  storage?: string
}) {
  return (
    <div className="api-notice">
      <div role="status">
        <strong>{label}</strong>
        <span>
          {result.phase === 'loading' && (result.data ? 'Odświeżanie…' : 'Pobieranie danych…')}
          {result.phase === 'ready' && 'Połączono z API.'}
          {result.phase === 'error' && errorMessage(result.error, storage)}
          {result.data && (
            <> {result.phase === 'ready' ? 'Stan danych na ' : 'Dane z ostatniej udanej odpowiedzi z '}
              <Time minute={result.data.now} withDate seconds />.</>
          )}
        </span>
      </div>
      {result.phase === 'error' && <button className="control-primary" type="button" onClick={result.retry}>Ponów</button>}
    </div>
  )
}
