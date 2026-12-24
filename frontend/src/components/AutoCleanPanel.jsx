import React, { useContext, useState } from "react";
import axios from "axios";
import { AnimatePresence, motion as Motion } from "framer-motion";
import {
  ArrowRight,
  CheckCircle2,
  Loader2,
  RotateCcw,
  SlidersHorizontal,
  Sparkles,
  Wand2,
} from "lucide-react";
import { DataContext, ToastContext } from "../context/contexts";
import { AnimatedNumber, MotionButton } from "./MotionPrimitives";

const API_BASE_URL = "http://localhost:8000";

const DEFAULT_OPTIONS = {
  normalize_text: true,
  standardize_types: true,
  standardize_b2b: true,
  deduplicate: true,
  fix_chronology: false,
  clip_outliers: false,
  impute_missing: false,
  drop_unfixable_rows: false,
};

const CLEANING_PRESETS = [
  {
    id: "safe",
    label: "Safe Standard",
    values: { ...DEFAULT_OPTIONS },
  },
  {
    id: "strict",
    label: "Strict Repair",
    values: {
      ...DEFAULT_OPTIONS,
      fix_chronology: true,
      clip_outliers: true,
    },
  },
  {
    id: "ml",
    label: "ML / Analytics Ready",
    values: {
      ...DEFAULT_OPTIONS,
      fix_chronology: true,
      clip_outliers: true,
      impute_missing: true,
    },
  },
];

const SAFE_OPTION_LIST = [
  {
    key: "normalize_text",
    label: "Text & null cleanup",
    desc: "Fix encoding, trim spaces, normalize N/A/unknown tokens",
  },
  {
    key: "standardize_types",
    label: "Types, dates & category typos",
    desc: "Convert number words/$k, ISO dates, booleans, masked PII & clear corrupt tokens",
  },
  {
    key: "standardize_b2b",
    label: "B2B contacts & links",
    desc: "Fix email TLD typos, phone formats, company noise, domains, websites & countries",
  },
  {
    key: "deduplicate",
    label: "Golden-Record dedup",
    desc: "Merge duplicate clusters & remove exact duplicate rows",
  },
];

const OPT_IN_OPTION_LIST = [
  {
    key: "fix_chronology",
    label: "Swap reversed dates",
    desc: "Reorder end_date < start_date when both dates parse",
  },
  {
    key: "clip_outliers",
    label: "Repair numeric outliers",
    desc: "Clear negatives on counts/age & cap >100% rates",
  },
  {
    key: "impute_missing",
    label: "Impute missing values",
    desc: "Fill numeric medians & category modes (skips IDs/contacts)",
  },
  {
    key: "drop_unfixable_rows",
    label: "Quarantine sparse rows",
    desc: "Drop rows with more than 50% empty columns",
  },
];

