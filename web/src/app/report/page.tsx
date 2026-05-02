"use client";

import { useState, useCallback, useRef, useEffect } from "react";
import axios from "axios";
import {
  PieChart, Pie, Cell, BarChart, Bar, XAxis, YAxis, Tooltip,
  ResponsiveContainer, Legend, RadialBarChart, RadialBar,
} from "recharts";
import {
  Shield, Download, Mail, CheckSquare, Square, AlertTriangle,
  ExternalLink, ChevronDown, ChevronUp, Search, Loader2,
  FileText, Trash2, Filter, RefreshCw, Link2, X, Check,
  Eye, Lock, Database, Globe, Zap,
} from "lucide-react";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const DIFF_COLOR: Record<string, string> = {
  EASY: "#22c55e", MEDIUM: "#f59e0b", HARD: "#f97316", VERY_HARD: "#ef4444",
};
const DIFF_BG: Record<string, string> = {
  EASY: "bg-green-900/50 text-green-300 border-green-700",
  MEDIUM: "bg-yellow-900/50 text-yellow-300 border-yellow-700",
  HARD: "bg-orange-900/50 text-orange-300 border-orange-700",
  VERY_HARD: "bg-red-900/50 text-red-300 border-red-700",
};

const SECTOR_COLORS = [
  "#6366f1","#8b5cf6","#ec4899","#f43f5e","#f97316","#f59e0b",
  "#22c55e","#14b8a6","#06b6d4","#3b82f6","#a855f7","#10b981",
  "#84cc16","#ef4444","#64748b","#0ea5e9",
];

// ─── Risk Gauge ───────────────────────────────────────────────────────────────
function RiskGauge({ score }: { score: number }) {
  const clamp = Math.min(100, Math.max(0, score));
  const label = clamp < 30 ? "LOW" : clamp < 60 ? "MEDIUM" : clamp < 80 ? "HIGH" : "CRITICAL";
  const color = clamp < 30 ? "#22c55e" : clamp < 60 ? "#f59e0b" : clamp < 80 ? "#f97316" : "#ef4444";
  const pct   = clamp / 100;
  const r = 54, cx = 70, cy = 70;
  const arc = Math.PI;
  const startX = cx - r, startY = cy;
  const endAngle = Math.PI - pct * Math.PI;
  const endX = cx + r * Math.cos(endAngle);
  const endY = cy - r * Math.sin(endAngle);

  // Gradient arcs
  const segments = [
    { from: 0, to: 0.25, color: "#22c55e" },
    { from: 0.25, to: 0.5, color: "#f59e0b" },
    { from: 0.5, to: 0.75, color: "#f97316" },
    { from: 0.75, to: 1.0, color: "#ef4444" },
  ];

  function segPath(from: number, to: number) {
    const a1 = Math.PI - from * Math.PI;
    const a2 = Math.PI - to * Math.PI;
    const x1 = cx + r * Math.cos(a1), y1 = cy - r * Math.sin(a1);
    const x2 = cx + r * Math.cos(a2), y2 = cy - r * Math.sin(a2);
    const xi1 = cx + (r-12)*Math.cos(a1), yi1 = cy - (r-12)*Math.sin(a1);
    const xi2 = cx + (r-12)*Math.cos(a2), yi2 = cy - (r-12)*Math.sin(a2);
    return `M ${x1} ${y1} A ${r} ${r} 0 0 1 ${x2} ${y2} L ${xi2} ${yi2} A ${r-12} ${r-12} 0 0 0 ${xi1} ${yi1} Z`;
  }

  const needleAngle = Math.PI - pct * Math.PI;
  const nx = cx + 44 * Math.cos(needleAngle);
  const ny = cy - 44 * Math.sin(needleAngle);

  return (
    <div className="flex flex-col items-center">
      <svg width={140} height={85} viewBox="0 0 140 85">
        {segments.map((s) => (
          <path key={s.from} d={segPath(s.from, s.to)} fill={s.color} opacity={0.85} />
        ))}
        <line x1={cx} y1={cy} x2={nx} y2={ny}
          stroke="#f1f5f9" strokeWidth={3} strokeLinecap="round" />
        <circle cx={cx} cy={cy} r={5} fill="#f1f5f9" />
        <text x={cx} y={cy + 18} textAnchor="middle" fill={color}
          fontSize={22} fontWeight="bold">{clamp}</text>
        <text x={cx} y={cy + 30} textAnchor="middle" fill={color}
          fontSize={8} fontWeight="bold">{label}</text>
      </svg>
      <p className="text-xs text-gray-400 -mt-1">Risk Score</p>
    </div>
  );
}

