'use client'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import {
  Shield, FileText, User, AlertTriangle, Settings,
  Eye, Phone, BarChart2, Link2, Mail, Trash2, BookOpen,
} from 'lucide-react'
import clsx from 'clsx'

const nav = [
  {
    group: "SCAN",
    items: [
      { href: '/report',     label: 'Privacy Report', icon: BarChart2,    badge: "NEW" },
      { href: '/discovery',  label: 'Email Scan',     icon: Eye },
      { href: '/phone',      label: 'Phone Scan',     icon: Phone },
      { href: '/breach',     label: 'Breaches',       icon: AlertTriangle },
    ],
  },
  {
    group: "ACT",
    items: [
      { href: '/connect',    label: 'Connect Inbox',  icon: Link2,        badge: "NEW" },
      { href: '/requests',   label: 'Removals',       icon: Trash2 },
      { href: '/identity',   label: 'Legal Letters',  icon: BookOpen },
    ],
  },
  {
    group: "ACCOUNT",
    items: [
      { href: '/',           label: 'Dashboard',      icon: Shield },
      { href: '/settings',   label: 'Settings',       icon: Settings },
    ],
  },
]

export default function Sidebar() {
  const path = usePathname()
  return (
    <aside className="w-56 bg-gray-900 border-r border-gray-800 flex flex-col py-6 px-3 shrink-0">
      {/* Logo */}
      <div className="flex items-center gap-2 px-3 mb-6">
        <div className="w-7 h-7 bg-indigo-600 rounded-lg flex items-center justify-center">
          <Shield className="text-white w-4 h-4" />
        </div>
        <span className="font-bold text-base text-white tracking-tight">SanitizeMe</span>
      </div>

      {/* Nav groups */}
      <nav className="flex flex-col gap-4 flex-1">
        {nav.map(({ group, items }) => (
          <div key={group}>
            <p className="text-xs font-semibold text-gray-600 px-3 mb-1 tracking-wider">
              {group}
            </p>
            <div className="flex flex-col gap-0.5">
              {items.map(({ href, label, icon: Icon, badge }) => (
                <Link key={href} href={href}
                  className={clsx(
                    'flex items-center gap-3 px-3 py-2 rounded-lg text-sm transition-colors',
                    path === href
                      ? 'bg-indigo-600 text-white'
                      : 'text-gray-400 hover:text-white hover:bg-gray-800'
                  )}>
                  <Icon className="w-4 h-4 flex-shrink-0" />
                  <span className="flex-1">{label}</span>
                  {badge && (
                    <span className="text-[9px] font-bold px-1.5 py-0.5 rounded
                      bg-indigo-500 text-white leading-none">
                      {badge}
                    </span>
                  )}
                </Link>
              ))}
            </div>
          </div>
        ))}
      </nav>

      {/* Footer */}
      <div className="px-3 mt-4 space-y-2">
        <Link href="/pricing"
          className="flex items-center gap-2 w-full text-xs bg-gradient-to-r from-indigo-600
            to-purple-600 hover:from-indigo-700 hover:to-purple-700 text-white px-3 py-2
            rounded-lg font-medium transition-all">
          ⚡ Upgrade to Pro
        </Link>
        <div className="text-xs text-gray-600 px-1">v1.1.0 · sanitizeme.app</div>
      </div>
    </aside>
  )
}
