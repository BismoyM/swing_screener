import { ReactNode } from 'react'
export function GlassPanel({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <div className={`bg-bg-glass border border-border rounded-2xl backdrop-blur-sm ${className}`}>
      {children}
    </div>
  )
}
