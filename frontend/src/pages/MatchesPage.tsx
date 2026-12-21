import React, { useEffect, useState } from "react";
import { apiRequest } from "../api/client";
import { MatchCard, MatchItem } from "../components/MatchCard";

export const MatchesPage: React.FC = () => {
  const [matches, setMatches] = useState<MatchItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<"ALL" | "PENDING" | "ACCEPTED" | "REJECTED">("ALL");

  const fetchMatches = async () => {
    setLoading(true);
    try {
      const data = await apiRequest<MatchItem[]>("/api/matches");
      setMatches(data || []);
    } catch (_) {
      setMatches([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchMatches();
  }, []);

  const handleReject = async (matchId: number) => {
    if (!window.confirm("Are you sure this is NOT a match?")) return;
    try {
      await apiRequest(`/api/matches/${matchId}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: "REJECTED" }),
      });
      fetchMatches();
    } catch (err: any) {
      alert(err.message || "Failed to update match.");
    }
  };

  const filteredMatches = matches.filter((m) => filter === "ALL" || m.status === filter);

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-black text-slate-900 tracking-tight">
            Possible Matches
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 mt-1">
            Visual and descriptive similarities calculated by FindBack AI
          </p>
        </div>

        <div className="flex rounded-xl bg-slate-100 p-1">
          {(["ALL", "PENDING", "ACCEPTED", "REJECTED"] as const).map((st) => (
            <button
              key={st}
              onClick={() => setFilter(st)}
              className={`px-3 py-1.5 text-xs font-bold rounded-lg transition ${
                filter === st ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-900"
              }`}
            >
              {st}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="min-h-[40vh] flex items-center justify-center">
          <div className="w-8 h-8 border-4 border-blue-600 border-t-transparent rounded-full animate-spin"></div>
        </div>
      ) : filteredMatches.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-3xl p-12 text-center text-slate-500 text-xs">
          No matches found under this filter.
        </div>
      ) : (
        <div className="space-y-4">
          {filteredMatches.map((m) => (
            <MatchCard key={m.id} match={m} onReject={handleReject} />
          ))}
        </div>
      )}
    </div>
  );
};
