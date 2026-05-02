'use client'
import { Check, Zap, Shield, Building2 } from 'lucide-react'
import { useState } from 'react'

const plans = [
  {
    name: "Free",
    icon: Shield,
    price: { inr: 0, usd: 0 },
    description: "Try it before you commit",
    features: [
      "1 email breach check / month",
      "Top 20 data broker opt-out",
      "1 DPDP/GDPR letter / month",
      "1 temp email at a time",
      "robots.txt generator",
    ],
    notIncluded: ["Automated re-opt-out", "Email aliases", "Dark web monitoring"],
    cta: "Get Started Free",
    highlighted: false,
    variant: "outline" as const,
  },
  {
    name: "Pro",
    icon: Zap,
    price: { inr: 299, usd: 4 },
    description: "Full digital erasure automation",
    features: [
      "Unlimited breach scans",
      "200+ data broker opt-out",
      "Auto re-opt-out every 30 days",
      "3 permanent forwarding aliases",
      "Unlimited temp emails",
      "Legal letter auto-send + tracking",
      "Wayback + Common Crawl removal",
      "Password rotation automation",
      "Priority support",
    ],
    notIncluded: [],
    cta: "Start Pro — ₹299/mo",
    highlighted: true,
    variant: "default" as const,
  },
  {
    name: "Business",
    icon: Building2,
    price: { inr: 999, usd: 14 },
    description: "Team privacy + compliance",
    features: [
      "Everything in Pro",
      "5 team members",
      "API access (10k req/mo)",
      "Dark web monitoring",
      "Breachsense integration",
      "Compliance reports (PDF)",
      "SLA-backed support",
      "White-label legal letters",
    ],
    notIncluded: [],
    cta: "Start Business — ₹999/mo",
    highlighted: false,
    variant: "outline" as const,
  }
]

export default function PricingPage() {
  const [currency, setCurrency] = useState<'inr' | 'usd'>('inr')

  return (
    <div className="min-h-screen bg-gray-950 text-white">
      {/* Hero */}
      <div className="max-w-5xl mx-auto px-6 py-20 text-center">
        <div className="inline-flex items-center gap-2 bg-blue-900/30 border border-blue-700 rounded-full px-4 py-1 text-sm text-blue-300 mb-6">
          <Shield className="w-4 h-4" /> Privacy as a Service
        </div>
        <h1 className="text-4xl md:text-5xl font-bold mb-4">
          Stop being a <span className="text-blue-400">product</span>.<br />
          Start being a <span className="text-green-400">person</span>.
        </h1>
        <p className="text-gray-400 text-lg mb-8 max-w-2xl mx-auto">
          SanitizeMe automates the removal of your personal data from 200+ data brokers,
          sanitizes all app traffic in real-time, and gives you disposable identities
          for every service you use.
        </p>

        {/* Currency toggle */}
        <div className="inline-flex bg-gray-900 border border-gray-700 rounded-lg p-1 mb-12">
          <button onClick={() => setCurrency('inr')}
            className={`px-4 py-1.5 rounded text-sm transition-colors ${currency === 'inr' ? 'bg-blue-600 text-white' : 'text-gray-400'}`}>
            ₹ INR
          </button>
          <button onClick={() => setCurrency('usd')}
            className={`px-4 py-1.5 rounded text-sm transition-colors ${currency === 'usd' ? 'bg-blue-600 text-white' : 'text-gray-400'}`}>
            $ USD
          </button>
        </div>

        {/* Plans Grid */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {plans.map(plan => {
            const Icon = plan.icon
            const price = plan.price[currency]
            return (
              <div key={plan.name}
                className={`relative rounded-2xl border p-6 text-left flex flex-col
                  ${plan.highlighted
                    ? 'border-blue-500 bg-blue-950/30 shadow-lg shadow-blue-900/20'
                    : 'border-gray-800 bg-gray-900'}`}>

                {plan.highlighted && (
                  <div className="absolute -top-3 left-1/2 -translate-x-1/2">
                    <span className="bg-blue-600 text-white text-xs font-bold px-3 py-1 rounded-full">
                      MOST POPULAR
                    </span>
                  </div>
                )}

                <div className="flex items-center gap-3 mb-4">
                  <div className={`p-2 rounded-lg ${plan.highlighted ? 'bg-blue-600' : 'bg-gray-800'}`}>
                    <Icon className="w-5 h-5" />
                  </div>
                  <div>
                    <h3 className="font-bold text-lg">{plan.name}</h3>
                    <p className="text-gray-400 text-xs">{plan.description}</p>
                  </div>
                </div>

                <div className="mb-6">
                  <span className="text-4xl font-bold">
                    {price === 0 ? 'Free' : `${currency === 'inr' ? '₹' : '$'}${price}`}
                  </span>
                  {price > 0 && <span className="text-gray-400 text-sm">/month</span>}
                </div>

                <ul className="space-y-2 mb-6 flex-1">
                  {plan.features.map(f => (
                    <li key={f} className="flex items-start gap-2 text-sm">
                      <Check className="w-4 h-4 text-green-400 shrink-0 mt-0.5" />
                      <span>{f}</span>
                    </li>
                  ))}
                  {plan.notIncluded.map(f => (
                    <li key={f} className="flex items-start gap-2 text-sm text-gray-600 line-through">
                      <Check className="w-4 h-4 shrink-0 mt-0.5 opacity-30" />
                      <span>{f}</span>
                    </li>
                  ))}
                </ul>

                <button
                  onClick={() => window.location.href = plan.price.inr === 0 ? '/signup' : `/signup?plan=${plan.name.toLowerCase()}`}
                  className={`w-full py-3 rounded-xl font-semibold text-sm transition-colors
                    ${plan.highlighted
                      ? 'bg-blue-600 hover:bg-blue-700 text-white'
                      : 'border border-gray-600 hover:border-gray-400 text-gray-300 hover:text-white'}`}>
                  {plan.cta}
                </button>
              </div>
            )
          })}
        </div>

        {/* Trust signals */}
        <div className="mt-16 grid grid-cols-2 md:grid-cols-4 gap-6 text-center">
          {[
            { stat: "200+", label: "Data brokers covered" },
            { stat: "90 days", label: "DPDP Act legal deadline enforced" },
            { stat: "0", label: "Your data stored on our servers" },
            { stat: "Open source", label: "Android app — audit the code" },
          ].map(({ stat, label }) => (
            <div key={label} className="bg-gray-900 rounded-xl p-4">
              <div className="text-2xl font-bold text-blue-400">{stat}</div>
              <div className="text-gray-500 text-xs mt-1">{label}</div>
            </div>
          ))}
        </div>

        {/* Ad placeholder (Free tier only — shown based on auth state) */}
        <div className="mt-12 text-center text-gray-700 text-xs">
          Free tier is ad-supported. Upgrade to Pro for an ad-free experience.
        </div>
      </div>
    </div>
  )
}
