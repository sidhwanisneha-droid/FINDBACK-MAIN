import React, { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { Item } from "../components/ItemCard";

export const ItemDetailsPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [item, setItem] = useState<Item | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionLoading, setActionLoading] = useState(false);
  const [verificationQuestion, setVerificationQuestion] = useState("");
  const [verificationAnswer, setVerificationAnswer] = useState("");
  const [verificationMessage, setVerificationMessage] = useState("");

  useEffect(() => {
    apiRequest<Item>(`/api/items/${id}`)
      .then(setItem)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [id]);

  const handleMarkResolved = async () => {
    if (!item) return;
    setActionLoading(true);
    try {
      await apiRequest(`/api/items/${item.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: "RESOLVED" }),
      });
      setItem({ ...item, status: "RESOLVED" });
    } catch (err: any) {
      alert(err.message || "Failed to update status.");
    } finally {
      setActionLoading(false);
    }
  };

  const handleDelete = async () => {
    if (!item || !window.confirm("Are you sure you want to delete this report?")) return;
    try {
      await apiRequest(`/api/items/${item.id}`, { method: "DELETE" });
      navigate("/my-reports");
    } catch (err: any) {
      alert(err.message || "Failed to delete item.");
    }
  };

  const saveVerification = async (e: React.FormEvent) => {
    e.preventDefault(); if (!item) return;
    setActionLoading(true); setVerificationMessage("");
    try {
      await apiRequest(`/api/items/${item.id}/verification`, { method: "PUT", body: JSON.stringify({ question: verificationQuestion, answer: verificationAnswer }) });
      setVerificationAnswer(""); setVerificationMessage("Private verification saved.");
    } catch (err: any) { setVerificationMessage(err.message || "Could not save verification."); }
    finally { setActionLoading(false); }
  };

  if (loading) {
    return (
      <div className="min-h-[50vh] flex items-center justify-center">
        <div className="w-8 h-8 border-4 border-blue-600 border-t-transparent rounded-full animate-spin"></div>
      </div>
    );
  }

  if (error || !item) {
    return (
      <div className="max-w-2xl mx-auto px-4 py-16 text-center text-slate-500">
        <p>{error || "Item not found."}</p>
      </div>
    );
  }

  const isOwner = user && user.id === (item as any).user_id;

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-10">
      <div className="bg-white border border-slate-200 rounded-3xl overflow-hidden shadow-sm grid grid-cols-1 md:grid-cols-2">
        {/* Photo Container */}
        <div className="relative bg-slate-100 min-h-[300px] md:min-h-full">
          <img
            src={item.image_path}
            alt={item.title}
            className="w-full h-full object-cover"
          />
          <span className={`absolute top-4 left-4 px-3 py-1 rounded-full text-xs font-bold text-white shadow ${
            item.type === "LOST" ? "bg-rose-600" : "bg-emerald-600"
          }`}>
            {item.type}
          </span>
        </div>

        {/* Details Panel */}
        <div className="p-6 sm:p-8 flex flex-col justify-between space-y-6">
          <div className="space-y-4">
            <div>
              <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700">
                {item.status.replace("_", " ")}
              </span>
              <h1 className="text-2xl font-black text-slate-900 tracking-tight mt-2">{item.title}</h1>
            </div>

            {item.type === "FOUND" && item.handover_status === "Handed to Reception" && (
              <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs flex items-center gap-2">
                <span className="text-base">📍</span>
                <div>
                  <strong className="block">Available at Reception</strong>
                  <span>The owner can collect this item directly from campus reception after verification.</span>
                </div>
              </div>
            )}

            <div className="space-y-2 text-xs text-slate-600">
              <p><strong>Campus Location:</strong> {item.campus_location}</p>
              {item.location_details && <p><strong>Specific Details:</strong> {item.location_details}</p>}
              <p><strong>Date Reported:</strong> {new Date(item.date_time).toLocaleDateString()}</p>
              <p><strong>Reported By:</strong> {item.owner_name || "Campus Member"}</p>
            </div>

            <div>
              <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider mb-1">Description</h3>
              <p className="text-xs text-slate-700 leading-relaxed bg-slate-50 p-3 rounded-xl border border-slate-100">
                {item.description}
              </p>
            </div>
          </div>

          {/* Owner Actions */}
          {isOwner && (
            <div className="pt-4 border-t border-slate-100 flex flex-wrap gap-2">
              {item.type === "FOUND" && <form onSubmit={saveVerification} className="w-full rounded-xl bg-amber-50 p-4 space-y-2"><strong className="text-xs">Private ownership check</strong><input required minLength={5} maxLength={500} value={verificationQuestion} onChange={e=>setVerificationQuestion(e.target.value)} placeholder="Private question, e.g. What sticker is attached?" className="w-full rounded-lg border p-2 text-xs"/><input required minLength={2} maxLength={300} type="password" value={verificationAnswer} onChange={e=>setVerificationAnswer(e.target.value)} placeholder="Expected answer (stored as a hash)" className="w-full rounded-lg border p-2 text-xs"/><button disabled={actionLoading} className="rounded-lg bg-amber-700 px-3 py-2 text-xs font-bold text-white">Save private verification</button>{verificationMessage && <p role="status" className="text-xs">{verificationMessage}</p>}</form>}
              {item.status !== "RESOLVED" && (
                <button
                  onClick={handleMarkResolved}
                  disabled={actionLoading}
                  className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition shadow-sm"
                >
                  Mark as Resolved
                </button>
              )}
              <button
                onClick={handleDelete}
                className="px-4 py-2 rounded-xl border border-rose-200 text-rose-600 hover:bg-rose-50 text-xs font-bold transition"
              >
                Delete Report
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
