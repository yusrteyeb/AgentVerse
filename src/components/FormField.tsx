import type { ReactElement, ReactNode } from 'react'
import { cloneElement } from 'react'

interface FormFieldProps {
  id: string
  label: string
  required?: boolean
  help?: ReactNode
  error?: string
  /** Right-aligned text under the input (e.g. a character counter). */
  aside?: ReactNode
  /** The input/select/textarea; it receives id, aria-invalid, aria-describedby and aria-required. */
  children: ReactElement<Record<string, unknown>>
}

export function FormField({ id, label, required = false, help, error, aside, children }: FormFieldProps) {
  const helpId = help ? `${id}-help` : undefined
  const errorId = error ? `${id}-error` : undefined
  const describedBy = [errorId, helpId].filter(Boolean).join(' ') || undefined

  return (
    <div className={`field${error ? ' field--invalid' : ''}`}>
      <label className="field__label" htmlFor={id}>
        {label}
        {required ? (
          <span className="field__required" aria-hidden="true">
            {' '}*
          </span>
        ) : (
          <span className="field__optional"> (facultatif)</span>
        )}
      </label>
      {cloneElement(children, {
        id,
        'aria-invalid': error ? true : undefined,
        'aria-describedby': describedBy,
        'aria-required': required || undefined,
      })}
      {(help || aside) && (
        <div className="field__meta">
          {help && (
            <p className="field__help" id={helpId}>
              {help}
            </p>
          )}
          {aside && <span className="field__aside">{aside}</span>}
        </div>
      )}
      {error && (
        <p className="field__error" id={errorId}>
          <span aria-hidden="true">⚠ </span>
          {error}
        </p>
      )}
    </div>
  )
}
