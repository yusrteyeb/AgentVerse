import { useState } from 'react'
import { downloadReport } from '../../api/projects'
import { saveBlob } from '../../utils/download'
import { Button } from '../Button'
import { ErrorMessage } from '../ErrorMessage'

export function ReportDownload({ projectId }: { projectId: string }) {
  const [downloading, setDownloading] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const handleClick = async () => {
    setDownloading(true)
    setError(null)
    try {
      const { blob, filename } = await downloadReport(projectId)
      saveBlob(blob, filename)
    } catch (err) {
      setError(err)
    } finally {
      setDownloading(false)
    }
  }

  return (
    <div className="report-download">
      <Button onClick={handleClick} loading={downloading} icon={<DownloadIcon />}>
        {downloading ? 'Téléchargement…' : 'Télécharger le rapport (PDF)'}
      </Button>
      {error != null && <ErrorMessage error={error} title="Le téléchargement a échoué" onRetry={handleClick} />}
    </div>
  )
}

function DownloadIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M8 2v8m0 0L4.5 6.5M8 10l3.5-3.5M2.5 13.5h11" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
