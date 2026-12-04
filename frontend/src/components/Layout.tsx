import { Link, NavLink, Outlet } from 'react-router-dom'
import './Layout.css'

function Logo() {
  return (
    <svg className="brand__logo" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="var(--color-primary)" />
      <circle cx="16" cy="16" r="3.2" fill="#fff" />
      <g fill="#fff" opacity="0.85">
        <circle cx="8.5" cy="9" r="2.4" />
        <circle cx="23.5" cy="9" r="2.4" />
        <circle cx="8.5" cy="23" r="2.4" />
        <circle cx="23.5" cy="23" r="2.4" />
      </g>
      <g stroke="#fff" strokeWidth="1.4" opacity="0.6">
        <line x1="10.3" y1="10.6" x2="14" y2="14" />
        <line x1="21.7" y1="10.6" x2="18" y2="14" />
        <line x1="10.3" y1="21.4" x2="14" y2="18" />
        <line x1="21.7" y1="21.4" x2="18" y2="18" />
      </g>
    </svg>
  )
}

export function Layout() {
  return (
    <div className="layout">
      <a className="skip-link" href="#main">
        Aller au contenu
      </a>
      <header className="site-header">
        <div className="container site-header__inner">
          <Link to="/projects" className="brand" aria-label="AgentVerse — accueil">
            <Logo />
            <span className="brand__text">
              <span className="brand__name">
                Agent<span>Verse</span>
              </span>
              <span className="brand__tagline">Analyse collaborative de projets</span>
            </span>
          </Link>
          <nav className="site-nav" aria-label="Navigation principale">
            <ul>
              <li>
                <NavLink to="/projects">Projets</NavLink>
              </li>
            </ul>
          </nav>
        </div>
      </header>

      <main id="main" className="site-main container" tabIndex={-1}>
        <Outlet />
      </main>

      <footer className="site-footer">
        <div className="container site-footer__inner">Projet SOA — Chedly Belkhiria &amp; Yusr Teyeb</div>
      </footer>
    </div>
  )
}
