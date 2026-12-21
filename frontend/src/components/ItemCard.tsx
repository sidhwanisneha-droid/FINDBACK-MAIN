import React from "react";
import { Link } from "react-router-dom";

export interface Item {
  id: number;
  type: "LOST" | "FOUND";
  title: string;
  description: string;
  category?: string | null;
  image_path: string;
  campus_location: string;
  location_details?: string;
  date_time: string;
  handover_status?: string;
  status: string;
  owner_name?: string;
}

export const ItemCard: React.FC<{ item: Item }> = ({ item }) => {
  const isLost = item.type === "LOST";
  const dateStr = new Date(item.date_time).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });

  return (
    <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-sm hover:shadow-md transition flex flex-col group">
      {/* Image Container */}
      <div className="relative h-48 bg-slate-100 overflow-hidden">
        <img
          src={item.image_path}
          alt={item.title}
          className="w-full h-full object-cover group-hover:scale-105 transition duration-300"
          onError={(e) => {
            (e.target as HTMLImageElement).src =
              "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='100' height='100' viewBox='0 0 24 24' fill='none' stroke='%2394a3b8' stroke-width='1.5'%3E%3Crect width='18' height='18' x='3' y='3' rx='2'/%3E%3Ccircle cx='9' cy='9' r='2'/%3E%3Cpath d='m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21'/%3E%3C/svg%3E";
          }}
        />
        {/* Type Badge */}
        <span
          className={`absolute top-3 left-3 px-2.5 py-0.5 rounded-full text-xs font-bold shadow-sm ${
            isLost ? "bg-rose-600 text-white" : "bg-emerald-600 text-white"
          }`}
        >
          {item.type}
        </span>

        {/* Handover Badge for Found Items */}
        {item.type === "FOUND" && item.handover_status === "Handed to Reception" && (
          <span className="absolute bottom-3 left-3 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-amber-500 text-white shadow">
            Available at Reception
          </span>
        )}
      </div>

      {/* Content */}
      <div className="p-4 flex-1 flex flex-col justify-between space-y-3">
        <div>
          <div className="flex items-center justify-between text-xs text-slate-500 mb-1">
            <span className="font-medium text-slate-600">{item.campus_location}</span>
            <span>{dateStr}</span>
          </div>
          <h3 className="font-bold text-slate-900 text-base line-clamp-1 group-hover:text-blue-600 transition">
            {item.title}
          </h3>
          <p className="text-xs text-slate-600 line-clamp-2 mt-1">
            {item.description}
          </p>
        </div>

        <div className="pt-3 border-t border-slate-100 flex items-center justify-between">
          <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-600">
            {item.status.replace("_", " ")}
          </span>
          <Link
            to={`/items/${item.id}`}
            className="text-xs font-bold text-blue-600 hover:text-blue-800 transition"
          >
            View Details &rarr;
          </Link>
        </div>
      </div>
    </div>
  );
};
