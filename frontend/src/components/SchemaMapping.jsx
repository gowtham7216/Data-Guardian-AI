import { useContext, useState } from "react";
import axios from "axios";
import { Check, CheckCircle2, X } from "lucide-react";
import { DataContext } from "../context/contexts";

const API_BASE_URL = "http://localhost:8000";
const BUSINESS_FIELDS = [
  "company",
  "title",
  "email",
  "phone",
  "domain",
  "website",
  "country",
  "industry",
  "job_function",
];

const labelFor = (field) =>
  field.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());

const confidenceLabel = (confidence) => {
  if (confidence >= 0.85) return "High";
  if (confidence >= 0.65) return "Medium";
  return "Low";
};

const statusLabel = (mapping) => {
  if (mapping?.status === "review_required") return "Review required";
  if (mapping?.status === "rejected") return "Rejected";
  if (mapping?.status === "confirmed") return "Confirmed";
  if (
    mapping?.status === "suggested" &&
    mapping.confidence >= 0.65 &&
    mapping.confidence < 0.85
  )
    return "Review recommended";
  if (mapping?.status === "suggested") return "Suggested";
  return "Unmapped";
};

const statusClass = (status) =>
  ({
    confirmed: "bg-emerald-500/15 text-emerald-600 border-emerald-500/30",
    rejected: "bg-rose-500/15 text-rose-600 border-rose-500/30",
    review_required: "bg-amber-500/15 text-amber-600 border-amber-500/30",
    suggested: "bg-indigo-500/15 text-indigo-600 border-indigo-500/30",
    unmapped: "bg-slate-500/10 ui-text-muted border-slate-500/20",
  }[status] || "bg-slate-500/10 ui-text-muted border-slate-500/20");

const buildDraft = (initialMapping) =>
  Object.fromEntries(
    BUSINESS_FIELDS.map((field) => [
      field,
      initialMapping?.[field]?.source_column || null,
    ])
  );

