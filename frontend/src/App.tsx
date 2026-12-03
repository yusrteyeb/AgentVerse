import { Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { NotFoundPage } from './pages/NotFoundPage'
import { ProjectDetailPage } from './pages/ProjectDetailPage'
import { ProjectEditPage } from './pages/ProjectEditPage'
import { ProjectNewPage } from './pages/ProjectNewPage'
import { ProjectsListPage } from './pages/ProjectsListPage'

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Navigate to="/projects" replace />} />
        <Route path="projects">
          <Route index element={<ProjectsListPage />} />
          <Route path="new" element={<ProjectNewPage />} />
          <Route path=":id" element={<ProjectDetailPage />} />
          <Route path=":id/edit" element={<ProjectEditPage />} />
        </Route>
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}
