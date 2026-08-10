export function ErrorState({ message, onRetry }: { message?: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center justify-center py-16 text-center">
      <span className="text-5xl mb-4">⚠️</span>
      <p className="text-loss font-semibold">Something went wrong</p>
      {message && <p className="text-text-muted text-sm mt-1">{message}</p>}
      {onRetry && (
        <button onClick={onRetry} className="mt-4 px-4 py-2 bg-accent/20 text-accent rounded-lg text-sm hover:bg-accent/30 transition-colors">
          Retry
        </button>
      )}
    </div>
  )
}
