'use client'
import { useState } from 'react'
import { Shield, AlertTriangle, CheckCircle, Search, Loader } from 'lucide-react'

/**
 * Public-facing "Scan My Email" page — the main top-of-funnel tool.
 * Free users can scan 1 email per month.
 * Results show enough to be alarming → upsell to Pro for full removal.
 */
export default function ScanPage() {
  const [email, setEmail]   = useState('')
  const [loading, setLoading] = useState(false)
  const [result, setResult]  = useState<ScanResult | null>(null)

  const scan = async () => {
    if (!email.includes('@')) return
    setLoading(true)
    setResult(null)

    // Simulated scan for demo — replace with real backend call
    await new Promise(r => setTimeout(r, 2500))

    // In production: POST to /api/public/scan { email }
    // Backend checks: HIBP (public API), Common Crawl CDX, known broker list
    const mockResult: ScanResult = {
      email,
      riskScore: 68,
      brokerCount: 47,
      breachCount: 3,
      commonCrawlHits: 2,
      dataTypes: ["Email", "Phone", "Location history", "Purchase history", "Browsing behavior"],
      urgentActions: [
        "Your email appears in 3 data breaches",
        "47 data brokers are actively selling your profile",
        "Your data was found in 2 AI training datasets",
      ]
    }
    setResult(mockResult)
    setLoading(false)
  }

  return (
    <div className="min-h-screen bg-gray-950 text-white">
      <div className="max-w-2xl mx-auto px-6 py-16">

        {/* Header */}
        <div className="text-center mb-10">
          <div className="inline-flex items-center justify-center w-16 h-16 bg-blue-900/30 border border-blue-700 rounded-2xl mb-4">
            <Shield className="w-8 h-8 text-blue-400" />
          </div>
          <h1 className="text-3xl font-bold mb-2">Find Your Digital Exposure</h1>
          <p className="text-gray-400">
            Enter your email to see how many data brokers are selling your personal information,
            which AI datasets contain your data, and whether your credentials have been breached.
          </p>
        </div>

        {/* Scan Input */}
        <div className="flex gap-3 mb-8">
          <input
            type="email"
            className="flex-1 bg-gray-900 border border-gray-700 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-blue-500"
            placeholder="your@email.com"
            value={email}
            onChange={e => setEmail(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && scan()}
          />
          <button onClick={scan} disabled={loading || !email.includes('@')}
            className="bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white px-6 py-3 rounded-xl font-semibold flex items-center gap-2 transition-colors">
            {loading ? <Loader className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
            {loading ? 'Scanning...' : 'Scan'}
          </button>
        </div>

        {/* Loading state */}
        {loading && (
          <div className="card text-center py-8">
            <Loader className="w-8 h-8 animate-spin mx-auto mb-3 text-blue-400" />
            <p className="text-gray-400">Scanning data brokers, breach databases, and AI training datasets...</p>
          </div>
        )}

        {/* Results */}
        {result && !loading && (
          <div className="space-y-4">
            {/* Risk Score */}
            <div className={`rounded-2xl border p-6 ${
              result.riskScore > 60 ? 'bg-red-950/30 border-red-800' :
              result.riskScore > 30 ? 'bg-yellow-950/30 border-yellow-800' :
              'bg-green-950/30 border-green-800'
            }`}>
              <div className="flex items-center justify-between mb-3">
                <h2 className="font-bold text-lg">Privacy Risk Score</h2>
                <span className={`text-4xl font-bold ${
                  result.riskScore > 60 ? 'text-red-400' :
                  result.riskScore > 30 ? 'text-yellow-400' : 'text-green-400'
                }`}>{result.riskScore}/100</span>
              </div>
              <p className="text-sm text-gray-400">
                {result.riskScore > 60 ? 'HIGH RISK — Immediate action required' :
                 result.riskScore > 30 ? 'MEDIUM RISK — Action recommended' : 'LOW RISK'}
              </p>
            </div>

            {/* Stats */}
            <div className="grid grid-cols-3 gap-3">
              <StatBox label="Data Brokers" value={`${result.brokerCount}+`} color="red" />
              <StatBox label="Breaches" value={result.breachCount.toString()} color="orange" />
              <StatBox label="AI Datasets" value={result.commonCrawlHits.toString()} color="yellow" />
            </div>

            {/* Urgent actions */}
            <div className="card">
              <h3 className="font-semibold mb-3 flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 text-red-400" />
                Urgent Actions Required
              </h3>
              <ul className="space-y-2">
                {result.urgentActions.map(a => (
                  <li key={a} className="flex items-start gap-2 text-sm">
                    <AlertTriangle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
                    {a}
                  </li>
                ))}
              </ul>
            </div>

            {/* Data types exposed */}
            <div className="card">
              <h3 className="font-semibold mb-3">Data Types Being Sold</h3>
              <div className="flex flex-wrap gap-2">
                {result.dataTypes.map(d => (
                  <span key={d} className="bg-red-900/40 border border-red-800 text-red-300 text-xs px-2 py-1 rounded-full">{d}</span>
                ))}
              </div>
            </div>

            {/* CTA */}
            <div className="bg-blue-950/40 border border-blue-700 rounded-2xl p-6 text-center">
              <h3 className="font-bold text-lg mb-2">Remove Yourself Automatically</h3>
              <p className="text-gray-400 text-sm mb-4">
                SanitizeMe Pro will submit opt-out requests to all {result.brokerCount}+ brokers,
                monitor for re-ingestion, and send legal enforcement letters automatically.
              </p>
              <button onClick={() => window.location.href = '/pricing'}
                className="bg-blue-600 hover:bg-blue-700 text-white px-8 py-3 rounded-xl font-bold">
                Start Removal — ₹299/month
              </button>
              <p className="text-gray-600 text-xs mt-2">Cancel anytime. 7-day free trial.</p>
            </div>
          </div>
        )}

        {/* Social proof */}
        {!result && !loading && (
          <div className="text-center mt-8 text-gray-600 text-sm">
            <p>We never store your scan data. Results are computed and discarded immediately.</p>
          </div>
        )}
      </div>
    </div>
  )
}

function StatBox({ label, value, color }: { label: string, value: string, color: string }) {
  const colors: Record<string, string> = {
    red: 'text-red-400 bg-red-950/30 border-red-800',
    orange: 'text-orange-400 bg-orange-950/30 border-orange-800',
    yellow: 'text-yellow-400 bg-yellow-950/30 border-yellow-800',
  }
  return (
    <div className={`rounded-xl border p-4 text-center ${colors[color]}`}>
      <div className="text-2xl font-bold">{value}</div>
      <div className="text-xs mt-1 opacity-70">{label}</div>
    </div>
  )
}

interface ScanResult {
  email: string
  riskScore: number
  brokerCount: number
  breachCount: number
  commonCrawlHits: number
  dataTypes: string[]
  urgentActions: string[]
}
