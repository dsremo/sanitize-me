'use client'
import { useState, useEffect, useRef } from 'react'
import {
  Phone, Loader, CheckCircle, XCircle, AlertTriangle,
  ExternalLink, Trash2, Shield, Globe, Database,
  ChevronDown, ChevronUp, Clock, RefreshCw, Signal,
  User, Wifi
} from 'lucide-react'

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface PhoneResult {
  source: string
  service: string
  status: string
  evidence: string
  profile_url: string
  delete_url: string
  delete_guide: string
  details: Record<string, unknown>
}

interface DeletionStep {
  step: number
  action: string
  url?: string
  note?: string
  priority: string
}

interface PhoneScanResult {
  phone: string
  e164: string
  national: string
  country: string
  country_code: string
  carrier_name: string
  line_type: string
  location: string
  timezones: string[]
  spam_score: number
  spam_reports: number
  is_spam: boolean
  found: PhoneResult[]
  possible: PhoneResult[]
  breaches: Array<{ name: string; source: string; date?: string; data_classes?: string[] }>
  truecaller_name: string
  truecaller_tags: string[]
  deletion_guide: DeletionStep[]
  risk_score: number
  scan_duration_seconds: number
  total_checked: number
}

const STATUS_COLORS: Record<string, string> = {
  FOUND: 'text-red-300 bg-red-900/30 border-red-800',
  BREACH: 'text-red-300 bg-red-900/30 border-red-800',
  POSSIBLE: 'text-yellow-300 bg-yellow-900/30 border-yellow-800',
  INFO: 'text-blue-300 bg-blue-900/30 border-blue-800',
}

const PRIORITY_COLORS: Record<string, string> = {
  critical: 'text-red-400',
  high: 'text-orange-400',
  medium: 'text-yellow-400',
  low: 'text-gray-400',
}

function riskColor(score: number) {
  if (score >= 70) return 'text-red-400'
  if (score >= 40) return 'text-yellow-400'
  return 'text-green-400'
}

function riskBg(score: number) {
  if (score >= 70) return 'bg-red-950/30 border-red-800'
  if (score >= 40) return 'bg-yellow-950/30 border-yellow-800'
  return 'bg-green-950/30 border-green-800'
}

function riskLabel(score: number) {
  if (score >= 70) return 'HIGH RISK — Immediate action required'
  if (score >= 40) return 'MEDIUM RISK — Action recommended'
  return 'LOW RISK — Phone appears clean'
}

