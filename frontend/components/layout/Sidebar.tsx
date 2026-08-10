'use client'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
const NAV = [
  { href: '/dashboard', icon: '🏠', label: 'Home' },
  { href: '/screener', icon: '🔍', label: 'Screener' },
  { href: '/entry', icon: '⚡', label: 'Entry' },
  { href: '/portfolio', icon: '💼', label: 'Portfolio' },
  { href: '/intelligence', icon: '🧠', label: 'Intelligence' },
  { href: '/alerts', icon: '🚨', label: 'Alerts' },
  { href: '/paper', icon: '📝', label: 'Paper' },
  { href: '/system', icon: '⚙️', label: 'System' },
]
export function Sidebar() {
  const path = usePathname()
  return (
    <aside className="w-56 bg-bg-secondary border-r border-border flex flex-col min-h-screen">
      <div className="p-4 border-b border-border">
        <p className="text-text-primary font-bold text-sm">▲ NSE Screener</p>
        <p className="text-text-muted text-xs">V2</p>
      </div>
      <nav className="flex-1 p-2 space-y-0.5">
        {NAV.map(n => (
          <Link key={n.href} href={n.href}
            className={`flex items-center gap-3 px-3 py-2 rounded-lg text-sm transition-colors ${
              path === n.href
                ? 'bg-accent/20 text-accent'
                : 'text-text-secondary hover:text-text-primary hover:bg-bg-glass'
            }`}>
            <span>{n.icon}</span>
            <span>{n.label}</span>
          </Link>
        ))}
      </nav>
      <div className="p-4 border-t border-border">
        <p className="text-text-muted text-xs">V1: :8501 · V2: :3000</p>
      </div>
    </aside>
  )
}
