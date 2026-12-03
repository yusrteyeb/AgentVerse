import { ApiError } from '../api/client'
import { Button } from './Button'

interface ErrorMessageProps {
  /** An ApiError, any Error, or a message. */
  error: unknown
  title?: string
  onRetry?: () => void
}

function messageOf(error: unknown): string {
  if (error instanceof ApiError || error instanceof Error) return error.message
  if (typeof error === 'string') return error
  return 'Une erreur inattendue est survenue.'
}

export function ErrorMessage({ error, title = 'Une erreur est survenue', onRetry }: ErrorMessageProps) {
  return (
    <div className="error-message" role="alert">
      <div className="error-message__body">
        <strong className="error-message__title">{title}</strong>
        <p className="error-message__text">{messageOf(error)}</p>
      </div>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Réessayer
        </Button>
      )}
    </div>
  )
}
