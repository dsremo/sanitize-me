'use client'
import useSWR from 'swr'
import { Shield, ShieldOff, Trash2, AlertTriangle, CheckCircle, Clock } from 'lucide-react'

const fetcher = (url: string) => fetch(`http://localhost:8000${url}`).then(r => r.json())

export default function Dashboard() {
  const { data: status } = useSWR('/api/brokers/status', fetcher, { refreshInterval: 10000 })
  const { data: overdue } = useSWR('/api/brokers/overdue', fetcher, { refreshInterval: 30000 })

  const total      = status?.length ?? 0
  const submitted  = status?.filter((r: any) => r.status === 'SUBMITTED').length ?? 0
  const confirmed  = status?.filter((r: any) => r.status === 'CONFIRMED').length ?? 0
  const failed     = status?.filter((r: any) => r.status === 'FAILED').length ?? 0
  const overdueCount = overdue?.count ?? 0

  return (
    <div>
      <h1 className="text-2xl font-bold mb-1">Privacy Dashboard</h1>
      <p className="text-gray-400 text-sm mb-6">Real-time overview of your digital sanitization status</p>

      {/* Stats Grid */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
        <StatCard label="Total Requests" value={total} icon={<Shield className="w-5 h-5 text-blue-400" />} />
        <StatCard label="Submitted" value={submitted} icon={<Clock className="w-5 h-5 text-yellow-400" />} color="yellow" />
        <StatCard label="Confirmed" value={confirmed} icon={<CheckCircle className="w-5 h-5 text-green-400" />} color="green" />
        <StatCard label="Overdue" value={overdueCount} icon={<AlertTriangle className="w-5 h-5 text-red-400" />} color="red" />
      </div>

      {/* Quick Actions */}
      <div className="card mb-6">
        <h2 className="font-semibold mb-4">Quick Actions</h2>
        <div className="flex flex-wrap gap-3">
          <StartRemovalButton />
          <button className="btn-primary flex items-center gap-2">
            <Trash2 className="w-4 h-4" /> Run Opt-Out Bot
          </button>
          <button className="btn-primary flex items-center gap-2">
            <AlertTriangle className="w-4 h-4" /> Check Breaches
          </button>
        </div>
      </div>

      {/* Recent Requests Table */}
      <div className="card">
        <h2 className="font-semibold mb-4">Recent Removal Requests</h2>
        {!status || status.length === 0 ? (
          <p className="text-gray-500 text-sm">No requests yet. Run the opt-out bot to start.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-gray-500 border-b border-gray-800">
                  <th className="text-left py-2 pr-4">Broker</th>
                  <th className="text-left py-2 pr-4">Type</th>
                  <th className="text-left py-2 pr-4">Status</th>
                  <th className="text-left py-2 pr-4">Deadline</th>
                </tr>
              </thead>
              <tbody>
                {status.slice(0, 20).map((r: any) => (
                  <tr key={r.id} className="border-b border-gray-800/50 hover:bg-gray-800/30">
                    <td className="py-2 pr-4 font-medium">{r.broker_name}</td>
                    <td className="py-2 pr-4 text-gray-400">{r.request_type}</td>
                    <td className="py-2 pr-4">
                      <StatusBadge status={r.status} />
                    </td>
                    <td className="py-2 pr-4 text-gray-400">
                      {r.deadline_at ? new Date(r.deadline_at).toLocaleDateString() : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

function StatCard({ label, value, icon, color = 'blue' }: any) {
  const colors: Record<string, string> = {
    blue: 'bg-blue-900/30 border-blue-800',
    yellow: 'bg-yellow-900/30 border-yellow-800',
    green: 'bg-green-900/30 border-green-800',
    red: 'bg-red-900/30 border-red-800',
  }
  return (
    <div className={`rounded-xl border p-4 ${colors[color]}`}>
      <div className="flex items-center justify-between mb-2">
        <span className="text-gray-400 text-xs">{label}</span>
        {icon}
      </div>
      <div className="text-3xl font-bold">{value}</div>
    </div>
  )
}

function StatusBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    SUBMITTED: 'badge-pending', PENDING: 'badge-pending',
    CONFIRMED: 'badge-ok', VERIFIED: 'badge-ok',
    FAILED: 'badge-failed', ESCALATED: 'badge-failed',
  }
  return <span className={map[status] ?? 'badge-pending'}>{status}</span>
}

function StartRemovalButton() {
  const start = async () => {
    const name  = prompt('Your full name:')
    const email = prompt('Your email:')
    if (!name || !email) return
    await fetch('http://localhost:8000/api/brokers/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, email, frameworks: ['DPDP', 'GDPR', 'CCPA'] })
    })
    alert('Opt-out run started! Check the Removals tab for progress.')
  }
  return (
    <button className="btn-primary flex items-center gap-2" onClick={start}>
      <Shield className="w-4 h-4" /> Start Full Opt-Out Run
    </button>
  )
}
