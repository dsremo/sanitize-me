'use client'
import { useState } from 'react'
import { AlertTriangle, CheckCircle, Key, Mail } from 'lucide-react'

export default function BreachPage() {
  const [email, setEmail]     = useState('')
  const [apiKey, setApiKey]   = useState('')
  const [password, setPassword] = useState('')
  const [emailResult, setEmailResult] = useState<any>(null)
  const [pwdResult, setPwdResult]     = useState<any>(null)
  const [loading, setLoading] = useState(false)

  const checkEmail = async () => {
    if (!email || !apiKey) return
    setLoading(true)
    const res = await fetch('http://localhost:8000/api/breach/check-email', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, hibp_api_key: apiKey })
    })
    setEmailResult(await res.json())
    setLoading(false)
  }

  const checkPassword = async () => {
    if (!password) return
    setLoading(true)
    const res = await fetch('http://localhost:8000/api/breach/check-password', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password })
    })
    setPwdResult(await res.json())
    setPassword('') // clear immediately
    setLoading(false)
  }

  return (
    <div>
      <h1 className="text-2xl font-bold mb-1">Breach Monitor</h1>
      <p className="text-gray-400 text-sm mb-6">Check if your credentials appear in known data breaches</p>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Email Check */}
        <div className="card">
          <div className="flex items-center gap-2 mb-4">
            <Mail className="w-5 h-5 text-blue-400" />
            <h2 className="font-semibold">Email Breach Check</h2>
          </div>
          <input className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm mb-3"
            placeholder="your@email.com" value={email} onChange={e => setEmail(e.target.value)} />
          <input className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm mb-3"
            placeholder="HIBP API key (haveibeenpwned.com)" value={apiKey} onChange={e => setApiKey(e.target.value)} />
          <button className="btn-primary w-full" onClick={checkEmail} disabled={loading}>
            {loading ? 'Checking...' : 'Check Email'}
          </button>

          {emailResult && (
            <div className={`mt-4 p-4 rounded-lg ${emailResult.breached ? 'bg-red-900/30 border border-red-800' : 'bg-green-900/30 border border-green-800'}`}>
              <div className="flex items-center gap-2 mb-2">
                {emailResult.breached
                  ? <AlertTriangle className="w-5 h-5 text-red-400" />
                  : <CheckCircle className="w-5 h-5 text-green-400" />}
                <span className="font-medium">
                  {emailResult.breached ? `Found in ${emailResult.breach_count} breaches!` : 'Not found in any breach'}
                </span>
              </div>
              {emailResult.breaches?.map((b: any) => (
                <div key={b.name} className="text-xs text-gray-300 mt-1 pl-7">
                  <span className="font-medium text-red-300">{b.name}</span> — {b.breach_date}
                  {b.data_classes?.length > 0 && <span className="text-gray-500"> ({b.data_classes.join(', ')})</span>}
                </div>
              ))}
              {emailResult.remediation?.length > 0 && (
                <div className="mt-3 pt-3 border-t border-gray-700">
                  <p className="text-xs font-medium text-yellow-400 mb-1">Recommended Actions:</p>
                  {emailResult.remediation.map((a: string) => (
                    <p key={a} className="text-xs text-gray-400 pl-2">• {a.replace(/_/g, ' ')}</p>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Password Check */}
        <div className="card">
          <div className="flex items-center gap-2 mb-4">
            <Key className="w-5 h-5 text-yellow-400" />
            <h2 className="font-semibold">Password Exposure Check</h2>
          </div>
          <p className="text-xs text-gray-500 mb-3">
            Uses k-anonymity — only 5 characters of the SHA-1 hash are sent. Your password is never transmitted.
          </p>
          <input type="password"
            className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm mb-3"
            placeholder="Password to check" value={password} onChange={e => setPassword(e.target.value)} />
          <button className="btn-primary w-full" onClick={checkPassword} disabled={loading}>
            {loading ? 'Checking...' : 'Check Password'}
          </button>

          {pwdResult && (
            <div className={`mt-4 p-4 rounded-lg ${pwdResult.compromised ? 'bg-red-900/30 border border-red-800' : 'bg-green-900/30 border border-green-800'}`}>
              <div className="flex items-center gap-2">
                {pwdResult.compromised
                  ? <AlertTriangle className="w-5 h-5 text-red-400" />
                  : <CheckCircle className="w-5 h-5 text-green-400" />}
                <span className="font-medium text-sm">{pwdResult.recommendation}</span>
              </div>
              {pwdResult.compromised && (
                <p className="text-xs text-gray-400 mt-1 pl-7">
                  Seen {pwdResult.exposure_count.toLocaleString()} times in breach data
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
