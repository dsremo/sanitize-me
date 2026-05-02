'use client'
import { useState, useEffect, useRef } from 'react'
import {
  Search, Loader, CheckCircle, XCircle, AlertTriangle,
  ExternalLink, Trash2, Shield, Globe, Database, Eye,
  ChevronDown, ChevronUp, Clock, RefreshCw
} from 'lucide-react'

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface FoundAccount {
  service: string
  category: string
  status: string
  evidence: string
  profile_url: string | null
  delete_url: string | null
  delete_difficulty: string
  delete_guide: string
  source: string
}

interface DataBroker {
  service: string
  search_url: string | null
  delete_url: string | null
  difficulty: string
  guide: string
}

interface GoogleGuide {
  title: string
  url: string
  description: string
  category: string
}

interface Breach {
  name: string
  source: string
  date?: string
  data_classes?: string[]
  pwn_count?: number
}

interface ScanResult {
  status: 'complete'
  email: string
  scan_duration_seconds: number
  total_sites_checked: number
  summary: Record<string, number>
  found_accounts: FoundAccount[]
  data_brokers: DataBroker[]
  google_guide: GoogleGuide[]
  breaches: Breach[]
}

const DIFFICULTY_COLORS: Record<string, string> = {
  easy: 'text-green-400 bg-green-900/30 border-green-800',
  medium: 'text-yellow-400 bg-yellow-900/30 border-yellow-800',
  hard: 'text-orange-400 bg-orange-900/30 border-orange-800',
  impossible: 'text-red-400 bg-red-900/30 border-red-800',
}

const CATEGORY_ICONS: Record<string, string> = {
  social: '👥',
  email_hosting: '📧',
  music: '🎵',
  shopping: '🛒',
  gaming: '🎮',
  developer: '💻',
  finance: '💳',
  data_broker: '🗄️',
  other: '🔗',
}

