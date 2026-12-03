import type { HTMLAttributes, ReactNode } from 'react'

interface CardProps extends Omit<HTMLAttributes<HTMLElement>, 'title'> {
  title?: ReactNode
  /** Buttons/links shown on the right of the title. */
  actions?: ReactNode
  /** Heading level for the title (default h2). */
  headingLevel?: 2 | 3
}

export function Card({ title, actions, headingLevel = 2, className, children, ...rest }: CardProps) {
  const Heading = headingLevel === 3 ? 'h3' : 'h2'
  return (
    <section className={['card', className].filter(Boolean).join(' ')} {...rest}>
      {(title || actions) && (
        <header className="card__header">
          {title && <Heading className="card__title">{title}</Heading>}
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}
