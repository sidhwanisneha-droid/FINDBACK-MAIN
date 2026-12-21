import React, { useEffect, useState } from "react";
import { apiRequest } from "../api/client";
import { ItemCard, Item } from "../components/ItemCard";

interface ReportsData {
  lost: Item[];
  found: Item[];
  resolved: Item[];
}

export const MyReportsPage: React.FC = () => {
  const [reports, setReports] = useState<ReportsData>({ lost: [], found: [], resolved: [] });
  const [tab, setTab] = useState<"LOST" | "FOUND" | "RESOLVED">("LOST");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiRequest<ReportsData>("/api/items/me/reports")
      .then(setReports)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const currentList = tab === "LOST" ? reports.lost : tab === "FOUND" ? reports.found : reports.resolved;

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      <div className="border-b border-slate-200 pb-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-black text-slate-900 tracking-tight">
            My Reports
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 mt-1">
            Manage your reported lost and found items
          </p>
        </div>

        <div className="flex rounded-xl bg-slate-100 p-1">
          {(["LOST", "FOUND", "RESOLVED"] as const).map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`px-4 py-1.5 text-xs font-bold rounded-lg transition ${
                tab === t ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-900"
              }`}
            >
              {t === "LOST" ? `Lost (${reports.lost.length})` : t === "FOUND" ? `Found (${reports.found.length})` : `Resolved (${reports.resolved.length})`}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="min-h-[40vh] flex items-center justify-center">
          <div className="w-8 h-8 border-4 border-blue-600 border-t-transparent rounded-full animate-spin"></div>
        </div>
      ) : currentList.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-3xl p-12 text-center text-slate-500 text-xs">
          No reports found in this category.
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-5">
          {currentList.map((item) => (
            <ItemCard key={item.id} item={item} />
          ))}
        </div>
      )}
    </div>
  );
};