export default function PhoneDiscoveryPage() {
  const [phone, setPhone] = useState('')
  const [loading, setLoading] = useState(false)
  const [polling, setPolling] = useState(false)
  const [result, setResult] = useState<PhoneScanResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const [expandedFound, setExpandedFound] = useState<Set<string>>(new Set())
  const [expandedPossible, setExpandedPossible] = useState(false)
  const [expandedDeletion, setExpandedDeletion] = useState(true)
  const pollRef = useRef<NodeJS.Timeout | null>(null)
  const timerRef = useRef<NodeJS.Timeout | null>(null)

  useEffect(() => {
    return () => {
      if (pollRef.current) clearInterval(pollRef.current)
      if (timerRef.current) clearInterval(timerRef.current)
    }
  }, [])

  const startScan = async () => {
    const cleaned = phone.replace(/\s+/g, '').replace(/^0/, '+91')
    if (cleaned.length < 7) return
    setLoading(true)
    setResult(null)
    setError(null)
    setElapsed(0)

    try {
      const resp = await fetch(`${API_BASE}/api/phone/scan`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ phone: cleaned })
      })

      if (!resp.ok) {
        const err = await resp.json()
        throw new Error(err.detail || 'Failed to start scan')
      }

      const data = await resp.json()
      setLoading(false)
      setPolling(true)

      timerRef.current = setInterval(() => setElapsed(e => e + 1), 1000)

      pollRef.current = setInterval(async () => {
        try {
          const r = await fetch(`${API_BASE}/api/phone/scan/${data.job_id}`)
          const status = await r.json()
          if (status.status === 'complete') {
            clearInterval(pollRef.current!)
            clearInterval(timerRef.current!)
            setPolling(false)
            setResult(status.result)
          } else if (status.status === 'error') {
            clearInterval(pollRef.current!)
            clearInterval(timerRef.current!)
            setPolling(false)
            setError(status.error || 'Scan failed')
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

  const toggleFound = (key: string) => {
    setExpandedFound(prev => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  return (
    <div className="min-h-screen bg-gray-950 text-white">
      <div className="max-w-3xl mx-auto px-6 py-14">

        {/* Header */}
        <div className="text-center mb-10">
          <div className="inline-flex items-center justify-center w-16 h-16 bg-green-900/30 border border-green-700 rounded-2xl mb-4">
            <Phone className="w-8 h-8 text-green-400" />
          </div>
          <h1 className="text-3xl font-bold mb-2">Phone Number Discovery</h1>
          <p className="text-gray-400 max-w-xl mx-auto">
            Find what's publicly linked to your phone number — carrier info, social accounts,
            spam databases, data brokers, and breach exposure.
          </p>
        </div>

        {/* Input */}
        <div className="flex gap-3 mb-6">
          <input
            type="tel"
            className="flex-1 bg-gray-900 border border-gray-700 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-green-500"
            placeholder="+91 98765 43210 or 8233348690"
            value={phone}
            onChange={e => setPhone(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && !loading && !polling && startScan()}
            disabled={loading || polling}
          />
          <button
            onClick={startScan}
            disabled={loading || polling || phone.trim().length < 7}
            className="bg-green-600 hover:bg-green-700 disabled:opacity-50 text-white px-6 py-3 rounded-xl font-semibold flex items-center gap-2 transition-colors"
          >
            {(loading || polling) ? <Loader className="w-4 h-4 animate-spin" /> : <Phone className="w-4 h-4" />}
            {loading ? 'Starting...' : polling ? 'Scanning...' : 'Find Exposure'}
          </button>
        </div>

        {/* Scanning Progress */}
        {polling && (
          <div className="bg-gray-900 border border-gray-700 rounded-2xl p-6 mb-6 text-center">
            <Loader className="w-10 h-10 animate-spin text-green-400 mx-auto mb-3" />
            <p className="font-semibold mb-1">Scanning phone number...</p>
            <p className="text-gray-400 text-sm mb-4">
              Checking carrier info, spam databases, social probes, data brokers, and breach records.
            </p>
            <div className="flex items-center justify-center gap-2 text-sm text-gray-500">
              <Clock className="w-4 h-4" />
              <span>{elapsed}s elapsed</span>
            </div>
            <div className="mt-4 h-1.5 bg-gray-800 rounded-full overflow-hidden">
              <div
                className="h-full bg-green-600 rounded-full transition-all duration-1000"
                style={{ width: `${Math.min((elapsed / 30) * 100, 90)}%` }}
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

            {/* Risk Score + Carrier Card */}
            <div className={`rounded-2xl border p-5 ${riskBg(result.risk_score)}`}>
              <div className="flex items-start justify-between gap-4 mb-4">
                <div>
                  <h2 className="font-bold text-lg mb-1">Phone Risk Score</h2>
                  <p className="text-sm text-gray-400">{riskLabel(result.risk_score)}</p>
                </div>
                <span className={`text-5xl font-bold ${riskColor(result.risk_score)}`}>
                  {result.risk_score}<span className="text-2xl">/100</span>
                </span>
              </div>

              {/* Carrier info grid */}
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 mt-2">
                {result.e164 && (
                  <InfoChip icon={<Phone className="w-3.5 h-3.5" />} label="Number" value={result.e164} />
                )}
                {result.carrier_name && (
                  <InfoChip icon={<Signal className="w-3.5 h-3.5" />} label="Carrier" value={result.carrier_name} />
                )}
                {result.line_type && (
                  <InfoChip icon={<Wifi className="w-3.5 h-3.5" />} label="Line Type" value={result.line_type} />
                )}
                {result.country && (
                  <InfoChip icon={<Globe className="w-3.5 h-3.5" />} label="Country" value={result.country} />
                )}
                {result.location && (
                  <InfoChip icon={<Globe className="w-3.5 h-3.5" />} label="Location" value={result.location} />
                )}
                {result.truecaller_name && (
                  <InfoChip icon={<User className="w-3.5 h-3.5" />} label="Name (Truecaller)" value={result.truecaller_name} highlight />
                )}
              </div>

              {result.truecaller_tags.length > 0 && (
                <div className="flex flex-wrap gap-1 mt-3">
                  {result.truecaller_tags.map(tag => (
                    <span key={tag} className="text-xs bg-orange-900/40 border border-orange-800 text-orange-300 px-2 py-0.5 rounded-full">{tag}</span>
                  ))}
                </div>
              )}
            </div>

            {/* Stats row */}
            <div className="grid grid-cols-4 gap-3">
              <StatBox icon={<AlertTriangle className="w-5 h-5 text-red-400" />} label="Accounts Found" value={result.found.length} color="red" />
              <StatBox icon={<Database className="w-5 h-5 text-yellow-400" />} label="Possible" value={result.possible.length} color="yellow" />
              <StatBox icon={<Shield className="w-5 h-5 text-orange-400" />} label="Breaches" value={result.breaches.length} color="orange" />
              <StatBox icon={<Globe className="w-5 h-5 text-blue-400" />} label="Sites Checked" value={result.total_checked} color="blue" />
            </div>

            {/* Spam warning */}
            {result.is_spam && (
              <div className="bg-red-950/40 border border-red-700 rounded-2xl p-4 flex items-start gap-3">
                <AlertTriangle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-red-300">Number flagged as spam</p>
                  <p className="text-sm text-gray-400 mt-1">
                    Spam score: {result.spam_score}/100 — {result.spam_reports} reports found in spam databases.
                  </p>
                </div>
              </div>
            )}

            {/* Breaches */}
            {result.breaches.length > 0 && (
              <section>
                <div className="bg-red-950/40 border border-red-700 rounded-2xl p-5">
                  <h2 className="font-bold text-lg mb-1 flex items-center gap-2 text-red-300">
                    <AlertTriangle className="w-5 h-5" />
                    Phone in {result.breaches.length} breach{result.breaches.length > 1 ? 'es' : ''}
                  </h2>
                  <div className="space-y-2 mt-3">
                    {result.breaches.map((b, i) => (
                      <div key={i} className="bg-red-900/20 border border-red-800/60 rounded-xl p-4">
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
                      </div>
                    ))}
                  </div>
                </div>
              </section>
            )}

            {/* Found accounts */}
            {result.found.length > 0 && (
              <section>
                <h2 className="font-bold text-lg mb-3 flex items-center gap-2">
                  <CheckCircle className="w-5 h-5 text-red-400" />
                  Accounts Linked ({result.found.length})
                </h2>
                <div className="space-y-2">
                  {result.found.map((item, idx) => {
                    const key = `${item.service}-${idx}`
                    const isOpen = expandedFound.has(key)
                    return (
                      <div key={key} className="bg-gray-900 border border-gray-700 rounded-xl overflow-hidden">
                        <button
                          className="w-full flex items-center justify-between p-4 text-left hover:bg-gray-800/50 transition-colors"
                          onClick={() => toggleFound(key)}
                        >
                          <div className="flex items-center gap-3">
                            <span className={`text-xs px-2 py-0.5 rounded-full border font-medium ${STATUS_COLORS[item.status] || STATUS_COLORS.POSSIBLE}`}>
                              {item.status}
                            </span>
                            <div>
                              <p className="font-semibold">{item.service}</p>
                              <p className="text-xs text-gray-400">{item.evidence}</p>
                            </div>
                          </div>
                          {isOpen ? <ChevronUp className="w-4 h-4 text-gray-400" /> : <ChevronDown className="w-4 h-4 text-gray-400" />}
                        </button>
                        {isOpen && (
                          <div className="px-4 pb-4 border-t border-gray-800 pt-3 space-y-3">
                            {item.delete_guide && (
                              <p className="text-sm text-gray-300">{item.delete_guide}</p>
                            )}
                            <div className="flex flex-wrap gap-2">
                              {item.profile_url && (
                                <a href={item.profile_url} target="_blank" rel="noopener noreferrer"
                                  className="flex items-center gap-1.5 text-xs bg-gray-800 hover:bg-gray-700 border border-gray-700 px-3 py-1.5 rounded-lg transition-colors">
                                  <ExternalLink className="w-3 h-3" /> View
                                </a>
                              )}
                              {item.delete_url && (
                                <a href={item.delete_url} target="_blank" rel="noopener noreferrer"
                                  className="flex items-center gap-1.5 text-xs bg-red-900/40 hover:bg-red-900/60 border border-red-800 text-red-300 px-3 py-1.5 rounded-lg transition-colors">
                                  <Trash2 className="w-3 h-3" /> Remove
                                </a>
                              )}
                            </div>
                            <p className="text-xs text-gray-600">Source: {item.source}</p>
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              </section>
            )}

            {/* Possible accounts */}
            {result.possible.length > 0 && (
              <section>
                <button
                  className="w-full flex items-center justify-between mb-3"
                  onClick={() => setExpandedPossible(b => !b)}
                >
                  <h2 className="font-bold text-lg flex items-center gap-2">
                    <Database className="w-5 h-5 text-yellow-400" />
                    Data Broker Profiles ({result.possible.length})
                  </h2>
                  {expandedPossible ? <ChevronUp className="w-4 h-4 text-gray-400" /> : <ChevronDown className="w-4 h-4 text-gray-400" />}
                </button>

                {expandedPossible && (
                  <div className="space-y-2">
                    <p className="text-sm text-gray-400 mb-3">
                      These data brokers likely have a profile for your number. Click "Search" to verify and "Opt Out" to request removal.
                    </p>
                    {result.possible.map((item, idx) => (
                      <div key={idx} className="bg-gray-900 border border-gray-700 rounded-xl p-4 flex items-start justify-between gap-4">
                        <div className="flex-1">
                          <p className="font-semibold">{item.service}</p>
                          <p className="text-sm text-gray-400 mt-0.5">{item.delete_guide || item.evidence}</p>
                        </div>
                        <div className="flex gap-2 shrink-0">
                          {item.profile_url && (
                            <a href={item.profile_url} target="_blank" rel="noopener noreferrer"
                              className="text-xs bg-gray-800 hover:bg-gray-700 border border-gray-700 px-3 py-1.5 rounded-lg transition-colors flex items-center gap-1">
                              <ExternalLink className="w-3 h-3" /> Search
                            </a>
                          )}
                          {item.delete_url && (
                            <a href={item.delete_url} target="_blank" rel="noopener noreferrer"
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

            {/* Deletion Guide */}
            {result.deletion_guide.length > 0 && (
              <section>
                <button
                  className="w-full flex items-center justify-between mb-3"
                  onClick={() => setExpandedDeletion(b => !b)}
                >
                  <h2 className="font-bold text-lg flex items-center gap-2">
                    <Shield className="w-5 h-5 text-purple-400" />
                    Step-by-Step Removal Guide ({result.deletion_guide.length} steps)
                  </h2>
                  {expandedDeletion ? <ChevronUp className="w-4 h-4 text-gray-400" /> : <ChevronDown className="w-4 h-4 text-gray-400" />}
                </button>

                {expandedDeletion && (
                  <div className="space-y-2">
                    {result.deletion_guide.map(step => (
                      <div key={step.step} className="bg-gray-900 border border-gray-700 rounded-xl p-4">
                        <div className="flex items-start gap-3">
                          <span className={`shrink-0 w-7 h-7 rounded-full bg-gray-800 border border-gray-700 flex items-center justify-center text-sm font-bold ${PRIORITY_COLORS[step.priority] || 'text-gray-400'}`}>
                            {step.step}
                          </span>
                          <div className="flex-1">
                            <p className="font-semibold">{step.action}</p>
                            {step.note && <p className="text-sm text-gray-400 mt-1">{step.note}</p>}
                            {step.url && (
                              <a href={step.url} target="_blank" rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 mt-2 text-xs bg-purple-900/30 hover:bg-purple-900/50 border border-purple-800 text-purple-300 px-3 py-1.5 rounded-lg transition-colors">
                                <ExternalLink className="w-3 h-3" /> Go there
                              </a>
                            )}
                          </div>
                          <span className={`text-xs font-medium shrink-0 ${PRIORITY_COLORS[step.priority] || 'text-gray-500'}`}>
                            {step.priority}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            )}

            {result.found.length === 0 && result.breaches.length === 0 && (
              <div className="bg-green-950/30 border border-green-800 rounded-2xl p-5 flex items-center gap-3">
                <Shield className="w-6 h-6 text-green-400 shrink-0" />
                <div>
                  <p className="font-semibold text-green-300">No exposures detected</p>
                  <p className="text-sm text-gray-400 mt-1">
                    Your number wasn't found in breach databases or social platform probes.
                    {result.possible.length > 0 && ` However, ${result.possible.length} data brokers may still hold your profile — check the list above.`}
                  </p>
                </div>
              </div>
            )}

            {/* Scan meta */}
            <div className="flex items-center justify-between text-xs text-gray-600 pt-2">
              <span>{result.total_checked} sources checked in {result.scan_duration_seconds.toFixed(1)}s</span>
              <button
                onClick={startScan}
                className="flex items-center gap-1 text-gray-500 hover:text-gray-300 transition-colors"
              >
                <RefreshCw className="w-3 h-3" /> Re-scan
              </button>
            </div>

            {/* Pro upsell */}
            <div className="bg-green-950/30 border border-green-800 rounded-2xl p-6 text-center">
              <h3 className="font-bold text-lg mb-2">Remove Your Phone from All Databases</h3>
              <p className="text-gray-400 text-sm mb-4">
                SanitizeMe Pro automatically submits opt-out requests to all data brokers,
                DND registration, and sends legal removal notices under DPDP/GDPR.
              </p>
              <div className="flex gap-3 justify-center">
                <button onClick={() => window.location.href = '/pricing'}
                  className="bg-green-600 hover:bg-green-700 text-white px-6 py-2.5 rounded-xl font-semibold text-sm transition-colors">
                  Start Pro — ₹299/month
                </button>
              </div>
            </div>

          </div>
        )}

        {/* Info boxes when idle */}
        {!loading && !polling && !result && !error && (
          <div className="grid grid-cols-3 gap-4 mt-8">
            {[
              { icon: '📡', label: 'Carrier lookup', desc: 'Offline detection via phonenumbers' },
              { icon: '🔍', label: 'Spam databases', desc: 'SpamCalls, 800notes, CallerSmart' },
              { icon: '🗄️', label: '12+ data brokers', desc: 'Whitepages, Spokeo, BeenVerified...' },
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

function InfoChip({
  icon, label, value, highlight
}: {
  icon: React.ReactNode
  label: string
  value: string
  highlight?: boolean
}) {
  return (
    <div className={`rounded-lg border px-3 py-2 text-sm ${highlight ? 'border-orange-700 bg-orange-900/20' : 'border-gray-700 bg-gray-900/60'}`}>
      <div className="flex items-center gap-1.5 text-gray-400 text-xs mb-0.5">
        {icon}
        <span>{label}</span>
      </div>
      <p className={`font-semibold truncate ${highlight ? 'text-orange-300' : 'text-white'}`}>{value}</p>
    </div>
  )
}

function StatBox({
  icon, label, value, color
}: {
  icon: React.ReactNode
  label: string
  value: number
  color: 'red' | 'orange' | 'yellow' | 'blue'
}) {
  const colors = {
    red: 'bg-red-950/30 border-red-800',
    orange: 'bg-orange-950/30 border-orange-800',
    yellow: 'bg-yellow-950/30 border-yellow-800',
    blue: 'bg-blue-950/30 border-blue-800',
  }
  return (
    <div className={`rounded-xl border p-4 text-center ${colors[color]}`}>
      <div className="flex justify-center mb-1">{icon}</div>
      <div className="text-2xl font-bold">{value}</div>
      <div className="text-xs mt-1 text-gray-400">{label}</div>
    </div>
  )
}