const AutoCleanPanel = ({ data }) => {
  const { setAnalysisData } = useContext(DataContext);
  const toast = useContext(ToastContext);
  const [options, setOptions] = useState(DEFAULT_OPTIONS);
  const [showOptions, setShowOptions] = useState(false);
  const [cleaning, setCleaning] = useState(false);
  const [error, setError] = useState("");

  if (!data) return null;

  const isCleaned = Boolean(data.is_cleaned && data.cleaning_summary);
  const summary = data.cleaning_summary || null;

  const toggleOption = (key) => {
    setOptions((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const handleReset = async () => {
    setCleaning(true);
    setError("");
    try {
      const response = await axios.post(
        `${API_BASE_URL}/clean/reset`,
        {},
        { timeout: 300000 }
      );
      if (response.data?.error) {
        throw new Error(response.data.error);
      }
      setAnalysisData(response.data);
      toast.info("Restored raw dataset", {
        description: "Original uncleaned rows and quality scores restored.",
      });
    } catch (err) {
      const msg =
        err.response?.data?.error ||
        err.message ||
        "Failed to reset dataset to raw version.";
      setError(msg);
      toast.error("Reset failed", { description: msg });
    } finally {
      setCleaning(false);
    }
  };

  const handleRunClean = async () => {
    setCleaning(true);
    setError("");
    try {
      const response = await axios.post(`${API_BASE_URL}/clean`, options, {
        timeout: 300000,
      });
      if (response.data?.error) {
        throw new Error(response.data.error);
      }
      setAnalysisData(response.data);
      const s = response.data?.cleaning_summary;
      if (s) {
        const delta =
          typeof s.score_delta === "number"
            ? ` (${s.score_delta >= 0 ? "+" : ""}${s.score_delta.toFixed(1)})`
            : "";
        toast.success("Full-Dataset Auto-Clean complete", {
          description: `Score ${Number(s.score_before ?? 0).toFixed(1)} → ${Number(
            s.score_after ?? 0
          ).toFixed(1)}${delta} · ${Number(s.cells_cleaned || 0).toLocaleString()} cells repaired`,
          action: { label: "Reset Raw", onClick: handleReset },
        });
      } else {
        toast.success("Auto-Clean complete");
      }
    } catch (err) {
      const msg =
        err.response?.data?.error ||
        err.message ||
        "Failed to clean dataset. Check backend logs.";
      setError(msg);
      toast.error("Auto-Clean failed", { description: msg });
    } finally {
      setCleaning(false);
    }
  };

  return (
    <div className="ui-card rounded-2xl p-5 shadow-xs space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-3">
          <div
            className={`w-10 h-10 rounded-xl border flex items-center justify-center shrink-0 ${
              isCleaned
                ? "bg-emerald-500/15 border-emerald-500/30 text-emerald-500"
                : "bg-indigo-500/10 border-indigo-500/25 text-indigo-500"
            }`}
          >
            {isCleaned ? (
              <CheckCircle2 className="w-5 h-5" aria-hidden="true" />
            ) : (
              <Wand2 className="w-5 h-5" aria-hidden="true" />
            )}
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm sm:text-base font-bold ui-text">
                {isCleaned
                  ? "Full-Dataset Auto-Clean Applied"
                  : "Auto-Clean Entire Dataset"}
              </h3>
              {isCleaned && summary && (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border border-emerald-500/30">
                  {Number(summary.score_before ?? 0).toFixed(1)}
                  <ArrowRight className="w-3 h-3" aria-hidden="true" />
                  {Number(summary.score_after ?? 0).toFixed(1)}
                  {typeof summary.score_delta === "number" && (
                    <span>
                      ({summary.score_delta >= 0 ? "+" : ""}
                      {summary.score_delta.toFixed(1)})
                    </span>
                  )}
                </span>
              )}
            </div>
            <p className="text-xs ui-text-muted mt-0.5">
              {isCleaned
                ? "Vectorized cleaning ran across 100% of rows. Exports (CSV / XLSX / JSON / PDF) now download the cleaned dataset."
                : "Clean every row at once (no 1,000-row limit), resolve duplicate clusters, and re-score dataset quality."}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <MotionButton
            onClick={() => setShowOptions((prev) => !prev)}
            disabled={cleaning}
            aria-expanded={showOptions}
            className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold border transition-colors cursor-pointer ${
              showOptions
                ? "bg-indigo-500/15 text-indigo-500 border-indigo-500/30"
                : "ui-card hover:border-indigo-400 ui-text-secondary"
            }`}
          >
            <SlidersHorizontal className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Cleaning Options</span>
          </MotionButton>

          {isCleaned && (
            <MotionButton
              onClick={handleReset}
              disabled={cleaning}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl ui-card hover:border-rose-400 text-xs font-semibold ui-text-secondary transition-colors cursor-pointer disabled:opacity-50"
            >
              <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Reset Raw</span>
            </MotionButton>
          )}

          <MotionButton
            sheen={!cleaning}
            onClick={handleRunClean}
            disabled={cleaning}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs font-semibold shadow-xs transition-colors cursor-pointer"
          >
            {cleaning ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
            )}
            <span>
              {cleaning
                ? "Cleaning Dataset..."
                : isCleaned
                ? "Re-Clean with Options"
                : "Auto-Clean & Re-Score"}
            </span>
          </MotionButton>
        </div>
      </div>

      {isCleaned && summary && (
        <Motion.div
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.22 }}
          className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1"
        >
          <div className="ui-subtle rounded-xl px-3.5 py-2.5">
            <span className="block text-[11px] ui-text-muted">Cells Repaired</span>
            <span className="text-base font-extrabold font-mono ui-text tabular-nums">
              <AnimatedNumber value={summary.cells_cleaned || 0} />
            </span>
          </div>
          <div className="ui-subtle rounded-xl px-3.5 py-2.5">
            <span className="block text-[11px] ui-text-muted">Duplicates Removed</span>
            <span className="text-base font-extrabold font-mono ui-text tabular-nums">
              <AnimatedNumber value={summary.duplicates_removed || 0} />
            </span>
          </div>
          <div className="ui-subtle rounded-xl px-3.5 py-2.5">
            <span className="block text-[11px] ui-text-muted">Affected Rows</span>
            <span className="text-base font-extrabold font-mono ui-text tabular-nums inline-flex items-center gap-1">
              <span>{Number(summary.affected_rows_before || 0).toLocaleString()}</span>
              <ArrowRight className="w-3 h-3 ui-text-muted" aria-hidden="true" />
              <span className="text-emerald-600 dark:text-emerald-400">
                {Number(summary.affected_rows_after || 0).toLocaleString()}
              </span>
            </span>
          </div>
          <div className="ui-subtle rounded-xl px-3.5 py-2.5">
            <span className="block text-[11px] ui-text-muted">Clean Duration</span>
            <span className="text-base font-extrabold font-mono ui-text tabular-nums">
              {Number(summary.duration_seconds || 0).toFixed(2)}s
            </span>
          </div>
        </Motion.div>
      )}

      {isCleaned && summary && (
        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <span className="font-semibold ui-text-muted">Repair breakdown:</span>
          {summary.b2b_standardized > 0 && (
            <span className="px-2 py-0.5 rounded-full ui-subtle font-mono ui-text-secondary">
              B2B &amp; Contacts: <strong className="ui-text">{Number(summary.b2b_standardized).toLocaleString()}</strong>
            </span>
          )}
          {summary.types_standardized > 0 && (
            <span className="px-2 py-0.5 rounded-full ui-subtle font-mono ui-text-secondary">
              Types &amp; Dates: <strong className="ui-text">{Number(summary.types_standardized).toLocaleString()}</strong>
            </span>
          )}
          {(summary.typos_and_casing_fixed > 0 || summary.whitespace_fixed > 0 || summary.missing_tokens_normalized > 0) && (
            <span className="px-2 py-0.5 rounded-full ui-subtle font-mono ui-text-secondary">
              Text &amp; Typos:{" "}
              <strong className="ui-text">
                {Number(
                  (summary.typos_and_casing_fixed || 0) +
                    (summary.whitespace_fixed || 0) +
                    (summary.missing_tokens_normalized || 0)
                ).toLocaleString()}
              </strong>
            </span>
          )}
          {(summary.outliers_repaired > 0 || summary.cells_imputed > 0) && (
            <span className="px-2 py-0.5 rounded-full ui-subtle font-mono ui-text-secondary">
              Outliers &amp; Imputed:{" "}
              <strong className="ui-text">
                {Number((summary.outliers_repaired || 0) + (summary.cells_imputed || 0)).toLocaleString()}
              </strong>
            </span>
          )}
        </div>
      )}

      {isCleaned && summary?.column_changes?.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="font-semibold ui-text-muted mr-1">Top repaired columns:</span>
          {summary.column_changes.slice(0, 6).map((item) => (
            <span
              key={item.column}
              className="px-2 py-0.5 rounded-full ui-subtle font-mono ui-text-secondary"
            >
              {item.column}: <strong className="ui-text">{item.changes}</strong>
            </span>
          ))}
        </div>
      )}

      <AnimatePresence initial={false}>
        {showOptions && (
          <Motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <div className="pt-3 border-t ui-border space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[11px] font-bold uppercase tracking-wider ui-text-muted mr-1">
                  Presets:
                </span>
                {CLEANING_PRESETS.map((preset) => {
                  const isSelected = Object.keys(preset.values).every(
                    (k) => Boolean(options[k]) === Boolean(preset.values[k])
                  );
                  return (
                    <MotionButton
                      key={preset.id}
                      onClick={() => setOptions({ ...preset.values })}
                      className={`px-3 py-1 rounded-full text-xs font-semibold border transition-colors cursor-pointer ${
                        isSelected
                          ? "bg-indigo-600 text-white border-indigo-600"
                          : "ui-subtle ui-text-secondary hover:border-indigo-400"
                      }`}
                    >
                      {preset.label}
                    </MotionButton>
                  );
                })}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="space-y-2">
                  <p className="text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                    Safe Standard Repairs (Recommended)
                  </p>
                  <div className="space-y-2">
                    {SAFE_OPTION_LIST.map((opt) => (
                      <label
                        key={opt.key}
                        className="flex items-start gap-2.5 p-2.5 rounded-xl ui-subtle hover:border-indigo-400/50 transition-colors cursor-pointer"
                      >
                        <input
                          type="checkbox"
                          checked={Boolean(options[opt.key])}
                          onChange={() => toggleOption(opt.key)}
                          className="mt-0.5 accent-indigo-600"
                        />
                        <span className="text-xs">
                          <span className="block font-semibold ui-text">{opt.label}</span>
                          <span className="block ui-text-muted">{opt.desc}</span>
                        </span>
                      </label>
                    ))}
                  </div>
                </div>

                <div className="space-y-2">
                  <p className="text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                    Optional Value Imputation & Filtering
                  </p>
                  <div className="space-y-2">
                    {OPT_IN_OPTION_LIST.map((opt) => (
                      <label
                        key={opt.key}
                        className="flex items-start gap-2.5 p-2.5 rounded-xl ui-subtle hover:border-indigo-400/50 transition-colors cursor-pointer"
                      >
                        <input
                          type="checkbox"
                          checked={Boolean(options[opt.key])}
                          onChange={() => toggleOption(opt.key)}
                          className="mt-0.5 accent-indigo-600"
                        />
                        <span className="text-xs">
                          <span className="block font-semibold ui-text">{opt.label}</span>
                          <span className="block ui-text-muted">{opt.desc}</span>
                        </span>
                      </label>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </Motion.div>
        )}
      </AnimatePresence>

      {error && (
        <p role="alert" className="text-xs font-semibold text-rose-500">
          {error}
        </p>
      )}
    </div>
  );
};

export default AutoCleanPanel;
