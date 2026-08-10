import { MetricCard } from '@/components/ui/MetricCard'
import { EmptyState } from '@/components/ui/EmptyState'
export default function DashboardPage() {
  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold mb-6">Home Dashboard</h1>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
        <MetricCard label="Regime" value="Loading…" />
        <MetricCard label="Nifty" value="—" />
        <MetricCard label="VIX" value="—" />
        <MetricCard label="Cash" value="—" />
      </div>
      <EmptyState icon="🔌" title="Connect V2 backend" sub="Start backend on port 8000 to see live data" />
    </div>
  )
}
