"use client";

import { useState, useEffect } from "react";
import { useSearchParams } from "next/navigation";
import axios from "axios";
import {
  Link2, Loader2, CheckCircle, XCircle, ExternalLink,
  Mail, Shield, Globe, Eye, Trash2, AlertTriangle, RefreshCw,
} from "lucide-react";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function ServiceRow({ svc }: { svc: any }) {
  return (
    <div className="flex items-center justify-between gap-3 py-2.5 border-b border-gray-800/60 last:border-0">
      <div className="min-w-0">
        <p className="text-white text-sm font-medium truncate">{svc.service}</p>
        <p className="text-gray-500 text-xs truncate">{svc.domain} · {svc.date || ""}</p>
      </div>
      <div className="flex items-center gap-2 flex-shrink-0">
        {svc.difficulty && (
          <span className={`text-xs px-2 py-0.5 rounded-full border font-medium ${
            svc.difficulty === "EASY" ? "bg-green-900/50 text-green-300 border-green-700" :
            svc.difficulty === "MEDIUM" ? "bg-yellow-900/50 text-yellow-300 border-yellow-700" :
            "bg-red-900/50 text-red-300 border-red-700"
          }`}>{svc.difficulty}</span>
        )}
        {svc.opt_out_url && (
          <a href={svc.opt_out_url} target="_blank" rel="noopener noreferrer"
            className="text-xs bg-indigo-600/20 hover:bg-indigo-600/40 text-indigo-400
              px-2 py-1 rounded flex items-center gap-1 transition-colors">
            <ExternalLink size={11} /> Opt-Out
          </a>
        )}
      </div>
    </div>
  );
}

