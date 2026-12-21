import React from "react";
import { Logo } from "./Logo";

export const Footer: React.FC = () => {
  return (
    <footer className="bg-white border-t border-slate-200 py-10 mt-auto">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-6">
          <div>
            <Logo size="sm" />
            <p className="text-xs text-slate-500 mt-2 max-w-sm">
              Connecting students across campus through privacy-friendly, lightweight AI visual search.
            </p>
          </div>
          <div className="text-xs text-slate-500 space-y-1">
            <p className="font-semibold text-slate-700">Campus Verification Notice</p>
            <p>The AI produces similarity-based possible matches and does not establish proof of ownership.</p>
            <p>© {new Date().getFullYear()} FindBack. All rights reserved.</p>
          </div>
        </div>
      </div>
    </footer>
  );
};