// ─── Stat card ────────────────────────────────────────────────────────────────
function StatCard({ label, value, sub, color }: {
  label: string; value: number | string; sub?: string; color: string;
}) {
  return (
    <div className={`card flex flex-col gap-1 border-l-4`}
      style={{ borderLeftColor: color }}>
      <p className="text-3xl font-bold text-white">{value}</p>
      <p className="text-sm font-semibold text-gray-200">{label}</p>
      {sub && <p className="text-xs text-gray-500">{sub}</p>}
    </div>
  );
}

// ─── Account row ──────────────────────────────────────────────────────────────
function AccountRow({
  account, selected, onToggle,
}: {
  account: any; selected: boolean; onToggle: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const diff = ((account.delete_difficulty || account.difficulty || "?") as string).toUpperCase();
  const url  = account.delete_url || account.opt_out_url || "";

  return (
    <div className={`border rounded-lg transition-all duration-150 ${
      selected ? "border-indigo-500 bg-indigo-950/40" : "border-gray-800 bg-gray-900/60"
    }`}>
      <div className="flex items-center gap-3 p-3 cursor-pointer"
        onClick={onToggle}>
        <div className="flex-shrink-0">
          {selected
            ? <CheckSquare size={18} className="text-indigo-400" />
            : <Square size={18} className="text-gray-600" />}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-semibold text-white text-sm">{account.service}</span>
            {account.category && (
              <span className="text-xs bg-gray-800 text-gray-400 px-2 py-0.5 rounded-full">
                {account.category}
              </span>
            )}
            {diff && diff !== "?" && (
              <span className={`text-xs px-2 py-0.5 rounded-full border font-semibold ${DIFF_BG[diff] || "bg-gray-800 text-gray-400 border-gray-700"}`}>
                {diff}
              </span>
            )}
            {account.source && (
              <span className="text-xs text-gray-600">via {account.source}</span>
            )}
          </div>
        </div>
        <div className="flex items-center gap-2 flex-shrink-0">
          {url && (
            <a href={url} target="_blank" rel="noopener noreferrer"
              onClick={(e) => e.stopPropagation()}
              className="p-1.5 rounded bg-indigo-600/20 hover:bg-indigo-600/40 text-indigo-400 transition-colors"
              title="Open opt-out page">
              <ExternalLink size={13} />
            </a>
          )}
          <button onClick={(e) => { e.stopPropagation(); setExpanded(!expanded); }}
            className="p-1 text-gray-500 hover:text-gray-300 transition-colors">
            {expanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
        </div>
      </div>
      {expanded && (
        <div className="px-4 pb-3 border-t border-gray-800/60 pt-2 space-y-1.5">
          {account.delete_guide && (
            <p className="text-xs text-gray-400">
              <span className="text-gray-500 font-medium">How to delete:</span>{" "}
              {account.delete_guide}
            </p>
          )}
          {account.notes && (
            <p className="text-xs text-gray-400">
              <span className="text-gray-500 font-medium">Note:</span>{" "}
              {account.notes}
            </p>
          )}
          {url && (
            <a href={url} target="_blank" rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-xs text-indigo-400 hover:text-indigo-300">
              <Link2 size={11} /> {url}
            </a>
          )}
          {account.email_endpoint && (
            <p className="text-xs text-gray-400">
              <span className="text-gray-500 font-medium">DPO email:</span>{" "}
              <a href={`mailto:${account.email_endpoint}`}
                className="text-indigo-400 hover:text-indigo-300">
                {account.email_endpoint}
              </a>
            </p>
          )}
          {account.legal_basis?.length > 0 && (
            <div className="flex gap-1 flex-wrap">
              {account.legal_basis.map((lb: string) => (
                <span key={lb} className="text-xs bg-blue-900/40 text-blue-300 px-2 py-0.5 rounded border border-blue-800">
                  {lb}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ─── Breach card ──────────────────────────────────────────────────────────────
function BreachCard({ breach }: { breach: any }) {
  const name  = breach.name || breach.Title || "Unknown";
  const date  = breach.BreachDate || breach.breach_date || "";
  const pwn   = breach.PwnCount || breach.pwn_count || 0;
  const dc    = breach.DataClasses || breach.data_classes || [];
  const hasPassword = (Array.isArray(dc) ? dc : []).some(
    (d: string) => d.toLowerCase().includes("password"));

  return (
    <div className="border border-red-800/50 bg-red-950/30 rounded-xl p-4 space-y-2">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="font-bold text-red-300 text-base">{name}</h3>
          {date && <p className="text-xs text-gray-500 mt-0.5">Breached: {date}</p>}
        </div>
        <div className="text-right flex-shrink-0">
          <p className="text-red-400 font-bold text-lg">
            {pwn > 0 ? pwn.toLocaleString() : "?"}
          </p>
          <p className="text-xs text-gray-500">records</p>
        </div>
      </div>
      {Array.isArray(dc) && dc.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {dc.map((d: string) => (
            <span key={d} className={`text-xs px-2 py-0.5 rounded-full border ${
              d.toLowerCase().includes("password")
                ? "bg-red-900/60 text-red-300 border-red-700"
                : "bg-gray-800 text-gray-400 border-gray-700"
            }`}>
              {d}
            </span>
          ))}
        </div>
      )}
      {hasPassword && (
        <div className="flex items-center gap-1.5 text-xs text-red-400 font-medium">
          <AlertTriangle size={12} /> Password exposed — change it immediately!
        </div>
      )}
    </div>
  );
}

// ─── Bulk action bar ──────────────────────────────────────────────────────────
function BulkBar({
  selected, total, onSelectAll, onClear, onSendEmails, onOptOut, sending,
}: {
  selected: number; total: number;
  onSelectAll: () => void; onClear: () => void;
  onSendEmails: () => void; onOptOut: () => void;
  sending: boolean;
}) {
  if (selected === 0) return null;
  return (
    <div className="fixed bottom-0 left-0 right-0 z-50 bg-gray-950 border-t border-indigo-800 px-6 py-3">
      <div className="max-w-7xl mx-auto flex items-center justify-between gap-4 flex-wrap">
        <div className="flex items-center gap-3">
          <span className="text-indigo-400 font-bold text-sm">{selected} selected</span>
          <button onClick={onSelectAll} className="text-xs text-gray-400 hover:text-white underline">
            Select all {total}
          </button>
          <button onClick={onClear} className="text-xs text-gray-400 hover:text-white underline">
            Clear
          </button>
        </div>
        <div className="flex items-center gap-3">
          <button onClick={onSendEmails} disabled={sending}
            className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60
              text-white px-4 py-2 rounded-lg text-sm font-semibold transition-colors">
            {sending ? <Loader2 size={14} className="animate-spin" /> : <Mail size={14} />}
            Send Deletion Emails
          </button>
          <button onClick={onOptOut} disabled={sending}
            className="flex items-center gap-2 bg-orange-600 hover:bg-orange-700 disabled:opacity-60
              text-white px-4 py-2 rounded-lg text-sm font-semibold transition-colors">
            {sending ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
            Auto Opt-Out
          </button>
        </div>
      </div>
    </div>
  );
}

// ─── Email modal ──────────────────────────────────────────────────────────────
function EmailModal({
  results, onClose,
}: {
  results: any[]; onClose: () => void;
}) {
  return (
    <div className="fixed inset-0 bg-black/70 z-[60] flex items-center justify-center p-4">
      <div className="bg-gray-900 border border-gray-700 rounded-2xl w-full max-w-2xl max-h-[80vh]
        flex flex-col shadow-2xl">
        <div className="flex items-center justify-between p-5 border-b border-gray-800">
          <h2 className="text-white font-bold text-lg">Deletion Email Drafts</h2>
          <button onClick={onClose} className="text-gray-400 hover:text-white p-1">
            <X size={20} />
          </button>
        </div>
        <div className="overflow-y-auto flex-1 p-5 space-y-4">
          {results.map((r, i) => (
            <div key={i} className={`rounded-xl p-4 border ${
              r.sent ? "bg-green-950/30 border-green-800" :
              r.status === "MANUAL_REQUIRED" ? "bg-yellow-950/30 border-yellow-800" :
              "bg-gray-800/60 border-gray-700"
            }`}>
              <div className="flex items-center justify-between mb-2">
                <span className="font-semibold text-white text-sm">{r.service}</span>
                <div className="flex items-center gap-2">
                  {r.sent && <span className="text-xs text-green-400 flex items-center gap-1">
                    <Check size={11} /> Sent</span>}
                  {r.status === "DRAFT" && (
                    <a href={r.mailto_link}
                      className="text-xs bg-indigo-600 hover:bg-indigo-700 text-white px-3 py-1 rounded-lg flex items-center gap-1">
                      <Mail size={11} /> Open in Email
                    </a>
                  )}
                  {r.status === "MANUAL_REQUIRED" && (
                    <a href={r.opt_out_url} target="_blank" rel="noopener noreferrer"
                      className="text-xs bg-yellow-600 hover:bg-yellow-700 text-white px-3 py-1 rounded-lg flex items-center gap-1">
                      <ExternalLink size={11} /> Opt-Out Page
                    </a>
                  )}
                </div>
              </div>
              {r.to && <p className="text-xs text-gray-500">To: {r.to}</p>}
              {r.note && <p className="text-xs text-gray-500 mt-1">{r.note}</p>}
              {r.body_preview && (
                <pre className="text-xs text-gray-400 mt-2 whitespace-pre-wrap bg-gray-900/60
                  rounded p-3 max-h-32 overflow-y-auto font-mono">
                  {r.body_preview}
                </pre>
              )}
            </div>
          ))}
        </div>
        <div className="p-5 border-t border-gray-800 flex justify-end">
          <button onClick={onClose}
            className="bg-gray-700 hover:bg-gray-600 text-white px-5 py-2 rounded-lg text-sm font-medium">
            Close
          </button>
        </div>
      </div>
    </div>
  );
}

// ─── Main Report Page ─────────────────────────────────────────────────────────
export default function ReportPage() {
  const [email, setEmail]   = useState("");
  const [phone, setPhone]   = useState("");
  const [userName, setUserName] = useState("");
  const [scanning, setScanning]     = useState(false);
  const [scanProgress, setScanProgress] = useState("");
  const [emailScan, setEmailScan]   = useState<any>(null);
  const [phoneScan, setPhoneScan]   = useState<any>(null);
  const [selected, setSelected]     = useState<Set<string>>(new Set());
  const [filter, setFilter]         = useState("");
  const [diffFilter, setDiffFilter] = useState("ALL");
  const [sending, setSending]       = useState(false);
  const [emailResults, setEmailResults] = useState<any[]|null>(null);
  const [generatingPDF, setGeneratingPDF] = useState(false);
  const pollRef = useRef<NodeJS.Timeout[]>([]);

  // ── scan ────────────────────────────────────────────────────────────────────
  async function runScan() {
    if (!email && !phone) return;
    setScanning(true);
    setScanProgress("Starting scan…");
    setEmailScan(null);
    setPhoneScan(null);
    setSelected(new Set());

    const jobs: { type: string; id: string }[] = [];

    try {
      if (email) {
        setScanProgress("Launching email scanner (800+ sites)…");
        const r = await axios.post(`${API}/api/discovery/scan`, {
          email, username: email.split("@")[0],
        });
        jobs.push({ type: "email", id: r.data.job_id });
      }
      if (phone) {
        setScanProgress("Launching phone scanner…");
        const r = await axios.post(`${API}/api/phone/scan`, { phone });
        jobs.push({ type: "phone", id: r.data.job_id });
      }
    } catch (e) {
      setScanProgress("Failed to start scan. Is the backend running?");
      setScanning(false);
      return;
    }

    // Poll until all done
    let done = 0;
    for (const job of jobs) {
      const t = setInterval(async () => {
        try {
          const ep = job.type === "email"
            ? `${API}/api/discovery/scan/${job.id}`
            : `${API}/api/phone/scan/${job.id}`;
          const r = await axios.get(ep);
          const data = r.data;

          if (data.status === "complete" || (data.result && data.status !== "running")) {
            clearInterval(t);
            if (job.type === "email") {
              setEmailScan(data);
              setScanProgress(prev => prev + " ✓ Email done.");
            } else {
              setPhoneScan(data);
              setScanProgress(prev => prev + " ✓ Phone done.");
            }
            done++;
            if (done === jobs.length) {
              setScanning(false);
              setScanProgress("");
            }
          } else {
            setScanProgress(`Scanning${job.type === "email" ? " 800+ sites" : " phone"}…`);
          }
        } catch {
          clearInterval(t);
        }
      }, 4000);
      pollRef.current.push(t);
    }
  }

  // ── derived data ────────────────────────────────────────────────────────────
  const summary      = emailScan?.summary || {};
  const foundAccts   = emailScan?.found_accounts || [];
  const breaches     = emailScan?.breaches || [];
  const phoneResult  = phoneScan?.result || phoneScan || {};
  const riskScore    = Math.min(
    (phoneResult.risk_score || 0) +
    Math.min((summary.total_breaches || 0) * 15, 45) +
    Math.min(Math.floor((summary.total_found || 0) / 5), 20),
    100
  );

  const filteredAccts = foundAccts.filter((a: any) => {
    const matchText = !filter ||
      a.service?.toLowerCase().includes(filter.toLowerCase()) ||
      a.category?.toLowerCase().includes(filter.toLowerCase());
    const diff = (a.delete_difficulty || a.difficulty || "").toUpperCase();
    const matchDiff = diffFilter === "ALL" || diff === diffFilter;
    return matchText && matchDiff;
  });

  // Charts
  const catMap = foundAccts.reduce((acc: any, a: any) => {
    const c = (a.category || a.sector || "other").replace(/_/g, " ");
    acc[c] = (acc[c] || 0) + 1;
    return acc;
  }, {});
  const pieData = Object.entries(catMap)
    .sort(([,a],[,b]) => (b as number) - (a as number))
    .slice(0, 12)
    .map(([name, value]) => ({ name, value }));

  const diffMap = foundAccts.reduce((acc: any, a: any) => {
    const d = (a.delete_difficulty || a.difficulty || "unknown").toUpperCase();
    acc[d] = (acc[d] || 0) + 1;
    return acc;
  }, {});
  const barData = Object.entries(diffMap)
    .map(([name, value]) => ({ name, value, fill: DIFF_COLOR[name] || "#64748b" }));

  // ── select helpers ──────────────────────────────────────────────────────────
  const toggleSelect = (id: string) => {
    setSelected(prev => {
      const s = new Set(prev);
      s.has(id) ? s.delete(id) : s.add(id);
      return s;
    });
  };
  const selectAll = () => {
    setSelected(new Set(filteredAccts.map((_: any, i: number) => String(i))));
  };
  const clearAll = () => setSelected(new Set());

  // ── send emails ─────────────────────────────────────────────────────────────
  async function handleSendEmails() {
    const targets = Array.from(selected).map(i => {
      const a = filteredAccts[parseInt(i)];
      return {
        service: a.service,
        domain: a.domain || (a.service || "").toLowerCase().replace(/\s/g, "") + ".com",
        email_endpoint: a.email_endpoint || null,
        opt_out_url: a.delete_url || a.opt_out_url || "",
        legal_basis: a.legal_basis || ["GDPR", "DPDP"],
      };
    });
    setSending(true);
    try {
      const r = await axios.post(`${API}/api/bulk/send-deletion-emails`, {
        services: targets,
        user_name: userName,
        user_email: email,
        frameworks: ["DPDP", "GDPR", "CCPA"],
        actually_send: false,
      });
      setEmailResults(r.data.results);
    } finally {
      setSending(false);
    }
  }

  // ── auto opt-out ─────────────────────────────────────────────────────────────
  async function handleOptOut() {
    const domains = Array.from(selected).map(i => {
      const a = filteredAccts[parseInt(i)];
      return a.domain || (a.service || "").toLowerCase().replace(/\s/g, "") + ".com";
    });
    setSending(true);
    try {
      await axios.post(`${API}/api/bulk/opt-out`, {
        domains, user_name: userName, user_email: email, user_phone: phone,
      });
      alert(`Opt-out started for ${domains.length} services. Check /requests for status.`);
    } finally {
      setSending(false);
    }
  }

  // ── PDF download ─────────────────────────────────────────────────────────────
  async function handlePDF() {
    if (!emailScan && !phoneScan) return;
    setGeneratingPDF(true);
    try {
      const resp = await axios.post(`${API}/api/report/generate`, {
        email_scan: emailScan,
        phone_scan: phoneScan,
        subject_email: email,
        subject_phone: phone,
      }, { responseType: "blob" });
      const url = URL.createObjectURL(resp.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `SanitizeMe_Report_${new Date().toISOString().slice(0,10)}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setGeneratingPDF(false);
    }
  }

  const hasData = !!(emailScan || phoneScan);

  return (
    <div className="min-h-screen bg-gray-950 text-gray-100 pb-28">
      {/* ── Header ── */}
      <div className="bg-gradient-to-br from-gray-900 via-indigo-950/30 to-gray-900
        border-b border-gray-800 px-6 py-8">
        <div className="max-w-7xl mx-auto">
          <div className="flex items-center gap-3 mb-1">
            <div className="p-2 bg-indigo-600 rounded-xl">
              <Shield size={22} className="text-white" />
            </div>
            <h1 className="text-2xl font-bold text-white">Privacy Report</h1>
          </div>
          <p className="text-gray-400 text-sm ml-1">
            Scan your digital footprint, review all exposed accounts, and act in one click.
          </p>
        </div>
      </div>

      <div className="max-w-7xl mx-auto px-6 py-6 space-y-8">

        {/* ── Scan Form ── */}
        <div className="card">
          <h2 className="text-white font-semibold text-base mb-4 flex items-center gap-2">
            <Search size={16} className="text-indigo-400" /> Run Full Privacy Scan
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <input value={email} onChange={e => setEmail(e.target.value)}
              placeholder="Email address"
              className="bg-gray-800 border border-gray-700 rounded-lg px-4 py-2.5 text-sm
                text-white placeholder-gray-500 focus:outline-none focus:border-indigo-500" />
            <input value={phone} onChange={e => setPhone(e.target.value)}
              placeholder="Phone (+91...)"
              className="bg-gray-800 border border-gray-700 rounded-lg px-4 py-2.5 text-sm
                text-white placeholder-gray-500 focus:outline-none focus:border-indigo-500" />
            <input value={userName} onChange={e => setUserName(e.target.value)}
              placeholder="Your name (for emails)"
              className="bg-gray-800 border border-gray-700 rounded-lg px-4 py-2.5 text-sm
                text-white placeholder-gray-500 focus:outline-none focus:border-indigo-500" />
          </div>
          <div className="flex items-center gap-3 mt-4">
            <button onClick={runScan} disabled={scanning || (!email && !phone)}
              className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60
                text-white px-6 py-2.5 rounded-lg text-sm font-semibold transition-colors">
              {scanning
                ? <><Loader2 size={15} className="animate-spin" /> Scanning…</>
                : <><Zap size={15} /> Scan Now</>}
            </button>
            {hasData && (
              <button onClick={handlePDF} disabled={generatingPDF}
                className="flex items-center gap-2 bg-gray-700 hover:bg-gray-600 disabled:opacity-60
                  text-white px-5 py-2.5 rounded-lg text-sm font-semibold transition-colors">
                {generatingPDF
                  ? <><Loader2 size={15} className="animate-spin" /> Generating…</>
                  : <><Download size={15} /> Download PDF Report</>}
              </button>
            )}
            <a href="/connect"
              className="flex items-center gap-2 bg-gray-800 hover:bg-gray-700 border border-gray-700
                text-gray-300 px-5 py-2.5 rounded-lg text-sm font-medium transition-colors">
              <Link2 size={15} /> Connect Google / Microsoft
            </a>
          </div>
          {scanning && (
            <div className="mt-3 flex items-center gap-2 text-sm text-indigo-300">
              <Loader2 size={14} className="animate-spin" /> {scanProgress}
            </div>
          )}
        </div>

        {hasData && (
          <>
            {/* ── Summary Stats ── */}
            <div>
              <h2 className="text-white font-semibold text-base mb-3 flex items-center gap-2">
                <Database size={16} className="text-indigo-400" /> Exposure Summary
              </h2>
              <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 items-start">
                <div className="col-span-2 md:col-span-1 card flex flex-col items-center justify-center py-4">
                  <RiskGauge score={riskScore} />
                </div>
                <StatCard
                  label="Accounts Found"
                  value={summary.total_found || foundAccts.length}
                  sub="Across 800+ services"
                  color="#6366f1"
                />
                <StatCard
                  label="Data Breaches"
                  value={summary.total_breaches || breaches.length}
                  sub={(summary.breaches_list || []).join(", ") || "None found"}
                  color="#ef4444"
                />
                <StatCard
                  label="Data Brokers"
                  value={summary.data_brokers_to_optout || 0}
                  sub="Holding your data"
                  color="#f97316"
                />
                <StatCard
                  label="Easy Deletions"
                  value={summary.easy_to_delete || 0}
                  sub="Can delete in < 2 min"
                  color="#22c55e"
                />
                <StatCard
                  label="Spam Score"
                  value={phoneResult.spam_score ?? "—"}
                  sub={phoneResult.carrier_name || ""}
                  color="#14b8a6"
                />
              </div>
            </div>

            {/* ── Charts ── */}
            {pieData.length > 0 && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <div className="card">
                  <h3 className="text-white font-semibold text-sm mb-4">Accounts by Category</h3>
                  <ResponsiveContainer width="100%" height={260}>
                    <PieChart>
                      <Pie data={pieData} dataKey="value" nameKey="name"
                        cx="40%" cy="50%" outerRadius={95} innerRadius={50}
                        paddingAngle={2}>
                        {pieData.map((_, i) => (
                          <Cell key={i} fill={SECTOR_COLORS[i % SECTOR_COLORS.length]} />
                        ))}
                      </Pie>
                      <Legend
                        layout="vertical" align="right" verticalAlign="middle"
                        iconType="circle" iconSize={8}
                        formatter={(v) => (
                          <span style={{ fontSize: 11, color: "#94a3b8" }}>{v}</span>
                        )}
                      />
                      <Tooltip
                        contentStyle={{ background: "#1e293b", border: "1px solid #334155",
                          borderRadius: 8, fontSize: 12 }}
                        labelStyle={{ color: "#f1f5f9" }}
                        itemStyle={{ color: "#94a3b8" }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </div>

                <div className="card">
                  <h3 className="text-white font-semibold text-sm mb-4">Deletion Difficulty</h3>
                  <ResponsiveContainer width="100%" height={260}>
                    <BarChart data={barData} layout="vertical"
                      margin={{ left: 12, right: 30 }}>
                      <XAxis type="number" tick={{ fill: "#64748b", fontSize: 11 }}
                        axisLine={false} tickLine={false} />
                      <YAxis type="category" dataKey="name" width={80}
                        tick={{ fill: "#94a3b8", fontSize: 11 }}
                        axisLine={false} tickLine={false} />
                      <Tooltip
                        contentStyle={{ background: "#1e293b", border: "1px solid #334155",
                          borderRadius: 8, fontSize: 12 }}
                        cursor={{ fill: "rgba(99,102,241,0.08)" }}
                      />
                      <Bar dataKey="value" radius={[0, 4, 4, 0]}>
                        {barData.map((entry, i) => (
                          <Cell key={i} fill={entry.fill} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}

            {/* ── Breaches ── */}
            {breaches.length > 0 && (
              <div>
                <h2 className="text-white font-semibold text-base mb-3 flex items-center gap-2">
                  <AlertTriangle size={16} className="text-red-400" />
                  Data Breaches ({breaches.length})
                  <span className="text-xs text-red-400 font-normal">
                    — Change passwords immediately!
                  </span>
                </h2>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                  {breaches.map((b: any, i: number) => (
                    <BreachCard key={i} breach={b} />
                  ))}
                </div>
              </div>
            )}

            {/* ── Action Checklist ── */}
            {(summary.immediate_actions || []).length > 0 && (
              <div className="card border-l-4 border-indigo-500">
                <h2 className="text-white font-semibold text-sm mb-3 flex items-center gap-2">
                  <CheckSquare size={15} className="text-indigo-400" /> Priority Actions
                </h2>
                <ul className="space-y-2">
                  {(summary.immediate_actions as string[]).map((action, i) => (
                    <li key={i} className="flex items-start gap-2 text-sm text-gray-300">
                      <span className="text-indigo-400 mt-0.5 flex-shrink-0">→</span>
                      {action}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* ── Found Accounts ── */}
            {foundAccts.length > 0 && (
              <div>
                <div className="flex items-center justify-between mb-3 flex-wrap gap-3">
                  <h2 className="text-white font-semibold text-base flex items-center gap-2">
                    <Eye size={16} className="text-indigo-400" />
                    Found Accounts ({filteredAccts.length}
                    {filteredAccts.length < foundAccts.length && ` of ${foundAccts.length}`})
                  </h2>
                  <div className="flex items-center gap-2 flex-wrap">
                    {/* Diff filter */}
                    {["ALL","EASY","MEDIUM","HARD","VERY_HARD"].map(d => (
                      <button key={d}
                        onClick={() => setDiffFilter(d)}
                        className={`text-xs px-3 py-1 rounded-full border transition-colors ${
                          diffFilter === d
                            ? "bg-indigo-600 border-indigo-500 text-white"
                            : "bg-gray-800 border-gray-700 text-gray-400 hover:border-gray-500"
                        }`}>
                        {d === "ALL" ? "All" : d.replace("_"," ")}
                      </button>
                    ))}
                    {/* Search */}
                    <div className="relative">
                      <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-500" />
                      <input value={filter} onChange={e => setFilter(e.target.value)}
                        placeholder="Search…"
                        className="bg-gray-800 border border-gray-700 rounded-lg pl-8 pr-3 py-1.5
                          text-xs text-white placeholder-gray-500 focus:outline-none focus:border-indigo-500 w-40" />
                    </div>
                    {/* Select all */}
                    <button onClick={selected.size === filteredAccts.length ? clearAll : selectAll}
                      className="text-xs text-indigo-400 hover:text-indigo-300 underline">
                      {selected.size === filteredAccts.length ? "Deselect all" : "Select all"}
                    </button>
                  </div>
                </div>

                <div className="space-y-2">
                  {filteredAccts.map((a: any, i: number) => (
                    <AccountRow
                      key={i}
                      account={a}
                      selected={selected.has(String(i))}
                      onToggle={() => toggleSelect(String(i))}
                    />
                  ))}
                </div>
              </div>
            )}

            {/* ── Phone Section ── */}
            {phoneResult.phone && (
              <div>
                <h2 className="text-white font-semibold text-base mb-3 flex items-center gap-2">
                  <Lock size={16} className="text-indigo-400" /> Phone Exposure
                </h2>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <div className="card space-y-3">
                    {[
                      ["Number", phoneResult.phone],
                      ["Country", phoneResult.country],
                      ["Carrier", phoneResult.carrier_name],
                      ["Spam Score", phoneResult.spam_score],
                      ["Spam Reports", phoneResult.spam_reports],
                      ["Is Spam", phoneResult.is_spam ? "⚠️ YES" : "No"],
                    ].map(([k, v]) => (
                      <div key={k} className="flex justify-between text-sm">
                        <span className="text-gray-500">{k}</span>
                        <span className="text-white font-medium">{v ?? "—"}</span>
                      </div>
                    ))}
                  </div>
                  {(phoneResult.deletion_guide || []).length > 0 && (
                    <div className="card">
                      <h3 className="text-white font-semibold text-sm mb-3">Action Guide</h3>
                      <ol className="space-y-2">
                        {(phoneResult.deletion_guide as any[]).map((g, i) => (
                          <li key={i} className="text-sm">
                            <span className={`text-xs font-bold mr-2 ${
                              g.priority === "high" ? "text-red-400" : "text-yellow-400"
                            }`}>{i+1}.</span>
                            <span className="text-gray-300">{g.action}</span>
                            {g.url && (
                              <a href={g.url} target="_blank" rel="noopener noreferrer"
                                className="ml-1 text-indigo-400 hover:text-indigo-300 text-xs">
                                ↗
                              </a>
                            )}
                          </li>
                        ))}
                      </ol>
                    </div>
                  )}
                </div>
              </div>
            )}
          </>
        )}

        {!hasData && !scanning && (
          <div className="text-center py-20 text-gray-600">
            <Shield size={48} className="mx-auto mb-4 opacity-30" />
            <p className="text-lg">Enter your email or phone and click <strong className="text-gray-400">Scan Now</strong></p>
            <p className="text-sm mt-1">Checks 800+ services, data breaches, and data brokers in one go.</p>
          </div>
        )}
      </div>

      {/* ── Sticky bulk bar ── */}
      <BulkBar
        selected={selected.size}
        total={filteredAccts.length}
        onSelectAll={selectAll}
        onClear={clearAll}
        onSendEmails={handleSendEmails}
        onOptOut={handleOptOut}
        sending={sending}
      />

      {/* ── Email modal ── */}
      {emailResults && (
        <EmailModal results={emailResults} onClose={() => setEmailResults(null)} />
      )}
    </div>
  );
}
