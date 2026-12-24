import React from "react";
import { AlertTriangle, Fingerprint, Info } from "lucide-react";
import SchemaMapping from "./SchemaMapping";

const formatPercent = (value) => `${Number(value || 0).toFixed(1)}%`;

const Profile = ({ profile }) => {
  if (!profile) return null;

  const schemaEntries = Object.entries(profile.schema || {});
  const mappedByColumn = new Map(
    schemaEntries
      .filter(([, mapping]) => mapping?.source_column)
      .map(([field, mapping]) => [
        mapping.source_column,
        { field, confidence: mapping.mapping_confidence },
      ])
  );

  return (
    <div className="space-y-6 animate-fadeIn">
      <SchemaMapping profile={profile} />

      <section className="ui-card rounded-2xl shadow-xs overflow-hidden">
        <div className="border-b ui-border ui-subtle px-6 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-bold ui-text">Dataset Profile</h2>
            <p className="text-xs ui-text-muted mt-0.5">
              {profile.dataset_domain || "Column-level types, missingness, and uniqueness signals"}
            </p>
          </div>
          <div className="flex items-center gap-2.5 text-xs">
            <div className="ui-card rounded-xl px-3.5 py-2">
              <span className="block text-[10px] uppercase tracking-wider ui-text-muted">
                Rows
              </span>
              <strong className="text-sm font-mono ui-text">
                {profile.row_count ?? 0}
              </strong>
            </div>
            <div className="ui-card rounded-xl px-3.5 py-2">
              <span className="block text-[10px] uppercase tracking-wider ui-text-muted">
                Columns
              </span>
              <strong className="text-sm font-mono ui-text">
                {profile.column_count ?? 0}
              </strong>
            </div>
          </div>
        </div>

        <div className="p-6 space-y-6">
          <div className="overflow-x-auto rounded-xl border ui-border">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b ui-border ui-subtle">
                  {[
                    "Column",
                    "Mapped Field",
                    "Type",
                    "Missing %",
                    "Distinct",
                    "Uniqueness",
                    "Confidence",
                  ].map((heading) => (
                    <th
                      key={heading}
                      className="px-4 py-2.5 text-[11px] font-bold uppercase tracking-wider ui-text-muted whitespace-nowrap"
                    >
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y ui-border">
                {(profile.columns || []).map((column) => {
                  const mapping = mappedByColumn.get(column.source_column);
                  const missingPct = Number(column.null_percentage || 0);
                  return (
                    <tr
                      key={column.source_column}
                      className="hover:bg-indigo-500/5 transition-colors"
                    >
                      <td className="px-4 py-3 text-sm font-semibold font-mono ui-text">
                        {column.source_column}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {mapping?.field ? (
                          <span className="inline-flex rounded-md bg-indigo-500/15 text-indigo-600 px-2 py-0.5 font-semibold">
                            {mapping.field}
                          </span>
                        ) : (
                          <span className="ui-text-muted">Unmapped</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs font-mono ui-text-secondary">
                        {column.inferred_type}
                      </td>
                      <td className="px-4 py-3 text-xs font-mono ui-text-secondary">
                        <div className="flex items-center gap-2">
                          <span>{formatPercent(missingPct)}</span>
                          {missingPct > 0 && (
                            <span className="w-12 h-1.5 rounded-full bg-slate-200 dark:bg-slate-700 overflow-hidden">
                              <span
                                className={`block h-full ${
                                  missingPct >= 50 ? "bg-rose-500" : "bg-amber-500"
                                }`}
                                style={{ width: `${Math.min(100, missingPct)}%` }}
                              />
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs font-mono ui-text-secondary">
                        {column.distinct_count}
                      </td>
                      <td className="px-4 py-3 text-xs font-mono ui-text-secondary">
                        {Number(column.uniqueness_ratio || 0).toFixed(3)}
                      </td>
                      <td className="px-4 py-3 text-xs font-mono ui-text-secondary">
                        {mapping ? `${Math.round(mapping.confidence * 100)}%` : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            <div className="ui-subtle rounded-xl p-4">
              <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider ui-text-secondary mb-3">
                <AlertTriangle size={14} className="text-amber-500" />
                Schema Warnings
              </h3>
              <div className="space-y-2 max-h-48 overflow-y-auto custom-scrollbar">
                {(profile.warnings || []).length === 0 ? (
                  <p className="text-xs text-emerald-600 font-medium">
                    No schema warnings detected.
                  </p>
                ) : (
                  profile.warnings.map((warning, index) => (
                    <div
                      key={`${warning.type}-${warning.column}-${index}`}
                      className="ui-card rounded-lg p-2.5 border-l-2 border-l-amber-500"
                    >
                      <div className="text-[10px] font-bold uppercase text-amber-600">
                        {warning.type.replaceAll("_", " ")}
                      </div>
                      <div className="text-xs ui-text-secondary mt-0.5">
                        {warning.message}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="ui-subtle rounded-xl p-4">
              <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider ui-text-secondary mb-3">
                <Info size={14} className="text-indigo-500" />
                Missing Expected Fields
              </h3>
              <div className="flex flex-wrap gap-1.5">
                {(profile.missing_expected_fields || []).length === 0 ? (
                  <span className="text-xs text-emerald-600 font-medium">
                    All expected fields detected.
                  </span>
                ) : (
                  profile.missing_expected_fields.map((field) => (
                    <span
                      key={field}
                      className="px-2.5 py-1 rounded-md ui-card text-xs font-mono ui-text-secondary"
                    >
                      {field}
                    </span>
                  ))
                )}
              </div>
            </div>

            <div className="ui-subtle rounded-xl p-4">
              <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider ui-text-secondary mb-3">
                <Fingerprint size={14} className="text-emerald-500" />
                Identifier Candidates
              </h3>
              <div className="space-y-2">
                {(profile.identifier_candidates || []).length === 0 ? (
                  <p className="text-xs ui-text-muted">
                    No high-uniqueness identifier columns detected.
                  </p>
                ) : (
                  profile.identifier_candidates.map((candidate) => (
                    <div
                      key={candidate.column}
                      className="flex items-center justify-between ui-card rounded-lg px-3 py-2"
                    >
                      <span className="text-xs font-mono font-semibold ui-text">
                        {candidate.column}
                      </span>
                      <span className="text-xs font-mono font-bold text-indigo-600">
                        {Math.round(candidate.confidence * 100)}%
                      </span>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
};

export default Profile;
