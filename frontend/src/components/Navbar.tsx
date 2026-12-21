import React, { useState, useEffect } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { Logo } from "./Logo";
import { apiRequest } from "../api/client";

export const Navbar: React.FC = () => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);

  useEffect(() => {
    if (user) {
      apiRequest<any[]>("/api/notifications")
        .then((notifs) => {
          const unread = notifs.filter((n) => !n.is_read).length;
          setUnreadCount(unread);
        })
        .catch(() => {});
    }
  }, [user]);

  return (
    <header className="sticky top-0 z-40 bg-white/90 backdrop-blur-md border-b border-slate-200">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
        <Logo />

        {/* Desktop Nav */}
        <nav className="hidden md:flex items-center gap-6 text-sm font-medium text-slate-600">
          <Link to="/browse" className="hover:text-blue-600 transition">Browse Items</Link>
          {user && (
            <>
              <Link to="/dashboard" className="hover:text-blue-600 transition">Dashboard</Link>
              <Link to="/matches" className="hover:text-blue-600 transition relative">
                Matches
                {unreadCount > 0 && (
                  <span className="ml-1.5 px-1.5 py-0.5 text-[10px] font-bold rounded-full bg-blue-600 text-white">
                    {unreadCount}
                  </span>
                )}
              </Link>
              <Link to="/my-reports" className="hover:text-blue-600 transition">My Reports</Link>
            </>
          )}
        </nav>

        {/* Desktop Actions */}
        <div className="hidden md:flex items-center gap-3">
          {user ? (
            <div className="flex items-center gap-3">
              <Link
                to="/report-lost"
                className="px-3.5 py-1.5 text-xs font-semibold rounded-lg bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-100 transition"
              >
                + Report Lost
              </Link>
              <Link
                to="/report-found"
                className="px-3.5 py-1.5 text-xs font-semibold rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-200 hover:bg-emerald-100 transition"
              >
                + Report Found
              </Link>
              <Link to="/profile" className="text-xs font-semibold text-slate-700 hover:text-blue-600 px-2 py-1">
                {user.full_name.split(" ")[0]}
              </Link>
              <button
                onClick={() => { logout(); navigate("/"); }}
                className="text-xs text-slate-600 hover:text-rose-600 transition"
              >
                Logout
              </button>
            </div>
          ) : (
            <div className="flex items-center gap-3">
              <Link to="/login" className="text-sm font-semibold text-slate-700 hover:text-blue-600 transition px-3 py-1.5">
                Sign In
              </Link>
              <Link
                to="/signup"
                className="px-4 py-2 text-sm font-semibold rounded-xl bg-blue-600 hover:bg-blue-700 text-white transition shadow-sm"
              >
                Get Started
              </Link>
            </div>
          )}
        </div>

        {/* Mobile Hamburger */}
        <button
          onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
          className="md:hidden p-2 rounded-lg text-slate-600 hover:bg-slate-100"
        >
          <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d={mobileMenuOpen ? "M6 18L18 6M6 6l12 12" : "M4 6h16M4 12h16M4 18h16"} />
          </svg>
        </button>
      </div>

      {/* Mobile Menu */}
      {mobileMenuOpen && (
        <div className="md:hidden border-b border-slate-200 bg-white px-4 py-3 space-y-2">
          <Link to="/browse" onClick={() => setMobileMenuOpen(false)} className="block py-1.5 text-sm font-medium text-slate-700">Browse Items</Link>
          {user ? (
            <>
              <Link to="/dashboard" onClick={() => setMobileMenuOpen(false)} className="block py-1.5 text-sm font-medium text-slate-700">Dashboard</Link>
              <Link to="/matches" onClick={() => setMobileMenuOpen(false)} className="block py-1.5 text-sm font-medium text-slate-700">Matches ({unreadCount})</Link>
              <Link to="/my-reports" onClick={() => setMobileMenuOpen(false)} className="block py-1.5 text-sm font-medium text-slate-700">My Reports</Link>
              <Link to="/profile" onClick={() => setMobileMenuOpen(false)} className="block py-1.5 text-sm font-medium text-slate-700">Profile</Link>
              <div className="pt-2 flex gap-2">
                <Link to="/report-lost" onClick={() => setMobileMenuOpen(false)} className="flex-1 text-center py-2 text-xs font-semibold rounded-lg bg-rose-50 text-rose-700 border border-rose-200">Lost</Link>
                <Link to="/report-found" onClick={() => setMobileMenuOpen(false)} className="flex-1 text-center py-2 text-xs font-semibold rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-200">Found</Link>
              </div>
              <button onClick={() => { logout(); setMobileMenuOpen(false); navigate("/"); }} className="w-full text-left py-1.5 text-sm text-rose-600 font-medium">Logout</button>
            </>
          ) : (
            <div className="pt-2 space-y-2">
              <Link to="/login" onClick={() => setMobileMenuOpen(false)} className="block text-center py-2 text-sm font-medium text-slate-700 border border-slate-200 rounded-xl">Sign In</Link>
              <Link to="/signup" onClick={() => setMobileMenuOpen(false)} className="block text-center py-2 text-sm font-medium text-white bg-blue-600 rounded-xl">Get Started</Link>
            </div>
          )}
        </div>
      )}
    </header>
  );
};
