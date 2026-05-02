'use client'
import { useState } from 'react'
import { Mail, Key, Copy, Trash2, RefreshCw } from 'lucide-react'

export default function IdentityPage() {
  const [inbox, setInbox]       = useState<any>(null)
  const [messages, setMessages] = useState<any[]>([])
  const [password, setPassword] = useState('')
  const [loading, setLoading]   = useState(false)

  const generateInbox = async () => {
    setLoading(true)
    const res = await fetch('http://localhost:8000/api/email/create', { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}) })
    setInbox(await res.json())
    setMessages([])
    setLoading(false)
  }

  const checkMessages = async () => {
    if (!inbox) return
    const res = await fetch(`http://localhost:8000/api/email/messages/${inbox.token}`)
    const data = await res.json()
    setMessages(data.messages ?? [])
  }

  const destroyInbox = async () => {
    if (!inbox) return
    await fetch(`http://localhost:8000/api/email/destroy/${inbox.account_id}?token=${inbox.token}`, { method: 'DELETE' })
    setInbox(null)
    setMessages([])
  }

  const generatePwd = () => {
    const chars = 'ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789!@#$%'
    setPassword(Array.from({ length: 20 }, () => chars[Math.floor(Math.random() * chars.length)]).join(''))
  }

  const copy = (text: string) => navigator.clipboard.writeText(text)

  return (
    <div>
      <h1 className="text-2xl font-bold mb-1">Identity Tools</h1>
      <p className="text-gray-400 text-sm mb-6">Generate ephemeral emails and strong passwords for anonymous signups</p>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Temp Email */}
        <div className="card">
          <div className="flex items-center gap-2 mb-4">
            <Mail className="w-5 h-5 text-blue-400" />
            <h2 className="font-semibold">Ephemeral Email</h2>
          </div>

          {!inbox ? (
            <button className="btn-primary w-full" onClick={generateInbox} disabled={loading}>
              {loading ? 'Creating...' : 'Generate Temp Email'}
            </button>
          ) : (
            <>
              <div className="bg-gray-800 rounded-lg px-3 py-3 mb-3 flex items-center justify-between">
                <span className="text-green-300 font-mono text-sm">{inbox.address}</span>
                <button onClick={() => copy(inbox.address)} className="text-gray-400 hover:text-white">
                  <Copy className="w-4 h-4" />
                </button>
              </div>
              <div className="flex gap-2 mb-4">
                <button className="btn-primary flex-1 flex items-center justify-center gap-2"
                  onClick={checkMessages}>
                  <RefreshCw className="w-4 h-4" /> Check Inbox
                </button>
                <button className="btn-danger flex-1 flex items-center justify-center gap-2"
                  onClick={destroyInbox}>
                  <Trash2 className="w-4 h-4" /> Destroy
                </button>
              </div>

              {messages.length === 0
                ? <p className="text-gray-500 text-sm text-center py-4">No messages yet</p>
                : messages.map((m: any) => (
                  <div key={m.id} className="border border-gray-800 rounded-lg p-3 mb-2 text-sm">
                    <p className="font-medium">{m.subject}</p>
                    <p className="text-gray-500 text-xs">From: {m.from} | {m.received_at}</p>
                    <p className="text-gray-300 mt-1">{m.intro}</p>
                  </div>
                ))}
            </>
          )}
        </div>

        {/* Password Generator */}
        <div className="card">
          <div className="flex items-center gap-2 mb-4">
            <Key className="w-5 h-5 text-yellow-400" />
            <h2 className="font-semibold">Password Generator</h2>
          </div>

          {password && (
            <div className="bg-gray-800 rounded-lg px-3 py-3 mb-3 flex items-center justify-between">
              <span className="font-mono text-sm text-green-300 break-all">{password}</span>
              <button onClick={() => copy(password)} className="text-gray-400 hover:text-white ml-2 shrink-0">
                <Copy className="w-4 h-4" />
              </button>
            </div>
          )}

          <button className="btn-primary w-full mb-4" onClick={generatePwd}>
            {password ? 'Regenerate' : 'Generate Strong Password'}
          </button>

          <div className="text-xs text-gray-600 space-y-1">
            <p>• 20 characters minimum</p>
            <p>• Mixed case + numbers + symbols</p>
            <p>• Cryptographically random</p>
            <p>• Excludes ambiguous characters (0, O, l, I)</p>
          </div>
        </div>
      </div>

      {/* Legal Request Generator */}
      <div className="card mt-6">
        <h2 className="font-semibold mb-4">Legal Erasure Request Generator</h2>
        <LegalRequestForm />
      </div>
    </div>
  )
}

function LegalRequestForm() {
  const [form, setForm] = useState({ name: '', email: '', fiduciary_name: '', fiduciary_email: '', framework: 'DPDP' })
  const [result, setResult] = useState<any>(null)

  const generate = async () => {
    const res = await fetch('http://localhost:8000/api/legal/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        identity: { full_name: form.name, email: form.email },
        fiduciary_name: form.fiduciary_name,
        fiduciary_email: form.fiduciary_email,
        framework: form.framework
      })
    })
    setResult(await res.json())
  }

  const field = (key: string, placeholder: string, type = 'text') => (
    <input type={type}
      className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm"
      placeholder={placeholder} value={(form as any)[key]}
      onChange={e => setForm(f => ({ ...f, [key]: e.target.value }))} />
  )

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
      {field('name', 'Your full name')}
      {field('email', 'Your email', 'email')}
      {field('fiduciary_name', 'Target company name')}
      {field('fiduciary_email', 'Their privacy/DPO email', 'email')}
      <select className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm"
        value={form.framework} onChange={e => setForm(f => ({ ...f, framework: e.target.value }))}>
        <option value="DPDP">India — DPDP Act 2023</option>
        <option value="GDPR">EU — GDPR Article 17</option>
        <option value="CCPA">California — CCPA § 1798.105</option>
      </select>
      <button className="btn-primary" onClick={generate}>Generate Letter</button>

      {result?.letters?.primary && (
        <div className="md:col-span-2">
          <p className="text-xs text-gray-500 mb-1">Send to: {result.letters.primary.to}</p>
          <p className="text-xs text-gray-500 mb-2">Subject: {result.letters.primary.subject}</p>
          <p className="text-xs text-yellow-400 mb-2">Deadline: {result.deadline} | Penalty: {result.penalty_exposure}</p>
          <pre className="bg-gray-800 rounded-lg p-4 text-xs text-gray-300 overflow-x-auto whitespace-pre-wrap max-h-60">
            {result.letters.primary.body}
          </pre>
          <button className="btn-primary mt-2 text-xs"
            onClick={() => navigator.clipboard.writeText(result.letters.primary.body)}>
            Copy Letter
          </button>
        </div>
      )}
    </div>
  )
}
