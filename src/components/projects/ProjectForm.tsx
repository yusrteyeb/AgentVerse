import { useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { ApiError } from '../../api/client'
import type { Project, ProjectCreate } from '../../api/types'
import { Button, LinkButton } from '../Button'
import { ErrorMessage } from '../ErrorMessage'
import { FormField } from '../FormField'
import {
  CURRENCIES,
  EMPTY_VALUES,
  FIELD_ORDER,
  LIMITS,
  charCount,
  toPayload,
  validate,
  validateField,
  valuesFromProject,
  type ProjectFormErrors,
  type ProjectFormField,
  type ProjectFormValues,
} from './validation'

interface ProjectFormProps {
  /** Edit mode: initial values. */
  project?: Project
  submitLabel: string
  /** Where « Annuler » goes. */
  cancelTo: string
  /** Disables every input (e.g. project is ANALYZING). */
  disabled?: boolean
  onSubmit: (payload: ProjectCreate) => Promise<void>
}

const SERVER_FIELDS = new Set<string>(FIELD_ORDER)

export function ProjectForm({ project, submitLabel, cancelTo, disabled = false, onSubmit }: ProjectFormProps) {
  const [values, setValues] = useState<ProjectFormValues>(project ? valuesFromProject(project) : EMPTY_VALUES)
  const [errors, setErrors] = useState<ProjectFormErrors>({})
  const [touched, setTouched] = useState<Partial<Record<ProjectFormField, boolean>>>({})
  const [submitted, setSubmitted] = useState(false)
  const [saving, setSaving] = useState(false)
  const [serverError, setServerError] = useState<unknown>(null)
  const formRef = useRef<HTMLFormElement>(null)

  const showError = (field: ProjectFormField) => (submitted || touched[field] ? errors[field] : undefined)

  const update = (field: ProjectFormField) => (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => {
    const next = { ...values, [field]: event.target.value }
    setValues(next)
    // Re-validate live once the user has seen errors for this field.
    if (submitted || touched[field]) setErrors((prev) => ({ ...prev, [field]: validateField(field, next) }))
  }

  const blur = (field: ProjectFormField) => () => {
    setTouched((prev) => ({ ...prev, [field]: true }))
    setErrors((prev) => ({ ...prev, [field]: validateField(field, values) }))
  }

  const focusFirstError = (fieldErrors: ProjectFormErrors) => {
    const first = FIELD_ORDER.find((field) => fieldErrors[field])
    if (first) formRef.current?.querySelector<HTMLElement>(`#project-${first}`)?.focus()
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setSubmitted(true)
    setServerError(null)
    const clientErrors = validate(values)
    setErrors(clientErrors)
    if (Object.keys(clientErrors).length > 0) {
      focusFirstError(clientErrors)
      return
    }
    setSaving(true)
    try {
      await onSubmit(toPayload(values))
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) {
        const mapped: ProjectFormErrors = {}
        for (const [field, message] of Object.entries(error.fieldErrors)) {
          if (SERVER_FIELDS.has(field)) mapped[field as ProjectFormField] = message
        }
        setErrors(mapped)
        if (Object.keys(mapped).length > 0) focusFirstError(mapped)
        else setServerError(error)
      } else {
        setServerError(error)
      }
      setSaving(false)
    }
  }

  const errorCount = submitted ? Object.values(errors).filter(Boolean).length : 0
  const descriptionLength = charCount(values.description)
  const assumptionsLength = charCount(values.assumptions)

  return (
    <form ref={formRef} className="project-form" onSubmit={handleSubmit} noValidate>
      {errorCount > 0 && (
        <p className="form-summary" role="alert">
          {errorCount === 1 ? 'Un champ est à corriger.' : `${errorCount} champs sont à corriger.`}
        </p>
      )}
      {serverError != null && <ErrorMessage error={serverError} title="L’enregistrement a échoué" />}

      <fieldset className="project-form__fields" disabled={disabled || saving}>
        <legend className="visually-hidden">Informations du projet</legend>

        <FormField id="project-title" label="Titre" required error={showError('title')}
          help={`Le nom de votre projet (${LIMITS.title.min} à ${LIMITS.title.max} caractères).`}>
          <input type="text" value={values.title} onChange={update('title')} onBlur={blur('title')}
            maxLength={LIMITS.title.max + 20} autoComplete="off" />
        </FormField>

        <FormField id="project-description" label="Description" required error={showError('description')}
          help="Le problème, la solution, les clients visés et le modèle économique."
          aside={
            <span className={descriptionLength > LIMITS.description.max ? 'counter counter--over' : 'counter'}>
              {descriptionLength} / {LIMITS.description.max}
            </span>
          }>
          <textarea rows={6} value={values.description} onChange={update('description')} onBlur={blur('description')} />
        </FormField>

        <div className="form-row">
          <FormField id="project-sector" label="Secteur" required error={showError('sector')}
            help="Par exemple : FinTech, Agritech, E-commerce.">
            <input type="text" value={values.sector} onChange={update('sector')} onBlur={blur('sector')} />
          </FormField>
          <FormField id="project-target_market" label="Marché cible" required error={showError('target_market')}
            help="Par exemple : PME tunisiennes, étudiants du Grand Tunis.">
            <input type="text" value={values.target_market} onChange={update('target_market')} onBlur={blur('target_market')} />
          </FormField>
        </div>

        <div className="form-row form-row--3">
          <FormField id="project-budget" label="Budget" required error={showError('budget')}
            help="Montant total disponible pour le projet.">
            <input type="number" inputMode="decimal" min={0} step="any" value={values.budget}
              onChange={update('budget')} onBlur={blur('budget')} />
          </FormField>
          <FormField id="project-currency" label="Devise" required error={showError('currency')}>
            <select value={values.currency} onChange={update('currency')} onBlur={blur('currency')}>
              {CURRENCIES.map((code) => (
                <option key={code} value={code}>
                  {code}
                </option>
              ))}
              {!CURRENCIES.includes(values.currency as (typeof CURRENCIES)[number]) && (
                <option value={values.currency}>{values.currency}</option>
              )}
            </select>
          </FormField>
          <FormField id="project-horizon_months" label="Horizon (mois)" required error={showError('horizon_months')}
            help={`Entre ${LIMITS.horizon_months.min} et ${LIMITS.horizon_months.max} mois.`}>
            <input type="number" inputMode="numeric" min={LIMITS.horizon_months.min} max={LIMITS.horizon_months.max}
              step={1} value={values.horizon_months} onChange={update('horizon_months')} onBlur={blur('horizon_months')} />
          </FormField>
        </div>

        <FormField id="project-assumptions" label="Hypothèses" error={showError('assumptions')}
          help="Vos hypothèses : prix, volumes, coûts connus…"
          aside={
            <span className={assumptionsLength > LIMITS.assumptions.max ? 'counter counter--over' : 'counter'}>
              {assumptionsLength} / {LIMITS.assumptions.max}
            </span>
          }>
          <textarea rows={4} value={values.assumptions} onChange={update('assumptions')} onBlur={blur('assumptions')} />
        </FormField>
      </fieldset>

      <div className="form-actions">
        <LinkButton to={cancelTo} variant="secondary">
          Annuler
        </LinkButton>
        <Button type="submit" loading={saving} disabled={disabled}>
          {saving ? 'Enregistrement…' : submitLabel}
        </Button>
      </div>
    </form>
  )
}
