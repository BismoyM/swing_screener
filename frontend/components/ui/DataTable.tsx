'use client'
import { useState, useMemo } from 'react'

interface Column<T> { key: keyof T; label: string; render?: (v: T[keyof T], row: T) => React.ReactNode; sortable?: boolean }
interface DataTableProps<T> { columns: Column<T>[]; data: T[]; rowKey: keyof T }

export function DataTable<T extends Record<string, unknown>>({ columns, data, rowKey }: DataTableProps<T>) {
  const [sortKey, setSortKey] = useState<keyof T | null>(null)
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc')

  const sorted = useMemo(() => {
    if (!sortKey) return data
    return [...data].sort((a, b) => {
      const av = a[sortKey], bv = b[sortKey]
      if (av == null) return 1; if (bv == null) return -1
      return sortDir === 'asc' ? (av < bv ? -1 : 1) : (av > bv ? -1 : 1)
    })
  }, [data, sortKey, sortDir])

  const handleSort = (key: keyof T) => {
    if (sortKey === key) setSortDir(d => d === 'asc' ? 'desc' : 'asc')
    else { setSortKey(key); setSortDir('asc') }
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border">
            {columns.map(col => (
              <th key={String(col.key)} className={`px-3 py-2 text-left text-xs text-text-muted uppercase tracking-wider ${col.sortable ? 'cursor-pointer hover:text-text-primary' : ''}`}
                onClick={() => col.sortable && handleSort(col.key)}>
                {col.label} {sortKey === col.key ? (sortDir === 'asc' ? '↑' : '↓') : ''}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map(row => (
            <tr key={String(row[rowKey])} className="border-b border-border/50 hover:bg-bg-glass transition-colors">
              {columns.map(col => (
                <td key={String(col.key)} className="px-3 py-2 font-mono">
                  {col.render ? col.render(row[col.key], row) : String(row[col.key] ?? '—')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
