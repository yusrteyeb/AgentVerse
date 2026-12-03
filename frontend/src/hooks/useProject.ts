import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../api/client'
import { getProject } from '../api/projects'
import type { Project } from '../api/types'

export interface ProjectState {
  project: Project | null
  loading: boolean
  /** null, or the load error (ApiError with status 404 when the project doesn't exist). */
  error: unknown
  notFound: boolean
  reload: () => void
  /** Replace the local copy (e.g. after an update) without refetching. */
  setProject: (project: Project) => void
}

interface Loaded {
  /** Which request this result answers (id + reload counter). */
  key: string
  project: Project | null
  error: unknown
}

export function useProject(id: string): ProjectState {
  const [version, setVersion] = useState(0)
  const [loaded, setLoaded] = useState<Loaded | null>(null)
  const key = `${id}#${version}`

  useEffect(() => {
    const controller = new AbortController()
    getProject(id, controller.signal)
      .then((project) => setLoaded({ key, project, error: null }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setLoaded({ key, project: null, error })
      })
    return () => controller.abort()
  }, [id, key])

  const reload = useCallback(() => setVersion((v) => v + 1), [])
  const setProject = useCallback((project: Project) => setLoaded((prev) => (prev ? { ...prev, project } : prev)), [])

  // Loading until the result for the *current* id/version has arrived.
  const current = loaded?.key === key ? loaded : null
  const error = current?.error ?? null
  return {
    project: current?.project ?? null,
    loading: current === null,
    error,
    notFound: error instanceof ApiError && error.status === 404,
    reload,
    setProject,
  }
}
