export function EmptyState({ icon, title, sub }: { icon: string; title: string; sub?: string }) {
  return (
    <div className="flex flex-col items-center justify-center py-16 text-center">
      <span className="text-5xl mb-4">{icon}</span>
      <p className="text-text-primary font-semibold">{title}</p>
      {sub && <p className="text-text-muted text-sm mt-1">{sub}</p>}
    </div>
  )
}
