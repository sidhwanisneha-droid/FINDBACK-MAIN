import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "../api/client";
import { ItemCard, Item } from "../components/ItemCard";

export const LandingPage: React.FC = () => {
  const [recentItems, setRecentItems] = useState<Item[]>([]);

  useEffect(() => {
    apiRequest<{ items: Item[] }>("/api/items?limit=4")
      .then((res) => setRecentItems(res.items || []))
      .catch(() => {});
  }, []);

  return (
    <div className="space-y-16 pb-16">
      {/* Hero Section */}
      <section className="relative overflow-hidden bg-gradient-to-b from-blue-50/70 via-white to-slate-50 pt-20 pb-16 border-b border-slate-200">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 text-center space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-blue-100/80 text-blue-800 text-xs font-semibold">
            <span className="w-2 h-2 rounded-full bg-blue-600"></span>
            Campus AI Lost & Found Network
          </div>

          <h1 className="text-4xl sm:text-6xl font-black text-slate-900 tracking-tight leading-tight">
            FIND WHAT YOU LOST.<br />
            <span className="text-blue-600">HELP SOMEONE FIND IT.</span>
          </h1>

          <p className="text-base sm:text-xl text-slate-600 max-w-2xl mx-auto leading-relaxed">
            FindBack connects students with lost and found items across campus using lightweight visual AI matching.
          </p>

          <div className="pt-4 flex flex-col sm:flex-row items-center justify-center gap-4">
            <Link
              to="/report-lost"
              className="w-full sm:w-auto px-8 py-4 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-bold text-sm transition shadow-md shadow-rose-600/20"
            >
              REPORT LOST ITEM
            </Link>
            <Link
              to="/report-found"
              className="w-full sm:w-auto px-8 py-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-sm transition shadow-md shadow-emerald-600/20"
            >
              REPORT FOUND ITEM
            </Link>
          </div>
        </div>
      </section>

      {/* Visual Explanation Flow */}
      <section className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="text-center space-y-2 mb-10">
          <h2 className="text-2xl font-bold text-slate-900">How It Works</h2>
          <p className="text-sm text-slate-600">A seamless, privacy-preserving visual search workflow</p>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-center">
          {[
            { step: "1", title: "Lost Item", desc: "Report details & area", icon: "🎒" },
            { step: "2", title: "Upload Photo", desc: "Real image preview", icon: "📸" },
            { step: "3", title: "FindBack AI Matching", desc: "MobileNetV3 + FAISS", icon: "⚡" },
            { step: "4", title: "Possible Match", desc: "Real similarity score", icon: "🎯" },
            { step: "5", title: "Connect", desc: "Drop message securely", icon: "💬" },
            { step: "6", title: "Return Item", desc: "Or collect at Reception", icon: "🤝" },
          ].map((item, idx) => (
            <div key={idx} className="bg-white border border-slate-200 rounded-2xl p-4 shadow-sm flex flex-col items-center justify-center space-y-2">
              <span className="text-2xl">{item.icon}</span>
              <span className="w-5 h-5 rounded-full bg-blue-100 text-blue-700 text-[11px] font-bold flex items-center justify-center">
                {item.step}
              </span>
              <h3 className="font-bold text-xs text-slate-900">{item.title}</h3>
              <p className="text-[10px] text-slate-500">{item.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Features Section */}
      <section className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="bg-blue-600 text-white rounded-3xl p-8 sm:p-12 shadow-xl grid grid-cols-1 md:grid-cols-3 gap-8">
          <div className="space-y-2">
            <div className="text-3xl">🔋</div>
            <h3 className="text-lg font-bold">Lightweight & Fast</h3>
            <p className="text-xs text-blue-100 leading-relaxed">
              Powered by MobileNetV3-Small and FAISS CPU, running efficiently without draining power or battery.
            </p>
          </div>
          <div className="space-y-2">
            <div className="text-3xl">🛡️</div>
            <h3 className="text-lg font-bold">Privacy First</h3>
            <p className="text-xs text-blue-100 leading-relaxed">
              No personal room numbers or private contact details are published. Communication happens securely through match messaging.
            </p>
          </div>
          <div className="space-y-2">
            <div className="text-3xl">🏛️</div>
            <h3 className="text-lg font-bold">Reception Handover</h3>
            <p className="text-xs text-blue-100 leading-relaxed">
              Finders can securely hand items to campus reception. Owners can view handover status and collect directly.
            </p>
          </div>
        </div>
      </section>

      {/* Recent Reports */}
      {recentItems.length > 0 && (
        <section className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex items-center justify-between mb-6">
            <div>
              <h2 className="text-2xl font-bold text-slate-900">Recent Campus Reports</h2>
              <p className="text-xs text-slate-500 mt-0.5">Real-time reports from fellow campus members</p>
            </div>
            <Link to="/browse" className="text-xs font-bold text-blue-600 hover:text-blue-800 transition">
              Browse All &rarr;
            </Link>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
            {recentItems.map((item) => (
              <ItemCard key={item.id} item={item} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
};
