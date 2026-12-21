import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { apiRequest } from "../api/client";
import { ItemCard, Item } from "../components/ItemCard";
import { MatchCard, MatchItem } from "../components/MatchCard";

interface Stats {
  lost_items: number;
  found_items: number;
  possible_matches: number;
  resolved_items: number;
}

export const DashboardPage: React.FC = () => {
  const { user } = useAuth();
  const [stats, setStats] = useState<Stats>({ lost_items: 0, found_items: 0, possible_matches: 0, resolved_items: 0 });
  const [recentReports, setRecentReports] = useState<Item[]>([]);
  const [recentMatches, setRecentMatches] = useState<MatchItem[]>([]);
  const [claimCases, setClaimCases] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      apiRequest<Stats>("/api/users/stats"),
      apiRequest<{ items: Item[] }>("/api/items?limit=4"),
      apiRequest<MatchItem[]>("/api/matches"),
      apiRequest<any[]>("/api/claims"),
    ])
      .then(([st, rep, mat, claimData]) => {
        setStats(st);
        setRecentReports(rep.items || []);
        setRecentMatches(mat.slice(0, 3));
        setClaimCases(claimData || []);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-6">
        <div>
          <h1 className="text-2xl sm:text-3xl font-black text-slate-900 tracking-tight">
            Welcome, {user?.full_name}!
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 mt-1">
            Campus Lost & Found activity overview
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Link
            to="/report-lost"
            className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-bold text-xs transition shadow-sm"
          >
            + Report Lost
          </Link>
          <Link
            to="/report-found"
            className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs transition shadow-sm"
          >
            + Report Found
          </Link>
        </div>
      </div>

      {/* Real SQL Statistics Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { label: "Lost Items", value: stats.lost_items, color: "text-rose-600", bg: "bg-rose-50 border-rose-100" },
          { label: "Found Items", value: stats.found_items, color: "text-emerald-600", bg: "bg-emerald-50 border-emerald-100" },
          { label: "Possible Matches", value: stats.possible_matches, color: "text-blue-600", bg: "bg-blue-50 border-blue-100" },
          { label: "Resolved Items", value: stats.resolved_items, color: "text-slate-700", bg: "bg-slate-100 border-slate-200" },
        ].map((item, idx) => (
          <div key={idx} className={`p-5 rounded-2xl border ${item.bg} flex flex-col justify-between`}>
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">{item.label}</span>
            <span className={`text-3xl font-black ${item.color} mt-2`}>
              {loading ? "..." : item.value}
            </span>
          </div>
        ))}
      </div>

      {/* Possible Matches Section */}
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-bold text-slate-900">Your Possible Matches</h2>
            <p className="text-xs text-slate-500">AI visual similarity matches identified for your items</p>
          </div>
          <Link to="/matches" className="text-xs font-bold text-blue-600 hover:underline">
            View All Matches &rarr;
          </Link>
        </div>

        {recentMatches.length === 0 ? (
          <div className="bg-white border border-slate-200 rounded-2xl p-8 text-center text-slate-500 text-xs">
            No active possible matches yet. Check back when new items are reported!
          </div>
        ) : (
          <div className="space-y-4">
            {recentMatches.map((m) => (
              <MatchCard key={m.id} match={m} />
            ))}
          </div>
        )}
      </div>

      {/* Recent Activity */}
      <section className="space-y-3">
        <h2 className="text-lg font-bold text-slate-900">Claims and recovery progress</h2>
        {loading ? <p className="text-xs text-slate-500">Loading claim activity…</p> : claimCases.length === 0 ? <p className="rounded-xl border bg-white p-4 text-xs text-slate-500">No claims or recovery cases yet.</p> : claimCases.slice(0, 5).map((c:any)=><div key={c.id} className="flex flex-wrap justify-between gap-2 rounded-xl border bg-white p-4 text-xs"><span>Claim #{c.id} · {c.status}</span><span className="font-semibold">Recovery: {c.recovery?.status || "Not started"}</span></div>)}
      </section>

      {/* Recent Activity */}
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-bold text-slate-900">Recent Campus Reports</h2>
          <Link to="/browse" className="text-xs font-bold text-blue-600 hover:underline">
            Browse All &rarr;
          </Link>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          {recentReports.map((it) => (
            <ItemCard key={it.id} item={it} />
          ))}
        </div>
      </div>
    </div>
  );
};
