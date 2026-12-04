import type { ReactNode } from 'react'

interface NoticeProps {
  tone?: 'info' | 'success' | 'warning'
  title?: string
  children: ReactNode
}

/** Non-error message banner (errors use ErrorMessage). */
export function Notice({ tone = 'info', title, children }: NoticeProps) {
  const icon = tone === 'success' ? '✓' : tone === 'warning' ? '!' : 'i'
  return (
    <div className={`notice notice--${tone}`} role="status">
      <span className="notice__icon" aria-hidden="true">
        {icon}
      </span>
      <div>
        {title && <strong className="notice__title">{title}</strong>}
        <div>{children}</div>
      </div>
    </div>
  )
}
