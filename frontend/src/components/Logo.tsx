import React from "react";
import { Link } from "react-router-dom";

export const Logo: React.FC<{ size?: "sm" | "md" | "lg" }> = ({ size = "md" }) => {
  const iconSize = size === "sm" ? "w-7 h-7" : size === "lg" ? "w-11 h-11" : "w-9 h-9";
  const textClass = size === "sm" ? "text-lg" : size === "lg" ? "text-2xl" : "text-xl";
  const subClass = size === "sm" ? "text-[9px]" : size === "lg" ? "text-xs" : "text-[10px]";

  return (
    <Link to="/" className="inline-flex items-center gap-2.5 group">
      <div className={`${iconSize} rounded-xl bg-blue-600 flex items-center justify-center text-white shadow-md shadow-blue-500/20 group-hover:bg-blue-700 transition`}>
        <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7z" />
          <circle cx="12" cy="9" r="2.5" fill="white" />
        </svg>
      </div>
      <div className="flex flex-col">
        <span className={`font-black tracking-tight text-slate-900 ${textClass} leading-none`}>
          Find<span className="text-blue-600">Back</span>
        </span>
        <span className={`${subClass} font-semibold tracking-wider text-slate-600 uppercase mt-0.5`}>
          From Lost to Found
        </span>
      </div>
    </Link>
  );
};
