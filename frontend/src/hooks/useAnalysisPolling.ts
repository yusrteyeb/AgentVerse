import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'
import { getAnalysis, getProject } from '../api/projects'
import type { AnalysisView, Project } from '../api/types'

export const POLL_INTERVAL_MS = 3000
export const MAX_CONSECUTIVE_ERRORS = 5

export interface AnalysisPolling {
  /** Latest AnalysisView of the project's *current* analysis (null: none yet / not found). */
  analysis: AnalysisView | null
  /** A poll failed; still retrying. */
  reconnecting: boolean
  /** 5 polls in a row failed: polling stopped. */
  gaveUp: boolean
  /** Restart polling after giving up. */
  retry: () => void
}

/** GET /analysis, 404 → null (the project has no analysis yet). */
async function fetchAnalysis(projectId: string, signal: AbortSignal): Promise<AnalysisView | null> {
  try {
    return await getAnalysis(projectId, signal)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

/**
 * Loads the project's latest analysis once, and while `active` (project ANALYZING) polls
 * GET /projects/{id} + GET /projects/{id}/analysis every 3 s. Stops when the project leaves
 * ANALYZING, on unmount, or after 5 consecutive errors; pauses while the tab is hidden.
 * Each polled project is handed to `onProject` so the page stays in sync.
 */
export function useAnalysisPolling(
  projectId: string,
  active: boolean,
  analysisId: string | null,
  onProject: (project: Project) => void,
): AnalysisPolling {
  const [view, setView] = useState<AnalysisView | null>(null)
  const [errorCount, setErrorCount] = useState(0)
  const [gaveUp, setGaveUp] = useState(false)
  const [retryKey, setRetryKey] = useState(0)
  const onProjectRef = useRef(onProject)

  useEffect(() => {
    onProjectRef.current = onProject
  }, [onProject])

  // Show the latest analysis when opening a project that already has one.
  useEffect(() => {
    if (!analysisId) return
    const controller = new AbortController()
    fetchAnalysis(projectId, controller.signal)
      .then((data) => setView(data))
      .catch(() => {
        // not fatal: the polling (if any) or a reload will try again
      })
    return () => controller.abort()
  }, [projectId, analysisId])

  // Live polling while the project is ANALYZING.
  useEffect(() => {
    if (!active) return
    const controller = new AbortController()
    let timer: number | undefined
    let consecutiveErrors = 0
    let finished = false

    const schedule = (delay: number) => {
      window.clearTimeout(timer)
      if (!finished) timer = window.setTimeout(tick, delay)
    }

    async function tick() {
      if (finished || document.hidden) return // resumed by the visibilitychange listener
      try {
        const [project, analysis] = await Promise.all([
          getProject(projectId, controller.signal),
          fetchAnalysis(projectId, controller.signal),
        ])
        if (controller.signal.aborted) return
        consecutiveErrors = 0
        setErrorCount(0)
        if (analysis) setView(analysis)
        onProjectRef.current(project)
        if (project.status !== 'ANALYZING') {
          finished = true
          return
        }
      } catch {
        if (controller.signal.aborted) return
        consecutiveErrors += 1
        setErrorCount(consecutiveErrors)
        if (consecutiveErrors >= MAX_CONSECUTIVE_ERRORS) {
          finished = true
          setGaveUp(true)
          return
        }
      }
      schedule(POLL_INTERVAL_MS)
    }

    const onVisibility = () => {
      if (document.hidden) window.clearTimeout(timer)
      else schedule(0) // back on the tab: refresh right away
    }

    schedule(0)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      finished = true
      controller.abort()
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [projectId, active, retryKey])

  const retry = useCallback(() => {
    setGaveUp(false)
    setErrorCount(0)
    setRetryKey((key) => key + 1)
  }, [])

  return {
    // Only the view of the project's current analysis (a relaunch discards the previous one).
    analysis: view && analysisId && view.analysis_id === analysisId ? view : null,
    reconnecting: active && !gaveUp && errorCount > 0,
    gaveUp: active && gaveUp,
    retry,
  }
}
