import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiRequest } from "../api/client";

const CAMPUS_LOCATIONS = [
  "Library",
  "Canteen",
  "Classroom",
  "Parking",
  "Reception",
  "Sports Ground",
  "Campus Gate",
  "Other",
];

export const ReportLostPage: React.FC = () => {
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState("Other");
  const [campusLocation, setCampusLocation] = useState("Library");
  const [locationDetails, setLocationDetails] = useState("");
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [successInfo, setSuccessInfo] = useState<{ count: number; message: string } | null>(null);

  const handleImageChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      setImageFile(file);
      setPreview(URL.createObjectURL(file));
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!imageFile) {
      setError("Please select an image of your lost item.");
      return;
    }
    setError("");
    setLoading(true);

    const formData = new FormData();
    formData.append("title", title);
    formData.append("description", description);
    formData.append("category", category);
    formData.append("campus_location", campusLocation);
    if (locationDetails) formData.append("location_details", locationDetails);
    formData.append("image", imageFile);

    try {
      const res = await apiRequest<{ item: any; matches_count: number; message: string }>("/api/items/lost", {
        method: "POST",
        body: formData,
      });
      setSuccessInfo({ count: res.matches_count, message: res.message });
      setTimeout(() => {
        if (res.matches_count > 0) {
          navigate("/matches");
        } else {
          navigate("/my-reports");
        }
      }, 2000);
    } catch (err: any) {
      setError(err.message || "Failed to submit lost report.");
      setLoading(false);
    }
  };

  return (
    <div className="max-w-2xl mx-auto px-4 py-10 space-y-6">
      <div>
        <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-rose-100 text-rose-800">
          LOST ITEM REPORT
        </span>
        <h1 className="text-2xl sm:text-3xl font-black text-slate-900 tracking-tight mt-1">
          Report What You Lost
        </h1>
        <p className="text-xs sm:text-sm text-slate-500 mt-1">
          Upload a clear photo. FindBack's visual AI will extract embeddings and query existing found items.
        </p>
      </div>

      {error && (
        <div className="p-3 text-xs font-medium rounded-xl bg-rose-50 text-rose-700 border border-rose-200">
          {error}
        </div>
      )}

      {successInfo && (
        <div className="p-4 text-xs font-semibold rounded-xl bg-emerald-50 text-emerald-800 border border-emerald-200">
          {successInfo.message} Redirecting...
        </div>
      )}

      <form onSubmit={handleSubmit} className="bg-white border border-slate-200 rounded-3xl p-6 sm:p-8 shadow-sm space-y-5">
        <label className="block text-xs font-bold text-slate-700">Category<select value={category} onChange={e => setCategory(e.target.value)} className="mt-1 block w-full rounded-xl border border-slate-200 p-3"><option>Other</option><option>Electronics</option><option>Clothing</option><option>Accessories</option><option>Books</option><option>Keys</option><option>Drinkware</option><option>Bags</option></select></label>
        {/* Photo Upload */}
        <div>
          <label className="block text-xs font-bold text-slate-700 uppercase mb-1">Item Photo *</label>
          <div className="border-2 border-dashed border-slate-200 rounded-2xl p-4 text-center hover:border-blue-400 transition cursor-pointer relative bg-slate-50">
            {preview ? (
              <div className="space-y-2">
                <img src={preview} alt="Preview" className="h-44 mx-auto rounded-xl object-contain" />
                <span className="text-xs text-blue-600 font-semibold block">Click to change photo</span>
              </div>
            ) : (
              <div className="py-6 space-y-1">
                <div className="text-3xl">📷</div>
                <p className="text-xs font-bold text-slate-700">Click to upload photo</p>
                <p className="text-[10px] text-slate-500">Supports JPG, PNG, WEBP (Max 10MB)</p>
              </div>
            )}
            <input
              type="file"
              accept="image/*"
              required
              onChange={handleImageChange}
              className="absolute inset-0 opacity-0 cursor-pointer"
            />
          </div>
        </div>

        {/* Item Title */}
        <div>
          <label className="block text-xs font-bold text-slate-700 uppercase mb-1">Item Name *</label>
          <input
            type="text"
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g., Black Backpack"
            className="w-full px-4 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-blue-500"
          />
        </div>

        {/* Description */}
        <div>
          <label className="block text-xs font-bold text-slate-700 uppercase mb-1">Detailed Description *</label>
          <textarea
            required
            rows={3}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="e.g., Black backpack with a blue keychain and a small tear on the left strap."
            className="w-full px-4 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-blue-500"
          />
        </div>

        {/* Campus Location */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-bold text-slate-700 uppercase mb-1">Campus Location *</label>
            <select
              value={campusLocation}
              onChange={(e) => setCampusLocation(e.target.value)}
              className="w-full px-4 py-2.5 rounded-xl border border-slate-200 text-sm bg-white focus:outline-none focus:border-blue-500"
            >
              {CAMPUS_LOCATIONS.map((loc) => (
                <option key={loc} value={loc}>{loc}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-700 uppercase mb-1">Location Details (Optional)</label>
            <input
              type="text"
              value={locationDetails}
              onChange={(e) => setLocationDetails(e.target.value)}
              placeholder="e.g., 2nd floor study table 4"
              className="w-full px-4 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-blue-500"
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={loading}
          className="w-full py-3.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-bold text-sm transition shadow-md shadow-rose-600/20 disabled:opacity-50"
        >
          {loading ? "Processing AI Visual Search..." : "Submit Lost Item Report"}
        </button>
      </form>
    </div>
  );
};