function ProviderCard({
  name, icon, color, description, features, status, onConnect, session,
}: {
  name: string;
  icon: React.ReactNode;
  color: string;
  description: string;
  features: string[];
  status: "idle" | "connected" | "scanning" | "done" | "error";
  onConnect: () => void;
  session: any;
}) {
  const [expanded, setExpanded] = useState(false);
  const services = session?.services || [];

  return (
    <div className={`card border transition-all ${
      status === "done" ? "border-green-700/50" :
      status === "error" ? "border-red-700/50" :
      "border-gray-800"
    }`}>
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-3">
          <div className={`p-2.5 rounded-xl`} style={{ background: color + "22" }}>
            {icon}
          </div>
          <div>
            <h3 className="text-white font-bold text-base">{name}</h3>
            <p className="text-gray-400 text-xs">{description}</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {status === "done" && (
            <span className="text-xs text-green-400 flex items-center gap-1 font-medium">
              <CheckCircle size={13} /> Connected
            </span>
          )}
          {status === "error" && (
            <span className="text-xs text-red-400 flex items-center gap-1">
              <XCircle size={13} /> Error
            </span>
          )}
          <button
            onClick={onConnect}
            disabled={status === "scanning"}
            className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-semibold
              transition-all disabled:opacity-60 ${
              status === "done"
                ? "bg-gray-700 hover:bg-gray-600 text-gray-300"
                : "text-white"
              }`}
            style={status !== "done" ? { background: color } : {}}>
            {status === "scanning"
              ? <><Loader2 size={14} className="animate-spin" /> Scanning…</>
              : status === "done"
              ? <><RefreshCw size={14} /> Re-connect</>
              : <><Link2 size={14} /> Connect {name}</>
            }
          </button>
        </div>
      </div>

      {/* Features */}
      <div className="flex flex-wrap gap-2 mb-4">
        {features.map((f, i) => (
          <span key={i} className="text-xs bg-gray-800/80 text-gray-400 px-2.5 py-1 rounded-full border border-gray-700">
            ✓ {f}
          </span>
        ))}
      </div>

      {/* Results */}
      {session && status === "done" && (
        <div className="mt-2 border-t border-gray-800 pt-4">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-4 text-sm">
              <span className="text-white font-semibold">{session.email}</span>
              {session.name && <span className="text-gray-400">{session.name}</span>}
            </div>
            <div className="flex items-center gap-3 text-xs text-gray-500">
              <span>{session.total_emails_scanned || 0} emails scanned</span>
              <span className="text-indigo-400 font-semibold">{services.length} services found</span>
            </div>
          </div>

          {/* Stats */}
          {services.length > 0 && (
            <>
              <div className="grid grid-cols-3 gap-3 mb-4">
                {[
                  { label: "Easy to delete", value: services.filter((s:any) => s.difficulty === "EASY").length, color: "#22c55e" },
                  { label: "Medium", value: services.filter((s:any) => s.difficulty === "MEDIUM").length, color: "#f59e0b" },
                  { label: "Hard", value: services.filter((s:any) => ["HARD","VERY_HARD"].includes(s.difficulty)).length, color: "#ef4444" },
                ].map(stat => (
                  <div key={stat.label} className="bg-gray-800/60 rounded-lg p-3 text-center">
                    <p className="text-xl font-bold" style={{ color: stat.color }}>{stat.value}</p>
                    <p className="text-xs text-gray-500 mt-0.5">{stat.label}</p>
                  </div>
                ))}
              </div>

              <button onClick={() => setExpanded(!expanded)}
                className="text-xs text-indigo-400 hover:text-indigo-300 underline mb-3">
                {expanded ? "Hide" : "Show"} all {services.length} services found
              </button>

              {expanded && (
                <div className="max-h-80 overflow-y-auto">
                  {services.map((svc: any, i: number) => (
                    <ServiceRow key={i} svc={svc} />
                  ))}
                </div>
              )}

              {session.manage_url && (
                <a href={session.manage_url} target="_blank" rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 mt-3 text-xs text-indigo-400
                    hover:text-indigo-300 bg-indigo-900/20 px-3 py-1.5 rounded-lg border border-indigo-800/50">
                  <ExternalLink size={11} /> Manage authorized apps in your account
                </a>
              )}
            </>
          )}

          {services.length === 0 && (
            <p className="text-sm text-gray-500 text-center py-4">
              No signup emails found. Your inbox may not have welcome emails in the last 2 years.
            </p>
          )}
        </div>
      )}

      {/* OAuth apps */}
      {session?.oauth_apps && session.oauth_apps.length > 0 && (
        <div className="mt-4 border-t border-gray-800 pt-4">
          <h4 className="text-white text-sm font-semibold mb-2 flex items-center gap-1.5">
            <Shield size={13} className="text-yellow-400" /> Authorized Apps
          </h4>
          {session.oauth_apps.map((app: any, i: number) => (
            <div key={i} className="flex items-center justify-between py-2
              border-b border-gray-800/50 last:border-0 text-sm">
              <div>
                <p className="text-gray-300 font-medium">{app.app || app.clientId || "Unknown App"}</p>
                {app.scope && (
                  <p className="text-xs text-gray-600 truncate max-w-xs">{app.scope}</p>
                )}
                {app.note && (
                  <p className="text-xs text-yellow-500/80">{app.note}</p>
                )}
              </div>
              {app.manage_url && (
                <a href={app.manage_url} target="_blank" rel="noopener noreferrer"
                  className="text-xs text-indigo-400 hover:text-indigo-300">
                  Manage ↗
                </a>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function ConnectPage() {
  const params = useSearchParams();
  const [googleStatus, setGoogleStatus] = useState<"idle"|"scanning"|"done"|"error">("idle");
  const [microsoftStatus, setMicrosoftStatus] = useState<"idle"|"scanning"|"done"|"error">("idle");
  const [googleSession, setGoogleSession] = useState<any>(null);
  const [microsoftSession, setMicrosoftSession] = useState<any>(null);

  // Handle redirect-back from OAuth
  useEffect(() => {
    const session = params.get("session");
    const provider = params.get("provider");
    const error = params.get("error");

    if (error) {
      if (provider === "microsoft") setMicrosoftStatus("error");
      else setGoogleStatus("error");
      return;
    }

    if (session && provider === "google") {
      setGoogleStatus("scanning");
      pollSession(session, "google");
    }
    if (session && provider === "microsoft") {
      setMicrosoftStatus("scanning");
      pollSession(session, "microsoft");
    }
  }, [params]);

  async function pollSession(sessionId: string, provider: "google" | "microsoft") {
    const maxTries = 30;
    for (let i = 0; i < maxTries; i++) {
      await new Promise(r => setTimeout(r, 4000));
      try {
        const r = await axios.get(`${API}/api/oauth/status/${sessionId}`);
        if (r.data.status === "complete") {
          const resultR = await axios.get(
            `${API}/api/oauth/${provider}/results/${sessionId}`
          );
          if (provider === "google") {
            setGoogleSession(resultR.data);
            setGoogleStatus("done");
          } else {
            setMicrosoftSession(resultR.data);
            setMicrosoftStatus("done");
          }
          return;
        }
        if (r.data.status === "error") {
          if (provider === "google") setGoogleStatus("error");
          else setMicrosoftStatus("error");
          return;
        }
      } catch {
        break;
      }
    }
    if (provider === "google") setGoogleStatus("error");
    else setMicrosoftStatus("error");
  }

  const handleConnect = (provider: "google" | "microsoft") => {
    window.location.href = `${API}/api/oauth/${provider}/login`;
  };

  return (
    <div className="min-h-screen bg-gray-950 text-gray-100">
      {/* Header */}
      <div className="bg-gradient-to-br from-gray-900 via-indigo-950/20 to-gray-900
        border-b border-gray-800 px-6 py-8">
        <div className="max-w-4xl mx-auto">
          <div className="flex items-center gap-3 mb-1">
            <div className="p-2 bg-indigo-600 rounded-xl">
              <Link2 size={22} className="text-white" />
            </div>
            <h1 className="text-2xl font-bold text-white">Connect Accounts</h1>
          </div>
          <p className="text-gray-400 text-sm ml-1">
            Authorize read-only access to your inbox to automatically discover every
            service you've ever signed up for — then opt out in bulk.
          </p>
        </div>
      </div>

      <div className="max-w-4xl mx-auto px-6 py-8 space-y-6">

        {/* How it works */}
        <div className="card border-indigo-800/40">
          <h2 className="text-white font-semibold text-sm mb-3 flex items-center gap-2">
            <Eye size={15} className="text-indigo-400" /> How It Works
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-sm">
            {[
              { step: "1", title: "Authorize (read-only)", desc: "We request read-only access to your inbox. We never store emails or send anything without your approval." },
              { step: "2", title: "Scan signup emails", desc: "We search your inbox for 'Welcome', 'Account created', 'Verify your email' messages from the last 2 years." },
              { step: "3", title: "Get opt-out links", desc: "We match found services against our database of 225+ opt-out URLs and generate deletion emails for each." },
            ].map(s => (
              <div key={s.step} className="flex gap-3">
                <div className="w-6 h-6 rounded-full bg-indigo-600 flex items-center justify-center
                  text-white text-xs font-bold flex-shrink-0 mt-0.5">{s.step}</div>
                <div>
                  <p className="text-white font-medium">{s.title}</p>
                  <p className="text-gray-500 text-xs mt-0.5">{s.desc}</p>
                </div>
              </div>
            ))}
          </div>
          <div className="mt-4 flex items-start gap-2 text-xs text-yellow-500/80 bg-yellow-900/10
            border border-yellow-800/30 rounded-lg p-3">
            <AlertTriangle size={13} className="flex-shrink-0 mt-0.5" />
            <span>
              <strong>Privacy first:</strong> We only read email metadata (from, subject, date) —
              never email body content. Access tokens are never stored permanently.
              You can revoke access at any time from your Google/Microsoft account settings.
            </span>
          </div>
        </div>

        {/* Google Card */}
        <ProviderCard
          name="Google / Gmail"
          icon={<Globe size={20} style={{ color: "#4285F4" }} />}
          color="#4285F4"
          description="Scan Gmail for signup emails + see authorized OAuth apps"
          features={[
            "Scan signup emails (last 2 years)",
            "Find 100s of forgotten services",
            "See apps with Google access",
            "Get opt-out links for all found services",
          ]}
          status={googleStatus}
          onConnect={() => handleConnect("google")}
          session={googleSession}
        />

        {/* Microsoft Card */}
        <ProviderCard
          name="Microsoft / Outlook"
          icon={<Mail size={20} style={{ color: "#0078d4" }} />}
          color="#0078d4"
          description="Scan Outlook/Hotmail for signup emails + see authorized apps via Microsoft Graph"
          features={[
            "Scan Outlook signup emails",
            "Microsoft Graph OAuth app list",
            "Works with Hotmail, Live, Outlook.com",
            "Get opt-out links for found services",
          ]}
          status={microsoftStatus}
          onConnect={() => handleConnect("microsoft")}
          session={microsoftSession}
        />

        {/* Setup guide */}
        <div className="card text-sm space-y-4">
          <h2 className="text-white font-semibold flex items-center gap-2">
            <Shield size={15} className="text-green-400" /> Setup OAuth Credentials
            <span className="text-xs text-gray-500 font-normal">(one-time, for self-hosted)</span>
          </h2>

          <div className="space-y-3">
            <div>
              <p className="text-gray-300 font-medium mb-1">Google OAuth Setup</p>
              <ol className="text-gray-500 space-y-1 text-xs list-decimal list-inside">
                <li>Go to <a href="https://console.cloud.google.com" target="_blank" rel="noopener noreferrer" className="text-indigo-400">console.cloud.google.com</a> → Create project</li>
                <li>Enable: Gmail API, Google People API</li>
                <li>OAuth consent screen → External → Add scopes: gmail.readonly, userinfo.email</li>
                <li>Credentials → OAuth 2.0 Client → Web app → Redirect URI: <code className="bg-gray-800 px-1 rounded">http://localhost:8000/api/oauth/google/callback</code></li>
                <li>Copy Client ID + Secret to <code className="bg-gray-800 px-1 rounded">.env</code>: <code className="bg-gray-800 px-1 rounded">GOOGLE_CLIENT_ID=... GOOGLE_CLIENT_SECRET=...</code></li>
              </ol>
            </div>
            <div>
              <p className="text-gray-300 font-medium mb-1">Microsoft OAuth Setup</p>
              <ol className="text-gray-500 space-y-1 text-xs list-decimal list-inside">
                <li>Go to <a href="https://portal.azure.com" target="_blank" rel="noopener noreferrer" className="text-indigo-400">portal.azure.com</a> → App registrations → New</li>
                <li>Supported account types: Personal Microsoft accounts</li>
                <li>Redirect URI: <code className="bg-gray-800 px-1 rounded">http://localhost:8000/api/oauth/microsoft/callback</code></li>
                <li>API permissions: Mail.Read, User.Read</li>
                <li>Certificates & secrets → New client secret</li>
                <li>Add to <code className="bg-gray-800 px-1 rounded">.env</code>: <code className="bg-gray-800 px-1 rounded">MICROSOFT_CLIENT_ID=... MICROSOFT_CLIENT_SECRET=...</code></li>
              </ol>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
