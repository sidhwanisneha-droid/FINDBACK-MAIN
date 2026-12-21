import React, { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { MatchItem } from "../components/MatchCard";

interface ContactMessage {
  id: number;
  sender_name: string;
  sender_id: number;
  message: string;
  created_at: string;
}

export const MatchDetailsPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const [match, setMatch] = useState<MatchItem | null>(null);
  const [messages, setMessages] = useState<ContactMessage[]>([]);
  const [newMessage, setNewMessage] = useState("");
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [claimAnswer, setClaimAnswer] = useState("");
  const [claims, setClaims] = useState<any[]>([]);
  const [claimMessage, setClaimMessage] = useState("");

  const fetchData = async () => {
    try {
      const matchData = await apiRequest<MatchItem>(`/api/matches/${id}`);
      setMatch(matchData);
      const msgData = await apiRequest<ContactMessage[]>(`/api/contact/${id}`);
      setMessages(msgData || []);
      const claimData = await apiRequest<any[]>("/api/claims"); setClaims(claimData || []);
    } catch (err: any) {
      setError(err.message || "Failed to load match details.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [id]);

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newMessage.trim() || !match) return;

    setSending(true);
    try {
      await apiRequest("/api/contact", {
        method: "POST",
        body: JSON.stringify({ match_id: match.id, message: newMessage.trim() }),
      });
      setNewMessage("");
      fetchData();
    } catch (err: any) {
      alert(err.message || "Failed to send message.");
    } finally {
      setSending(false);
    }
  };

  const setMatchStatus = async (status: "ACCEPTED" | "REJECTED") => { if (!match) return; try { await apiRequest(`/api/matches/${match.id}`, { method: "PUT", body: JSON.stringify({status}) }); await fetchData(); } catch (e: any) { setClaimMessage(e.message); } };
  const createClaim = async (e: React.FormEvent) => { e.preventDefault(); if (!match) return; setClaimMessage(""); try { await apiRequest("/api/claims", {method:"POST", body:JSON.stringify({item_id:match.found_item_id,match_id:match.id,answer:claimAnswer})}); setClaimAnswer(""); setClaimMessage("Claim submitted to the found-item reporter for verification."); await fetchData(); } catch(e:any) { setClaimMessage(e.message); } };
  const reviewClaim = async (claimId:number, decision:"APPROVED"|"REJECTED") => { const reviewer_note = decision === "REJECTED" ? window.prompt("Reason for rejecting this claim (required):") : undefined; if (decision === "REJECTED" && !reviewer_note?.trim()) return; try { await apiRequest(`/api/claims/${claimId}`, {method:"PUT",body:JSON.stringify({decision, reviewer_note})}); await fetchData(); } catch(e:any) { setClaimMessage(e.message); } };
  const recoveryAction = async (caseId:number, action:string) => { try { await apiRequest(`/api/recovery/${caseId}`, {method:"PUT",body:JSON.stringify({action, ...(action === "SCHEDULE" ? {scheduled_at:new Date(Date.now()+3600000).toISOString()} : {})})}); await fetchData(); } catch(e:any) { setClaimMessage(e.message); } };

  if (loading) {
    return (
      <div className="min-h-[50vh] flex items-center justify-center">
        <div className="w-8 h-8 border-4 border-blue-600 border-t-transparent rounded-full animate-spin"></div>
      </div>


    );
  }

  if (error || !match) {
    return (
      <div className="max-w-2xl mx-auto px-4 py-16 text-center text-slate-500">
        <p>{error || "Match not found."}</p>
      </div>
    );
  }

  const combinedPct = (match.similarity_score * 100).toFixed(1);
  const imagePct = (match.image_similarity * 100).toFixed(1);
  const textPct = (match.text_similarity * 100).toFixed(1);

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <Link to="/matches" className="text-xs font-bold text-blue-600 hover:underline">
            &larr; Back to Matches
          </Link>
          <h1 className="text-2xl font-black text-slate-900 tracking-tight mt-1">
            Match Comparison & Verification
          </h1>
        </div>
        <div className="text-right">
          <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-blue-50 text-blue-700 border border-blue-200">
            Possible Match
          </span>
          <p className="text-xl font-black text-blue-600 font-mono mt-0.5">{combinedPct}%</p>
        </div>
      </div>

      {/* Similarity Score Breakdown Card */}
      <div className="bg-white border border-slate-200 rounded-3xl p-5 shadow-sm space-y-3">
        <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider">
          AI Similarity Breakdown
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-center">
          <div className="bg-slate-50 border border-slate-100 p-3 rounded-2xl">
            <span className="text-xs text-slate-500 block">MobileNetV3-Small Visual</span>
            <span className="text-2xl font-black text-slate-900 font-mono">{imagePct}%</span>
          </div>
          <div className="bg-slate-50 border border-slate-100 p-3 rounded-2xl">
            <span className="text-xs text-slate-500 block">Description TF-IDF</span>
            <span className="text-2xl font-black text-slate-900 font-mono">{textPct}%</span>
          </div>
          <div className="bg-blue-50 border border-blue-100 p-3 rounded-2xl">
            <span className="text-xs text-blue-700 font-semibold block">Combined Score</span>
            <span className="text-2xl font-black text-blue-600 font-mono">{combinedPct}%</span>
          </div>
        </div>
        <p className="text-[11px] text-slate-500 text-center italic">
          Note: Visual similarity is an indicator to facilitate identification, not proof of ownership.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left"><thead><tr className="text-slate-500 border-b"><th className="p-2">Signal</th><th className="p-2">Relevance</th><th className="p-2">Contribution</th></tr></thead><tbody>
            {[["Image", match.image_similarity, "weighted visual similarity"], ["Text", match.text_similarity, "weighted TF-IDF similarity"], ["Location", match.location_relevance, "same campus location"], ["Date", match.date_relevance, "within 30-day decay window"], ["Category", match.category_compatibility, "category agreement; unknown is zero"]].map(([name, value, note]) => <tr className="border-b last:border-0" key={String(name)}><td className="p-2 font-semibold">{name}</td><td className="p-2">{(Number(value) * 100).toFixed(1)}%</td><td className="p-2 text-slate-500">{note}</td></tr>)}
            <tr className="font-bold"><td className="p-2">Final score</td><td className="p-2">{combinedPct}%</td><td className="p-2">{match.decision}; threshold {(match.threshold * 100).toFixed(1)}%</td></tr>
          </tbody></table>
        </div>
      </div>

      {/* Side-by-side Items Comparison */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Lost Item */}
        <div className="bg-white border border-slate-200 rounded-3xl overflow-hidden shadow-sm flex flex-col">
          <div className="h-56 bg-slate-100 relative">
            <img src={match.lost_item?.image_path} alt="Lost" className="w-full h-full object-cover" />
            <span className="absolute top-3 left-3 px-3 py-1 rounded-full text-xs font-bold bg-rose-600 text-white">
              LOST ITEM
            </span>
          </div>
          <div className="p-5 space-y-3 flex-1 flex flex-col justify-between">
            <div>
              <h3 className="text-lg font-bold text-slate-900">{match.lost_item?.title}</h3>
              <p className="text-xs text-slate-600 mt-1">{match.lost_item?.description}</p>
            </div>
            <div className="text-xs text-slate-500 border-t border-slate-100 pt-3 space-y-1">
              <p><strong>Campus Location:</strong> {match.lost_item?.campus_location}</p>
              <p><strong>Reported By:</strong> {match.lost_item?.owner_name || "Owner"}</p>
            </div>
          </div>
        </div>

        {/* Found Item */}
        <div className="bg-white border border-slate-200 rounded-3xl overflow-hidden shadow-sm flex flex-col">
          <div className="h-56 bg-slate-100 relative">
            <img src={match.found_item?.image_path} alt="Found" className="w-full h-full object-cover" />
            <span className="absolute top-3 left-3 px-3 py-1 rounded-full text-xs font-bold bg-emerald-600 text-white">
              FOUND ITEM
            </span>
            {match.found_item?.handover_status === "Handed to Reception" && (
              <span className="absolute bottom-3 left-3 px-3 py-1 rounded-lg text-xs font-bold bg-amber-500 text-white shadow">
                Available at Reception
              </span>
            )}
          </div>
          <div className="p-5 space-y-3 flex-1 flex flex-col justify-between">
            <div>
              <h3 className="text-lg font-bold text-slate-900">{match.found_item?.title}</h3>
              <p className="text-xs text-slate-600 mt-1">{match.found_item?.description}</p>
            </div>
            <div className="text-xs text-slate-500 border-t border-slate-100 pt-3 space-y-1">
              <p><strong>Where Found:</strong> {match.found_item?.campus_location}</p>
              <p><strong>Handover:</strong> {match.found_item?.handover_status || "I have the item"}</p>
            </div>
          </div>
        </div>
      </div>

      <section className="rounded-2xl border bg-white p-5 space-y-3">
        <h2 className="font-bold">Claim and recovery</h2>
        {match.status === "PENDING" && <button onClick={()=>setMatchStatus("ACCEPTED")} className="rounded-lg bg-blue-600 px-3 py-2 text-xs font-bold text-white">Accept possible match</button>}
        {match.status === "PENDING" && <button onClick={()=>setMatchStatus("REJECTED")} className="ml-2 rounded-lg border px-3 py-2 text-xs">Reject match</button>}
        {match.status === "ACCEPTED" && match.is_lost_owner && <form onSubmit={createClaim} className="flex gap-2"><input required value={claimAnswer} onChange={e=>setClaimAnswer(e.target.value)} type="password" placeholder="Answer the reporter's private verification question" className="min-w-0 flex-1 rounded-lg border p-2 text-xs"/><button className="rounded-lg bg-blue-600 px-3 text-xs font-bold text-white">Submit claim</button></form>}
        {claimMessage && <p role="status" className="text-xs text-slate-600">{claimMessage}</p>}
        {claims.map((claim:any)=><div key={claim.id} className="rounded-xl bg-slate-50 p-3 text-xs"><div className="font-semibold">Claim #{claim.id}: {claim.status}</div><div>Private check: {claim.verification_question}</div>{claim.verification_passed !== undefined && <div>Answer verification: {claim.verification_passed ? "matched" : "did not match"}</div>}{claim.status === "PENDING" && user?.id === claim.reviewer_id && <div className="mt-2 flex gap-2"><button onClick={()=>reviewClaim(claim.id,"APPROVED")} className="rounded bg-emerald-600 px-2 py-1 text-white">Approve</button><button onClick={()=>reviewClaim(claim.id,"REJECTED")} className="rounded bg-rose-600 px-2 py-1 text-white">Reject</button></div>}{claim.recovery && <div className="mt-2"><strong>Recovery: {claim.recovery.status}</strong><div className="mt-2 flex flex-wrap gap-2">{claim.recovery.status === "APPROVED" && user?.id === claim.reviewer_id && <button onClick={()=>recoveryAction(claim.recovery.id,"SCHEDULE")} className="rounded border px-2 py-1">Schedule handover (+1h)</button>}{claim.recovery.status === "SCHEDULED" && <button onClick={()=>recoveryAction(claim.recovery.id,"CONFIRM_HANDOVER")} className="rounded border px-2 py-1">Confirm handover</button>}{claim.recovery.status === "HANDED_OVER" && user?.id === claim.claimant_id && <button onClick={()=>recoveryAction(claim.recovery.id,"CONFIRM_RETURN")} className="rounded border px-2 py-1">Confirm item returned</button>}{claim.recovery.status === "RETURNED" && <button onClick={()=>recoveryAction(claim.recovery.id,"CLOSE")} className="rounded border px-2 py-1">Close recovery</button>}</div></div>}</div>)}
        {claims.length === 0 && <p className="text-xs text-slate-500">No claims or recovery activity yet.</p>}
      </section>

      {/* Drop Message / Match Conversation Thread */}
      <div className="bg-white border border-slate-200 rounded-3xl p-6 shadow-sm space-y-5">
        <div className="border-b border-slate-100 pb-3">
          <h3 className="text-base font-bold text-slate-900">Drop Message & Verification</h3>
          <p className="text-xs text-slate-500">
            Communicate securely regarding this item without exposing private contact info.
          </p>
        </div>

        {/* Messages List */}
        <div className="space-y-3 max-h-80 overflow-y-auto pr-2">
          {messages.length === 0 ? (
            <div className="py-6 text-center text-xs text-slate-400">
              No messages exchanged yet. Send a message below to coordinate return or verification!
            </div>
          ) : (
            messages.map((msg) => {
              const isMe = user && msg.sender_id === user.id;
              return (
                <div key={msg.id} className={`flex flex-col ${isMe ? "items-end" : "items-start"}`}>
                  <span className="text-[10px] text-slate-400 mb-0.5">{msg.sender_name}</span>
                  <div className={`p-3 rounded-2xl max-w-md text-xs ${
                    isMe ? "bg-blue-600 text-white rounded-br-none" : "bg-slate-100 text-slate-800 rounded-bl-none"
                  }`}>
                    {msg.message}
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Message Input */}
        <form onSubmit={handleSendMessage} className="flex gap-2">
          <input
            type="text"
            required
            value={newMessage}
            onChange={(e) => setNewMessage(e.target.value)}
            placeholder="Type a message (e.g., 'Is there a small tear on the left strap?')..."
            className="flex-1 px-4 py-2.5 rounded-xl border border-slate-200 text-xs focus:outline-none focus:border-blue-500"
          />
          <button
            type="submit"
            disabled={sending}
            className="px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs transition shadow-sm disabled:opacity-50"
          >
            {sending ? "Sending..." : "Send Message"}
          </button>
        </form>
      </div>
    </div>
  );
};
