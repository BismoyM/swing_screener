import { ReactNode } from 'react'
import { LoadingSkeleton } from '@/components/ui/LoadingSkeleton'
import { ErrorState } from '@/components/ui/ErrorState'
interface PageShellProps {
  title: string
  children: ReactNode
  isLoading?: boolean
  isError?: boolean
  onRetry?: () => void
}
export function PageShell({ title, children, isLoading, isError, onRetry }: PageShellProps) {
  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold mb-6 text-text-primary">{title}</h1>
      {isLoading ? <LoadingSkeleton rows={5} /> : isError ? <ErrorState onRetry={onRetry} /> : children}
    </div>
  )
}
