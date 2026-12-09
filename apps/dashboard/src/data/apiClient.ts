export class ApiFailure extends Error {
  constructor(readonly code: number | 'response') {
    super(`API error: ${code}`)
  }
}

export async function getApiResponse<T, Result>(url: string, signal: AbortSignal, adapt: (payload: T) => Result) {
  const response = await fetch(url, { signal, cache: 'no-store' })
  if (!response.ok) throw new ApiFailure(response.status)
  try {
    return adapt(await response.json() as T)
  } catch {
    throw new ApiFailure('response')
  }
}