export default function SchemaMapping({ profile }) {
  const { setAnalysisData } = useContext(DataContext);
  const [localEdits, setLocalEdits] = useState(null);
  const [saving, setSaving] = useState(false);
  const [busyField, setBusyField] = useState(null);
  const [phase, setPhase] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  if (!profile) return null;

  const isLocalForProfile = localEdits && localEdits.profile === profile;
  const mapping = isLocalForProfile ? localEdits.mapping : profile?.mapping || {};
  const draft = isLocalForProfile
    ? localEdits.draft
    : buildDraft(profile?.mapping || {});
  const dirty = isLocalForProfile ? localEdits.dirty : false;

  const columns = (profile.columns || []).map((column) => column.source_column);

  const updateDraft = (field, sourceColumn) => {
    setLocalEdits({
      profile,
      mapping,
      draft: { ...draft, [field]: sourceColumn || null },
      dirty: true,
    });
    setMessage("");
    setError("");
  };

  const applySingleRowAction = async (field, targetColumn, actionLabel) => {
    setBusyField(field);
    setError("");
    setMessage("");
    try {
      const response = await axios.post(`${API_BASE_URL}/schema/confirm`, {
        mapping: { [field]: targetColumn },
        partial: true,
      });
      const updated = response.data.confirmed_mapping || {};
      setLocalEdits({
        profile,
        mapping: updated,
        draft: {
          ...draft,
          [field]: updated[field]?.source_column ?? targetColumn ?? null,
        },
        dirty: true,
      });
      setMessage(
        `${actionLabel} '${labelFor(field)}'. Click "Confirm & Revalidate" to refresh quality scores.`
      );
    } catch (requestError) {
      setError(
        requestError.response?.data?.error ||
          `Unable to update mapping for '${labelFor(field)}'.`
      );
    } finally {
      setBusyField(null);
    }
  };

  const acceptRow = (field, fallbackColumn) => {
    const targetColumn = draft[field] || fallbackColumn || null;
    if (!targetColumn) return;
    applySingleRowAction(field, targetColumn, "Accepted mapping for");
  };

  const reject = (field) => {
    applySingleRowAction(field, null, "Cleared mapping for");
  };

  const confirm = async () => {
    setSaving(true);
    setPhase("Confirming schema...");
    setMessage("");
    setError("");
    try {
      const response = await axios.post(`${API_BASE_URL}/schema/confirm`, {
        mapping: draft,
      });
      const confirmed = response.data.confirmed_mapping || {};
      setLocalEdits({
        profile,
        mapping: confirmed,
        draft: buildDraft(confirmed),
        dirty: false,
      });

      setPhase("Revalidating dataset...");
      const revalidation = await axios.post(`${API_BASE_URL}/schema/revalidate`);
      const refreshedData = revalidation.data;
      setAnalysisData({
        ...refreshedData,
        profile: {
          ...(refreshedData.profile || profile),
          mapping: refreshedData.schema_mapping || confirmed,
        },
      });
      setMessage("Schema-aware revalidation complete.");
    } catch (requestError) {
      setError(
        requestError.response?.data?.error || "Unable to confirm schema mapping."
      );
    } finally {
      setSaving(false);
      setPhase("");
    }
  };

  return (
    <section className="ui-card rounded-2xl shadow-xs overflow-hidden">
      <div className="px-6 py-4 border-b ui-border ui-subtle flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-bold ui-text">Schema Mapping</h2>
          <p className="text-xs ui-text-muted mt-0.5">
            Confirm or adjust how source columns map to canonical business fields
          </p>
        </div>
        <button
          type="button"
          onClick={confirm}
          disabled={saving || busyField !== null}
          className={`inline-flex items-center justify-center gap-2 px-4 py-2 text-white rounded-xl font-semibold text-xs transition-colors cursor-pointer shadow-xs disabled:opacity-50 ${
            dirty
              ? "bg-amber-600 hover:bg-amber-700"
              : "bg-indigo-600 hover:bg-indigo-700"
          }`}
        >
          <CheckCircle2 size={15} />
          {saving
            ? phase
            : dirty
            ? "Confirm & Revalidate (Pending)"
            : "Confirm & Revalidate"}
        </button>
      </div>

      <div className="p-6 overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b ui-border">
              {[
                "Business Field",
                "Detected Column",
                "Confidence",
                "Status",
                "Actions",
              ].map((heading) => (
                <th
                  key={heading}
                  className="px-3 py-2.5 text-[11px] font-bold uppercase tracking-wider ui-text-muted whitespace-nowrap"
                >
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y ui-border">
            {BUSINESS_FIELDS.map((field) => {
              const current = mapping[field] || {
                status: "unmapped",
                confidence: 0,
              };
              const confidence = Number(current.confidence || 0);
              return (
                <tr key={field} className="hover:bg-indigo-500/5 transition-colors">
                  <td className="px-3 py-3 text-sm font-semibold ui-text whitespace-nowrap">
                    {labelFor(field)}
                  </td>
                  <td className="px-3 py-3 min-w-[200px]">
                    <select
                      aria-label={`Source column for ${labelFor(field)}`}
                      value={draft[field] || ""}
                      onChange={(event) => updateDraft(field, event.target.value)}
                      className="w-full rounded-lg ui-input px-3 py-1.5 text-sm"
                    >
                      <option value="">None / Unmapped</option>
                      {columns.map((column) => (
                        <option key={column} value={column}>
                          {column}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="px-3 py-3 text-xs whitespace-nowrap">
                    <span className="font-mono font-bold ui-text">
                      {Math.round(confidence * 100)}%
                    </span>
                    <span className="ml-1.5 ui-text-muted">
                      ({confidenceLabel(confidence)})
                    </span>
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    <span
                      className={`inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${statusClass(
                        current.status
                      )}`}
                    >
                      {statusLabel(current)}
                    </span>
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    {(() => {
                      const activeCol = draft[field] || current.source_column || null;
                      const isRowBusy = busyField === field;
                      const isAlreadyConfirmed =
                        current.status === "confirmed" &&
                        draft[field] === current.source_column &&
                        Boolean(activeCol);
                      const acceptDisabled =
                        saving || busyField !== null || !activeCol || isAlreadyConfirmed;
                      const clearDisabled =
                        saving ||
                        busyField !== null ||
                        (!draft[field] &&
                          (current.status === "unmapped" || current.status === "rejected"));

                      return (
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={acceptDisabled}
                            onClick={() => acceptRow(field, current.source_column)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-emerald-500/30 text-emerald-600 hover:bg-emerald-500/10 disabled:opacity-40 disabled:cursor-not-allowed text-xs font-semibold cursor-pointer"
                          >
                            <Check size={13} />
                            {isRowBusy
                              ? "Saving..."
                              : isAlreadyConfirmed
                              ? "Confirmed"
                              : "Accept"}
                          </button>
                          <button
                            type="button"
                            disabled={clearDisabled}
                            onClick={() => reject(field)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-rose-500/30 text-rose-600 hover:bg-rose-500/10 disabled:opacity-40 disabled:cursor-not-allowed text-xs font-semibold cursor-pointer"
                          >
                            <X size={13} /> Clear
                          </button>
                        </div>
                      );
                    })()}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>

        {saving && (
          <p className="mt-4 text-xs font-semibold text-indigo-500">{phase}</p>
        )}
        {message && (
          <p className="mt-4 text-xs font-semibold text-emerald-600">{message}</p>
        )}
        {error && (
          <p className="mt-4 text-xs font-semibold text-rose-600">{error}</p>
        )}
      </div>
    </section>
  );
}
