import { Link, NavLink, Outlet } from 'react-router-dom'
import { AudioLines } from 'lucide-react'
import { cn } from '@/lib/utils'

const NAV = [
  { to: '/', label: '历史', end: true },
  { to: '/review', label: '复习', end: false },
  { to: '/settings', label: '设置', end: false },
]

export function AppShell() {
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-40 border-b border-line/70 bg-paper/85 backdrop-blur-xl">
        <div className="mx-auto flex h-[60px] max-w-6xl items-center gap-4 px-4 sm:px-6">
          <Link to="/" className="group flex items-center gap-2.5">
            <span className="flex size-9 items-center justify-center rounded-2xl bg-accent text-white shadow-[0_6px_18px_-6px_rgba(200,72,46,0.75)] transition group-hover:scale-105">
              <AudioLines className="size-[18px]" />
            </span>
            <span className="leading-tight">
              <span className="block font-serif text-[17px] font-semibold tracking-tight text-ink">回声跟读</span>
              <span className="block font-mono text-[9.5px] uppercase tracking-[0.22em] text-ink-faint">
                Shadow Study
              </span>
            </span>
          </Link>
          <nav className="ml-auto flex items-center gap-1">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  cn(
                    'rounded-full px-3.5 py-1.5 text-sm transition-colors',
                    isActive
                      ? 'bg-ink font-medium text-paper shadow-sm'
                      : 'text-ink-soft hover:bg-ink/[0.06] hover:text-ink',
                  )
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <main>
        <Outlet />
      </main>
    </div>
  )
}