export default function DiscoveryPage() {
  const [email, setEmail] = useState('')
  const [loading, setLoading] = useState(false)
  const [polling, setPolling] = useState(false)
  const [jobId, setJobId] = useState<string | null>(null)
  const [result, setResult] = useState<ScanResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [expandedAccounts, setExpandedAccounts] = useState<Set<string>>(new Set())
  const [expandedBrokers, setExpandedBrokers] = useState(false)
  const [expandedGoogle, setExpandedGoogle] = useState(true)
  const [elapsed, setElapsed] = useState(0)
  const pollRef = useRef<NodeJS.Timeout | null>(null)
  const timerRef = useRef<NodeJS.Timeout | null>(null)

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (pollRef.current) clearInterval(pollRef.current)
      if (timerRef.current) clearInterval(timerRef.current)
    }
  }, [])

  const startScan = async () => {
    if (!email.includes('@')) return
    setLoading(true)
    setResult(null)
    setError(null)
    setJobId(null)
    setElapsed(0)

    try {
      const resp = await fetch(`${API_BASE}/api/discovery/scan`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email })
      })

      if (!resp.ok) {
        const err = await resp.json()
        throw new Error(err.detail || 'Failed to start scan')
      }

      const data = await resp.json()
      setJobId(data.job_id)
      setLoading(false)
      setPolling(true)

      // Start elapsed timer
      timerRef.current = setInterval(() => setElapsed(e => e + 1), 1000)

      // Poll for results
      pollRef.current = setInterval(async () => {
        try {
          const r = await fetch(`${API_BASE}/api/discovery/scan/${data.job_id}`)
          const status = await r.json()

          if (status.status === 'complete') {
            clearInterval(pollRef.current!)
            clearInterval(timerRef.current!)
            setPolling(false)
            setResult(status)
          } else if (status.status === 'error') {
            clearInterval(pollRef.current!)
            clearInterval(timerRef.current!)
            setPolling(false)
            setError(status.message)
          }
        } catch {
          // keep polling
        }
      }, 3000)
    } catch (e: unknown) {
      setLoading(false)
      setError(e instanceof Error ? e.message : 'Unknown error')
    }
  }

  const toggleAccount = (service: string) => {
    setExpandedAccounts(prev => {
      const next = new Set(prev)
      if (next.has(service)) next.delete(service)
      else next.add(service)
      return next
    })
  }

  const difficultyBadge = (d: string) => (
    <span className={`text-xs px-2 py-0.5 rounded-full border font-medium ${DIFFICULTY_COLORS[d] || DIFFICULTY_COLORS.medium}`}>
      {d.toUpperCase()}
    </span>
  )

  return (
    <div className="min-h-screen bg-gray-950 text-white">
      <div className="max-w-3xl mx-auto px-6 py-14">

        {/* Header */}
        <div className="text-center mb-10">
          <div className="inline-flex items-center justify-center w-16 h-16 bg-purple-900/30 border border-purple-700 rounded-2xl mb-4">
            <Eye className="w-8 h-8 text-purple-400" />
          </div>
          <h1 className="text-3xl font-bold mb-2">Account Discovery</h1>
          <p className="text-gray-400 max-w-xl mx-auto">
            Find every account, data broker profile, and exposure tied to your email.
            We check 120+ sites automatically and give you direct deletion links.
          </p>
        </div>

        {/* Input */}
        <div className="flex gap-3 mb-6">
          <input
            type="email"
            className="flex-1 bg-gray-900 border border-gray-700 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-purple-500"
            placeholder="your@email.com"
            value={email}
            onChange={e => setEmail(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && !loading && !polling && startScan()}
            disabled={loading || polling}
          />
          <button
            onClick={startScan}
            disabled={loading || polling || !email.includes('@')}
            className="bg-purple-600 hover:bg-purple-700 disabled:opacity-50 text-white px-6 py-3 rounded-xl font-semibold flex items-center gap-2 transition-colors"
          >
            {(loading || polling) ? <Loader className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
            {loading ? 'Starting...' : polling ? 'Scanning...' : 'Find Accounts'}
          </button>
        </div>

        {/* Scanning Progress */}
        {polling && (
          <div className="bg-gray-900 border border-gray-700 rounded-2xl p-6 mb-6 text-center">
            <Loader className="w-10 h-10 animate-spin text-purple-400 mx-auto mb-3" />
            <p className="font-semibold mb-1">Scanning 120+ sites...</p>
            <p className="text-gray-400 text-sm mb-4">
              Checking social networks, developer tools, shopping sites, data brokers, and more.
            </p>
            <div className="flex items-center justify-center gap-2 text-sm text-gray-500">
              <Clock className="w-4 h-4" />
              <span>{elapsed}s elapsed — holehe checks ~120 sites (takes 60–120s)</span>
            </div>
            <div className="mt-4 h-1.5 bg-gray-800 rounded-full overflow-hidden">
              <div
                className="h-full bg-purple-600 rounded-full transition-all duration-1000"
                style={{ width: `${Math.min((elapsed / 90) * 100, 95)}%` }}
              />
            </div>
          </div>
        )}

        {/* Error */}
        {error && (
          <div className="bg-red-950/40 border border-red-800 rounded-2xl p-4 mb-6 flex items-start gap-3">
            <XCircle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold text-red-300">Scan failed</p>
              <p className="text-sm text-gray-400 mt-1">{error}</p>
              <p className="text-xs text-gray-600 mt-2">Make sure the backend is running: <code>uvicorn main:app --reload</code></p>
            </div>
          </div>
        )}

        {/* Results */}
        {result && (
          <div className="space-y-5">

            {/* Summary bar */}
            <div className="bg-gray-900 border border-gray-700 rounded-2xl p-5">
              <div className="flex items-center justify-between mb-4">
                <h2 className="font-bold text-lg">Scan Complete</h2>
                <div className="flex items-center gap-2 text-sm text-gray-400">
                  <Clock className="w-4 h-4" />
                  {result.scan_duration_seconds.toFixed(1)}s · {result.total_sites_checked} sites
                </div>
              </div>
              <div className="grid grid-cols-4 gap-3">
                <SummaryBox
                  icon={<AlertTriangle className="w-5 h-5 text-red-400" />}
                  label="Data Breaches"
                  value={result.breaches.length}
                  color="red"
                />
                <SummaryBox
                  icon={<CheckCircle className="w-5 h-5 text-orange-400" />}
                  label="Accounts Found"
                  value={result.found_accounts.length}
                  color="orange"
                />
                <SummaryBox
                  icon={<Database className="w-5 h-5 text-yellow-400" />}
                  label="Data Brokers"
                  value={result.data_brokers.length}
                  color="yellow"
                />
                <SummaryBox
                  icon={<Globe className="w-5 h-5 text-blue-400" />}
                  label="Google Risks"
                  value={result.google_guide.length}
                  color="blue"
                />
              </div>
            </div>

            {/* BREACHES — most critical, shown first */}
            {result.breaches.length > 0 && (
              <section>
                <div className="bg-red-950/40 border border-red-700 rounded-2xl p-5">
                  <h2 className="font-bold text-lg mb-1 flex items-center gap-2 text-red-300">
                    <AlertTriangle className="w-5 h-5" />
                    Your data was leaked in {result.breaches.length} breach{result.breaches.length > 1 ? 'es' : ''}
                  </h2>
                  <p className="text-sm text-gray-400 mb-4">
                    These companies lost your personal data. Passwords, addresses, and phone numbers from these breaches are being sold on the dark web.
                  </p>
                  <div className="space-y-2">
                    {result.breaches.map((b, i) => (
                      <div key={i} className="bg-red-900/20 border border-red-800/60 rounded-xl p-4 flex items-start justify-between gap-3">
                        <div className="flex-1">
                          <div className="flex items-center gap-2 mb-1">
                            <span className="font-bold text-red-200">{b.name}</span>
                            {b.date && <span className="text-xs text-gray-500 bg-gray-800 px-2 py-0.5 rounded-full">{b.date}</span>}
                            <span className="text-xs text-gray-600">via {b.source}</span>
                          </div>
                          {b.data_classes && b.data_classes.length > 0 && (
                            <div className="flex flex-wrap gap-1 mt-1">
                              {b.data_classes.map(d => (
                                <span key={d} className="text-xs bg-red-900/40 border border-red-800 text-red-300 px-2 py-0.5 rounded-full">{d}</span>
                              ))}
                            </div>
                          )}
                          {(!b.data_classes || b.data_classes.length === 0) && (
                            <p className="text-xs text-gray-500">Email, name, phone, address — typical for this breach</p>
                          )}
                        </div>
                        <AlertTriangle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
                      </div>
                    ))}
                  </div>
                  <div className="mt-4 p-3 bg-yellow-900/20 border border-yellow-800/50 rounded-xl">
                    <p className="text-xs text-yellow-300 font-semibold mb-1">Immediate actions required:</p>
                    <ul className="text-xs text-gray-400 space-y-1">
                      <li>→ Change your password on any site where you used the same password</li>
                      <li>→ Enable 2-factor authentication on email, banking, and payment apps</li>
                      <li>→ Watch for phishing emails that use your real name/address from these leaks</li>
                    </ul>
                  </div>
                </div>
              </section>
            )}

            {result.breaches.length === 0 && (
              <div className="bg-green-950/30 border border-green-800 rounded-2xl p-4 flex items-center gap-3">
                <Shield className="w-5 h-5 text-green-400 shrink-0" />
                <p className="text-sm text-green-300">No data breaches found across XposedOrNot, LeakCheck, and HIBP databases.</p>
              </div>
            )}

            {/* Found Accounts */}
            {result.found_accounts.length > 0 && (
              <section>
                <h2 className="font-bold text-lg mb-3 flex items-center gap-2">
                  <CheckCircle className="w-5 h-5 text-red-400" />
                  Accounts Found ({result.found_accounts.filter(a => a.status === 'FOUND').length} confirmed
                  {result.found_accounts.filter(a => a.status === 'POSSIBLE').length > 0
                    ? `, ${result.found_accounts.filter(a => a.status === 'POSSIBLE').length} possible`
                    : ''})
                </h2>
                <div className="space-y-2">
                  {result.found_accounts.map((account, idx) => (
                    <div key={`${account.service}-${idx}`} className="bg-gray-900 border border-gray-700 rounded-xl overflow-hidden">
                      <button
                        className="w-full flex items-center justify-between p-4 text-left hover:bg-gray-800/50 transition-colors"
                        onClick={() => toggleAccount(`${account.service}-${idx}`)}
                      >
                        <div className="flex items-center gap-3">
                          <span className="text-xl">{CATEGORY_ICONS[account.category] || '🔗'}</span>
                          <div>
                            <div className="flex items-center gap-2">
                              <p className="font-semibold">{account.service}</p>
                              {account.status === 'FOUND'
                                ? <span className="text-xs px-1.5 py-0.5 rounded bg-red-900/40 border border-red-700 text-red-300 font-medium">FOUND</span>
                                : <span className="text-xs px-1.5 py-0.5 rounded bg-yellow-900/30 border border-yellow-700 text-yellow-400 font-medium">POSSIBLE</span>}
                            </div>
                            <p className="text-xs text-gray-400">{account.evidence}</p>
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          {difficultyBadge(account.delete_difficulty)}
                          {expandedAccounts.has(`${account.service}-${idx}`)
                            ? <ChevronUp className="w-4 h-4 text-gray-400" />
                            : <ChevronDown className="w-4 h-4 text-gray-400" />}
                        </div>
                      </button>

                      {expandedAccounts.has(`${account.service}-${idx}`) && (
                        <div className="px-4 pb-4 border-t border-gray-800 pt-3 space-y-3">
                          {account.status === 'POSSIBLE' && (
                            <p className="text-xs text-yellow-400 bg-yellow-900/20 border border-yellow-800/50 rounded-lg px-3 py-2">
                              Not confirmed — probe couldn&apos;t verify account existence, but deletion guide applies if you do have an account here.
                            </p>
                          )}
                          <p className="text-sm text-gray-300">{account.delete_guide}</p>
                          <div className="flex flex-wrap gap-2">
                            {account.profile_url && (
                              <a href={account.profile_url} target="_blank" rel="noopener noreferrer"
                                className="flex items-center gap-1.5 text-xs bg-gray-800 hover:bg-gray-700 border border-gray-700 px-3 py-1.5 rounded-lg transition-colors">
                                <ExternalLink className="w-3 h-3" /> View Profile
                              </a>
                            )}
                            {account.delete_url && (
                              <a href={account.delete_url} target="_blank" rel="noopener noreferrer"
                                className="flex items-center gap-1.5 text-xs bg-red-900/40 hover:bg-red-900/60 border border-red-800 text-red-300 px-3 py-1.5 rounded-lg transition-colors">
                                <Trash2 className="w-3 h-3" /> Delete Account
                              </a>
                            )}
                          </div>
                          <p className="text-xs text-gray-600">Source: {account.source}</p>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            )}

            {result.found_accounts.length === 0 && (
              <div className="bg-green-950/30 border border-green-800 rounded-2xl p-5 flex items-center gap-3">
                <Shield className="w-6 h-6 text-green-400 shrink-0" />
                <div>
                  <p className="font-semibold text-green-300">No accounts detected on 120+ sites</p>
                  <p className="text-sm text-gray-400 mt-1">
                    holehe found no registrations. Check data brokers and Google guide below.
                  </p>
                </div>
              </div>
            )}

            {/* Data Brokers */}
            {result.data_brokers.length > 0 && (
              <section>
                <button
                  className="w-full flex items-center justify-between mb-3"
                  onClick={() => setExpandedBrokers(b => !b)}
                >
                  <h2 className="font-bold text-lg flex items-center gap-2">
                    <Database className="w-5 h-5 text-orange-400" />
                    Data Brokers to Opt Out ({result.data_brokers.length})
                  </h2>
                  {expandedBrokers ? <ChevronUp className="w-4 h-4 text-gray-400" /> : <ChevronDown className="w-4 h-4 text-gray-400" />}
                </button>

                {expandedBrokers && (
                  <div className="space-y-2">
                    <p className="text-sm text-gray-400 mb-3">
                      These brokers likely have your data. Click "Opt Out" to go directly to their removal page.
                    </p>
                    {result.data_brokers.map(broker => (
                      <div key={broker.service} className="bg-gray-900 border border-gray-700 rounded-xl p-4 flex items-start justify-between gap-4">
                        <div className="flex-1">
                          <div className="flex items-center gap-2 mb-1">
                            <p className="font-semibold">{broker.service}</p>
                            {difficultyBadge(broker.difficulty)}
                          </div>
                          <p className="text-sm text-gray-400">{broker.guide}</p>
                        </div>
                        <div className="flex gap-2 shrink-0">
                          {broker.search_url && (
                            <a href={broker.search_url} target="_blank" rel="noopener noreferrer"
                              className="text-xs bg-gray-800 hover:bg-gray-700 border border-gray-700 px-3 py-1.5 rounded-lg transition-colors flex items-center gap-1">
                              <Search className="w-3 h-3" /> Search
                            </a>
                          )}
                          {broker.delete_url && (
                            <a href={broker.delete_url} target="_blank" rel="noopener noreferrer"
                              className="text-xs bg-orange-900/40 hover:bg-orange-900/60 border border-orange-800 text-orange-300 px-3 py-1.5 rounded-lg transition-colors flex items-center gap-1">
                              <Trash2 className="w-3 h-3" /> Opt Out
                            </a>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            )}

            {/* Google Account Guide */}
            {result.google_guide.length > 0 && (
              <section>
                <button
                  className="w-full flex items-center justify-between mb-3"
                  onClick={() => setExpandedGoogle(b => !b)}
                >
                  <h2 className="font-bold text-lg flex items-center gap-2">
                    <Globe className="w-5 h-5 text-blue-400" />
                    Google Account Audit ({result.google_guide.length} areas)
                  </h2>
                  {expandedGoogle ? <ChevronUp className="w-4 h-4 text-gray-400" /> : <ChevronDown className="w-4 h-4 text-gray-400" />}
                </button>

                {expandedGoogle && (
                  <div className="space-y-2">
                    <p className="text-sm text-gray-400 mb-3">
                      Direct links to audit and clean your Google account exposure.
                    </p>
                    {result.google_guide.map(item => (
                      <a
                        key={item.title}
                        href={item.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="block bg-gray-900 hover:bg-gray-800/80 border border-gray-700 rounded-xl p-4 transition-colors group"
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex-1">
                            <p className="font-semibold group-hover:text-blue-300 transition-colors">{item.title}</p>
                            <p className="text-sm text-gray-400 mt-0.5">{item.description}</p>
                            <span className="inline-block mt-2 text-xs bg-blue-900/30 border border-blue-800 text-blue-300 px-2 py-0.5 rounded-full">
                              {item.category}
                            </span>
                          </div>
                          <ExternalLink className="w-4 h-4 text-gray-500 group-hover:text-blue-400 shrink-0 mt-1 transition-colors" />
                        </div>
                      </a>
                    ))}
                  </div>
                )}
              </section>
            )}

            {/* Pro Upsell */}
            <div className="bg-purple-950/40 border border-purple-700 rounded-2xl p-6 text-center">
              <h3 className="font-bold text-lg mb-2">Automate All Deletions</h3>
              <p className="text-gray-400 text-sm mb-4">
                SanitizeMe Pro automatically submits opt-out requests to all data brokers,
                monitors for re-ingestion every 30 days, and sends legal enforcement letters.
              </p>
              <div className="flex gap-3 justify-center">
                <button onClick={() => window.location.href = '/pricing'}
                  className="bg-purple-600 hover:bg-purple-700 text-white px-6 py-2.5 rounded-xl font-semibold text-sm transition-colors">
                  Start Pro — ₹299/month
                </button>
                <button onClick={startScan}
                  className="border border-gray-600 hover:border-gray-400 text-gray-300 px-4 py-2.5 rounded-xl text-sm flex items-center gap-1.5 transition-colors">
                  <RefreshCw className="w-3.5 h-3.5" /> Re-scan
                </button>
              </div>
            </div>

          </div>
        )}

        {/* Info boxes when idle */}
        {!loading && !polling && !result && !error && (
          <div className="grid grid-cols-3 gap-4 mt-8">
            {[
              { icon: '🔍', label: '850+ sources', desc: 'holehe + WhatsMyName + breach DBs' },
              { icon: '🚨', label: 'Breach detection', desc: 'XposedOrNot + LeakCheck + HIBP' },
              { icon: '🗑️', label: 'Direct delete links', desc: '2474 services in JustDeleteMe' },
            ].map(({ icon, label, desc }) => (
              <div key={label} className="bg-gray-900 border border-gray-800 rounded-xl p-4 text-center">
                <div className="text-2xl mb-2">{icon}</div>
                <p className="text-sm font-semibold">{label}</p>
                <p className="text-xs text-gray-500 mt-1">{desc}</p>
              </div>
            ))}
          </div>
        )}

      </div>
    </div>
  )
}

function SummaryBox({
  icon, label, value, color
}: {
  icon: React.ReactNode
  label: string
  value: number
  color: 'red' | 'orange' | 'yellow' | 'blue'
}) {
  const colors = {
    red: 'bg-red-950/30 border-red-800 text-red-400',
    orange: 'bg-orange-950/30 border-orange-800 text-orange-400',
    yellow: 'bg-yellow-950/30 border-yellow-800 text-yellow-400',
    blue: 'bg-blue-950/30 border-blue-800 text-blue-400',
  }
  return (
    <div className={`rounded-xl border p-4 text-center ${colors[color]}`}>
      <div className="flex justify-center mb-1">{icon}</div>
      <div className="text-2xl font-bold">{value}</div>
      <div className="text-xs mt-1 opacity-70">{label}</div>
    </div>
  )
}
