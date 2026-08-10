import { EmptyState } from '@/components/ui/EmptyState'
export default function IntelligencePage() {
  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold mb-6">Intelligence</h1>
      <EmptyState icon="🔌" title="Connect V2 backend" sub="Start backend on port 8000 to see live data" />
    </div>
  )
}
