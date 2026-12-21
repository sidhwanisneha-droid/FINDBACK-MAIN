import React from "react";
import { Link } from "react-router-dom";
import { Item } from "./ItemCard";

export interface MatchItem {
  id: number;
  lost_item_id: number;
  found_item_id: number;
  image_similarity: number;
  text_similarity: number;
  location_relevance: number;
  date_relevance: number;
  category_compatibility: number;
  context_score: number;
  threshold: number;
  decision: string;
  similarity_score: number;
  status: string;
  created_at: string;
  lost_item: Item;
  found_item: Item;
  is_lost_owner?: boolean;
  is_found_reporter?: boolean;
}

export const MatchCard: React.FC<{
  match: MatchItem;
  onReject?: (id: number) => void;
}> = ({ match, onReject }) => {
  const percentage = (match.similarity_score * 100).toFixed(1);
  const imgPct = (match.image_similarity * 100).toFixed(1);
  const txtPct = (match.text_similarity * 100).toFixed(1);

  return (
    <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-sm hover:shadow-md transition p-5 space-y-4">
      {/* Header with similarity badge */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div className="flex items-center gap-2">
          <span className="px-2.5 py-1 rounded-full text-xs font-bold bg-blue-50 text-blue-700 border border-blue-200">
            Possible Match
          </span>
          <span className="text-sm font-extrabold text-blue-600 font-mono">
            {percentage}% Combined Similarity
          </span>
        </div>
        <div className="text-xs text-slate-500 flex items-center gap-3">
          <span>Image: <strong>{imgPct}%</strong></span>
          <span>Description: <strong>{txtPct}%</strong></span>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-[11px]" aria-label="Match score comparison">
        {[['Image', match.image_similarity], ['Text', match.text_similarity], ['Location', match.location_relevance], ['Date', match.date_relevance], ['Category', match.category_compatibility]].map(([label, value]) => <div key={String(label)} className="rounded-lg bg-slate-50 p-2"><div className="text-slate-500">{label}</div><strong>{(Number(value) * 100).toFixed(0)}%</strong></div>)}
        <div className="col-span-2 sm:col-span-5 text-slate-500">Decision: {match.decision} · threshold {(match.threshold * 100).toFixed(0)}%</div>
      </div>

      {/* Comparison Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Lost Item Column */}
        <div className="bg-rose-50/50 border border-rose-100 rounded-xl p-3 flex gap-3">
          <img
            src={match.lost_item?.image_path}
            alt={match.lost_item?.title}
            className="w-20 h-20 rounded-lg object-cover bg-white border border-rose-200 flex-shrink-0"
          />
          <div className="flex-1 min-w-0">
            <span className="text-[10px] font-bold text-rose-700 uppercase tracking-wider">Lost Item</span>
            <h4 className="font-bold text-slate-900 text-sm truncate">{match.lost_item?.title}</h4>
            <p className="text-xs text-slate-600 line-clamp-2 mt-0.5">{match.lost_item?.description}</p>
            <p className="text-[11px] text-slate-500 mt-1">Location: <strong>{match.lost_item?.campus_location}</strong></p>
          </div>
        </div>

        {/* Found Item Column */}
        <div className="bg-emerald-50/50 border border-emerald-100 rounded-xl p-3 flex gap-3">
          <img
            src={match.found_item?.image_path}
            alt={match.found_item?.title}
            className="w-20 h-20 rounded-lg object-cover bg-white border border-emerald-200 flex-shrink-0"
          />
          <div className="flex-1 min-w-0">
            <span className="text-[10px] font-bold text-emerald-700 uppercase tracking-wider">Found Item</span>
            <h4 className="font-bold text-slate-900 text-sm truncate">{match.found_item?.title}</h4>
            <p className="text-xs text-slate-600 line-clamp-2 mt-0.5">{match.found_item?.description}</p>
            <p className="text-[11px] text-slate-500 mt-1">Location: <strong>{match.found_item?.campus_location}</strong></p>
            {match.found_item?.handover_status === "Handed to Reception" && (
              <span className="inline-block mt-1 text-[10px] font-semibold px-2 py-0.5 rounded bg-amber-100 text-amber-800">
                Available at Reception
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Action Buttons */}
      <div className="pt-2 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100">
        <div className="text-xs text-slate-500">
          Status: <span className="font-semibold text-slate-700">{match.status}</span>
        </div>
        <div className="flex items-center gap-2">
          {onReject && match.status !== "REJECTED" && (
            <button
              onClick={() => onReject(match.id)}
              className="px-3 py-1.5 text-xs font-semibold text-slate-600 hover:text-rose-600 border border-slate-200 hover:border-rose-200 rounded-lg transition"
            >
              Not a Match
            </button>
          )}
          <Link
            to={`/matches/${match.id}`}
            className="px-3.5 py-1.5 text-xs font-semibold bg-blue-600 hover:bg-blue-700 text-white rounded-lg transition shadow-sm"
          >
            View Match & Contact &rarr;
          </Link>
        </div>
      </div>
    </div>
  );
};
