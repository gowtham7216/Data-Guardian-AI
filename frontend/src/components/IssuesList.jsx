import React, { useContext, useId, useRef, useState } from "react";
import axios from "axios";
import { clsx } from "clsx";
import { AnimatePresence, motion as Motion } from "framer-motion";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Loader2,
  Plus,
  RefreshCw,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Wand2,
} from "lucide-react";
import { DataContext, ToastContext } from "../context/contexts";
import { MotionButton } from "./MotionPrimitives";

const API_BASE_URL = "http://localhost:8000";
const PAGE_SIZE = 100;

const TABS = [
  { id: "validation", label: "Validation Issues" },
  { id: "duplicates", label: "Duplicates" },
  { id: "ai", label: "AI Suggestions" },
];

const IssuesList = ({ data }) => {
  const {
    setAnalysisData,
    acceptedCount,
    isAccepted,
    toggleSuggestion,
    acceptHighConfidence,
    clearAccepted,
    restoreAccepted,
  } = useContext(DataContext);
  const toast = useContext(ToastContext);

  const [activeTab, setActiveTab] = useState("validation");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [issuesPage, setIssuesPage] = useState(0);
  const [dupsPage, setDupsPage] = useState(0);
  const [suggsPage, setSuggsPage] = useState(0);
  const [showRulesBuilder, setShowRulesBuilder] = useState(false);
  const [ruleColumn, setRuleColumn] = useState("");
  const [ruleType, setRuleType] = useState("required");
  const [rulePattern, setRulePattern] = useState("");
  const [ruleMin, setRuleMin] = useState("");
  const [ruleMax, setRuleMax] = useState("");
  const [ruleAllowed, setRuleAllowed] = useState("");
  const [savingRules, setSavingRules] = useState(false);
  const [rulesError, setRulesError] = useState("");
  const [autoCleaningAll, setAutoCleaningAll] = useState(false);
  const tabRefs = useRef([]);
  const baseId = useId();

  if (!data) return null;

  const customRules = data.custom_rules || [];
  const availableColumns = (data.profile?.columns || []).map((c) => c.source_column);

  const persistRules = async (nextRules, actionLabel = "Custom rules updated") => {
    setSavingRules(true);
    setRulesError("");
    try {
      const resp = await axios.post(`${API_BASE_URL}/validation/rules`, {
        rules: nextRules,
      });
      setAnalysisData(resp.data);
      setIssuesPage(0);
      toast.success(actionLabel, {
        description: `${nextRules.length} active custom rule${nextRules.length === 1 ? "" : "s"}.`,
      });
    } catch (err) {
      const msg = err.response?.data?.error || "Failed to apply custom rules.";
      setRulesError(msg);
      toast.error("Rule update failed", { description: msg });
    } finally {
      setSavingRules(false);
    }
  };

  const handleAddRule = async (e) => {
    e.preventDefault();
    const targetCol = ruleColumn || availableColumns[0] || "";
    if (!targetCol) return;
    const nextRule = { column: targetCol, rule_type: ruleType };
    if (ruleType === "regex") nextRule.pattern = rulePattern;
    if (ruleType === "range") {
      if (ruleMin !== "") nextRule.min = Number(ruleMin);
      if (ruleMax !== "") nextRule.max = Number(ruleMax);
    }
    if (ruleType === "allowed_values") nextRule.allowed_values = ruleAllowed;
    await persistRules([...customRules, nextRule], `Added ${ruleType} rule on ${targetCol}`);
    setRulePattern("");
    setRuleMin("");
    setRuleMax("");
    setRuleAllowed("");
  };

  const handleRemoveRule = async (indexToRemove) => {
    const nextRules = customRules.filter((_, idx) => idx !== indexToRemove);
    await persistRules(nextRules, "Removed custom rule");
  };

  const handleAutoCleanAll = async () => {
    setAutoCleaningAll(true);
    setRulesError("");
    try {
      const resp = await axios.post(`${API_BASE_URL}/clean`, {}, { timeout: 300000 });
      if (resp.data && !resp.data.error) {
        setAnalysisData(resp.data);
        setSuggsPage(0);
        setIssuesPage(0);
        const s = resp.data?.cleaning_summary;
        toast.success("Auto-Clean applied to all rows", {
          description: s
            ? `Quality Score ${Number(s.score_before ?? 0).toFixed(1)} → ${Number(
                s.score_after ?? 0
              ).toFixed(1)} · ${Number(s.cells_cleaned || 0).toLocaleString()} cells repaired`
            : "Dataset cleaned and re-scored.",
        });
      }
    } catch (err) {
      const msg = err.response?.data?.error || "Auto-clean failed.";
      setRulesError(msg);
      toast.error("Auto-clean failed", { description: msg });
    } finally {
      setAutoCleaningAll(false);
    }
  };

  const handleAcceptHighConfidence = () => {
    const { addedCount, previousKeys } = acceptHighConfidence(0.8);
    if (addedCount === 0) {
      toast.info("All ≥ 80% fixes already queued");
      return;
    }
    toast.success(`Queued ${addedCount} high-confidence fix${addedCount === 1 ? "" : "es"}`, {
      description: "Ready to apply when you export CSV, XLSX, or JSON.",
      action: {
        label: "Undo",
        onClick: () => restoreAccepted(previousKeys),
      },
    });
  };

  const handleClearAccepted = () => {
    const previousKeys = clearAccepted();
    toast.info("Cleared queued fixes", {
      description: `Removed ${previousKeys.length} queued fix${previousKeys.length === 1 ? "" : "es"}.`,
      action: {
        label: "Undo",
        onClick: () => restoreAccepted(previousKeys),
      },
    });
  };

  const issues = data.issues || [];
  const duplicates = data.duplicates || [];
  const suggestions = data.suggestions || data.ai_suggestions || [];

  const countsByTab = {
    validation: data.total_issues_count ?? issues.length,
    duplicates: data.total_duplicates_count ?? duplicates.length,
    ai: data.total_suggestions_count ?? suggestions.length,
  };

  const filteredIssues =
    statusFilter === "ALL"
      ? issues
      : issues.filter(
        (issue) => (issue.status || "").toLowerCase() === statusFilter
      );

  const safeIssuesPage = Math.min(
    issuesPage,
    Math.max(0, Math.ceil(filteredIssues.length / PAGE_SIZE) - 1)
  );
  const safeDupsPage = Math.min(
    dupsPage,
    Math.max(0, Math.ceil(duplicates.length / PAGE_SIZE) - 1)
  );
  const safeSuggsPage = Math.min(
    suggsPage,
    Math.max(0, Math.ceil(suggestions.length / PAGE_SIZE) - 1)
  );

  const visibleIssues = filteredIssues.slice(
    safeIssuesPage * PAGE_SIZE,
    (safeIssuesPage + 1) * PAGE_SIZE
  );
  const visibleDuplicates = duplicates.slice(
    safeDupsPage * PAGE_SIZE,
    (safeDupsPage + 1) * PAGE_SIZE
  );
  const visibleSuggestions = suggestions.slice(
    safeSuggsPage * PAGE_SIZE,
    (safeSuggsPage + 1) * PAGE_SIZE
  );

  const renderPagination = (totalLoaded, totalOverall, page, setPage) => {
    if (totalLoaded <= PAGE_SIZE && totalOverall <= PAGE_SIZE) return null;
    const totalPages = Math.max(1, Math.ceil(totalLoaded / PAGE_SIZE));
    const start = totalLoaded === 0 ? 0 : page * PAGE_SIZE + 1;
    const end = Math.min(totalLoaded, (page + 1) * PAGE_SIZE);
    return (
      <div className="px-5 py-2.5 border-t ui-border ui-subtle flex flex-wrap items-center justify-between gap-2 text-xs ui-text-secondary">
        <span>
          Showing <strong className="font-mono ui-text">{start}-{end}</strong> of{" "}
          <strong className="font-mono ui-text">{totalLoaded}</strong> loaded
          {totalOverall > totalLoaded ? ` (${totalOverall} total)` : ""}
        </span>
        {totalPages > 1 && (
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={page <= 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="px-2.5 py-1 rounded-md ui-card disabled:opacity-40 cursor-pointer"
            >
              Prev
            </button>
            <span className="font-mono px-1.5">
              {page + 1} / {totalPages}
            </span>
            <button
              type="button"
              disabled={page + 1 >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              className="px-2.5 py-1 rounded-md ui-card disabled:opacity-40 cursor-pointer"
            >
              Next
            </button>
          </div>
        )}
      </div>
    );
  };

  const handleTabKeyDown = (event, index) => {
    let nextIndex = null;
    if (event.key === "ArrowRight") nextIndex = (index + 1) % TABS.length;
    else if (event.key === "ArrowLeft")
      nextIndex = (index - 1 + TABS.length) % TABS.length;
    else if (event.key === "Home") nextIndex = 0;
    else if (event.key === "End") nextIndex = TABS.length - 1;

    if (nextIndex !== null) {
      event.preventDefault();
      setActiveTab(TABS[nextIndex].id);
      tabRefs.current[nextIndex]?.focus();
    }
  };

  const filterChips = [
    { key: "ALL", label: "All", count: issues.length },
    {
      key: "missing",
      label: "Missing",
      count: data.validation_summary?.missing_field_count ?? 0,
    },
    {
      key: "invalid",
      label: "Invalid",
      count: data.validation_summary?.invalid_field_count ?? 0,
    },
    {
      key: "corrected",
      label: "Corrected",
      count: data.validation_summary?.corrected_field_count ?? 0,
    },
    {
      key: "needs_review",
      label: "Needs Review",
      count: data.validation_summary?.review_required_count ?? 0,
    },
  ];

  return (
    <div className="ui-card rounded-2xl shadow-xs overflow-hidden">
      {/* Accessible Single-Row Tablist */}
      <div
        role="tablist"
        aria-label="Issue and correction categories"
        className="flex overflow-x-auto border-b ui-border ui-subtle"
      >
        {TABS.map((tab, idx) => {
          const isSelected = activeTab === tab.id;
          const Icon =
            tab.id === "validation"
              ? AlertCircle
              : tab.id === "duplicates"
                ? RefreshCw
                : Wand2;
          return (
            <button
              key={tab.id}
              ref={(el) => (tabRefs.current[idx] = el)}
              id={`${baseId}-tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={isSelected}
              tabIndex={isSelected ? 0 : -1}
              onClick={() => setActiveTab(tab.id)}
              onKeyDown={(e) => handleTabKeyDown(e, idx)}
              className={clsx(
                "relative flex-1 min-w-[160px] shrink-0 px-5 py-3.5 text-sm font-semibold transition-colors flex items-center justify-center gap-2 cursor-pointer",
                isSelected
                  ? "ui-card text-indigo-500"
                  : "ui-text-secondary hover:bg-indigo-500/5"
              )}
            >
              <Icon size={16} aria-hidden="true" />
              <span>{tab.label}</span>
              <span
                className={clsx(
                  "px-2 py-0.5 rounded-full text-xs font-mono font-bold tabular-nums",
                  isSelected
                    ? "bg-indigo-500/15 text-indigo-600 dark:text-indigo-400"
                    : "ui-card ui-text-muted"
                )}
              >
                {countsByTab[tab.id]}
              </span>
              {isSelected && (
                <Motion.span
                  layoutId="issues-subtab-indicator"
                  aria-hidden="true"
                  transition={{ type: "spring", stiffness: 460, damping: 34 }}
                  className="absolute inset-x-0 bottom-0 h-[3px] bg-indigo-500"
                />
              )}
            </button>
          );
        })}
      </div>

      {/* Validation Issues Panel */}
      <div
        role="tabpanel"
        aria-labelledby={`${baseId}-tab-validation`}
        hidden={activeTab !== "validation"}
      >
        <div className="max-h-[600px] overflow-y-auto custom-scrollbar">
          <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-3.5 border-b ui-border ui-subtle">
            <div className="flex flex-wrap items-center gap-2">
              {filterChips.map((chip) => {
                const active = statusFilter === chip.key;
                return (
                  <button
                    key={chip.key}
                    type="button"
                    onClick={() => {
                      setStatusFilter(chip.key);
                      setIssuesPage(0);
                    }}
                    className={clsx(
                      "inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold border transition-colors cursor-pointer",
                      active
                        ? "bg-indigo-600 text-white border-indigo-600"
                        : "ui-card ui-text-secondary hover:border-indigo-400"
                    )}
                  >
                    <span>{chip.label}</span>
                    <span className="font-mono opacity-80">{chip.count}</span>
                  </button>
                );
              })}
            </div>

            {availableColumns.length > 0 && (
              <button
                type="button"
                onClick={() => setShowRulesBuilder((prev) => !prev)}
                className={clsx(
                  "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold border transition-colors cursor-pointer",
                  showRulesBuilder || customRules.length > 0
                    ? "bg-indigo-500/15 text-indigo-600 border-indigo-500/30"
                    : "ui-card ui-text-secondary hover:border-indigo-400"
                )}
              >
                <SlidersHorizontal size={13} />
                <span>Custom Rules</span>
                {customRules.length > 0 && (
                  <span className="font-mono px-1.5 py-0.2 rounded-full bg-indigo-600 text-white text-[10px]">
                    {customRules.length}
                  </span>
                )}
              </button>
            )}
          </div>

          <AnimatePresence initial={false}>
            {showRulesBuilder && availableColumns.length > 0 && (
              <Motion.div
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: "auto" }}
                exit={{ opacity: 0, height: 0 }}
                transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
                className="overflow-hidden border-b ui-border bg-indigo-500/5"
              >
                <div className="px-5 py-4 space-y-3">
              <form onSubmit={handleAddRule} className="flex flex-wrap items-end gap-2.5">
                <label className="text-xs space-y-1">
                  <span className="block font-semibold ui-text-secondary">Column</span>
                  <select
                    value={ruleColumn || availableColumns[0] || ""}
                    onChange={(e) => setRuleColumn(e.target.value)}
                    className="rounded-lg ui-input px-2.5 py-1.5 text-xs"
                  >
                    {availableColumns.map((col) => (
                      <option key={col} value={col}>
                        {col}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="text-xs space-y-1">
                  <span className="block font-semibold ui-text-secondary">Rule Type</span>
                  <select
                    value={ruleType}
                    onChange={(e) => setRuleType(e.target.value)}
                    className="rounded-lg ui-input px-2.5 py-1.5 text-xs"
                  >
                    <option value="required">Required (Not Null)</option>
                    <option value="unique">Unique Key</option>
                    <option value="range">Numeric Range</option>
                    <option value="regex">Regex Pattern</option>
                    <option value="allowed_values">Allowed Values</option>
                  </select>
                </label>

                {ruleType === "regex" && (
                  <label className="text-xs space-y-1 flex-1 min-w-[160px]">
                    <span className="block font-semibold ui-text-secondary">Pattern</span>
                    <input
                      type="text"
                      required
                      placeholder="^ORG-\d{5}$"
                      value={rulePattern}
                      onChange={(e) => setRulePattern(e.target.value)}
                      className="w-full rounded-lg ui-input px-2.5 py-1.5 text-xs font-mono"
                    />
                  </label>
                )}

                {ruleType === "range" && (
                  <>
                    <label className="text-xs space-y-1 w-24">
                      <span className="block font-semibold ui-text-secondary">Min</span>
                      <input
                        type="number"
                        step="any"
                        value={ruleMin}
                        onChange={(e) => setRuleMin(e.target.value)}
                        className="w-full rounded-lg ui-input px-2.5 py-1.5 text-xs font-mono"
                      />
                    </label>
                    <label className="text-xs space-y-1 w-24">
                      <span className="block font-semibold ui-text-secondary">Max</span>
                      <input
                        type="number"
                        step="any"
                        value={ruleMax}
                        onChange={(e) => setRuleMax(e.target.value)}
                        className="w-full rounded-lg ui-input px-2.5 py-1.5 text-xs font-mono"
                      />
                    </label>
                  </>
                )}

                {ruleType === "allowed_values" && (
                  <label className="text-xs space-y-1 flex-1 min-w-[180px]">
                    <span className="block font-semibold ui-text-secondary">Allowed (comma-separated)</span>
                    <input
                      type="text"
                      required
                      placeholder="Enterprise, Growth, Starter"
                      value={ruleAllowed}
                      onChange={(e) => setRuleAllowed(e.target.value)}
                      className="w-full rounded-lg ui-input px-2.5 py-1.5 text-xs"
                    />
                  </label>
                )}

                <button
                  type="submit"
                  disabled={savingRules}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs font-semibold cursor-pointer"
                >
                  <Plus size={13} />
                  {savingRules ? "Running..." : "Add & Validate"}
                </button>
              </form>

              {customRules.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {customRules.map((r, i) => (
                    <span
                      key={`${r.column}-${r.rule_type}-${i}`}
                      className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full ui-card text-xs"
                    >
                      <span className="font-mono font-semibold">{r.column}</span>
                      <span className="ui-text-muted">{r.rule_type}</span>
                      <button
                        type="button"
                        disabled={savingRules}
                        aria-label={`Remove rule for ${r.column}`}
                        onClick={() => handleRemoveRule(i)}
                        className="text-rose-500 hover:text-rose-600 cursor-pointer disabled:opacity-40"
                      >
                        <Trash2 size={12} />
                      </button>
                    </span>
                  ))}
                </div>
              )}

              {rulesError && (
                <p className="text-xs font-semibold text-rose-600">{rulesError}</p>
              )}
                </div>
              </Motion.div>
            )}
          </AnimatePresence>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="ui-subtle border-b ui-border sticky top-0 z-10">
                <tr>
                  <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                    Row
                  </th>
                  <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                    Field
                  </th>
                  <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                    Status
                  </th>
                  <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                    Issue Description
                  </th>
                  <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                    Severity
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y ui-border">
                {filteredIssues.length === 0 ? (
                  <tr>
                    <td colSpan="5" className="px-6 py-12 text-center ui-text-muted">
                      <div className="flex flex-col items-center gap-2">
                        <CheckCircle2 className="w-10 h-10 text-emerald-500" />
                        <span className="text-sm font-medium">
                          No matching validation issues found.
                        </span>
                      </div>
                    </td>
                  </tr>
                ) : (
                  visibleIssues.map((issue, idx) => (
                    <tr
                      key={idx}
                      className="hover:bg-indigo-500/5 transition-colors"
                    >
                      <td className="px-5 py-3.5 whitespace-nowrap">
                        <span className="font-mono text-xs font-semibold ui-subtle px-2.5 py-1 rounded-md">
                          #{Number(issue.row ?? 0) + 1}
                        </span>
                      </td>
                      <td className="px-5 py-3.5 whitespace-nowrap">
                        <span className="text-xs font-mono font-semibold ui-text-secondary ui-subtle px-2 py-0.5 rounded">
                          {issue.field || "—"}
                        </span>
                      </td>
                      <td className="px-5 py-3.5 whitespace-nowrap">
                        <span
                          className={clsx(
                            "inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold border",
                            issue.status === "missing"
                              ? "bg-slate-500/10 ui-text-secondary border-slate-500/20"
                              : issue.status === "invalid"
                                ? "bg-rose-500/15 text-rose-600 border-rose-500/30"
                                : issue.status === "corrected"
                                  ? "bg-emerald-500/15 text-emerald-600 border-emerald-500/30"
                                  : issue.status === "needs_review"
                                    ? "bg-amber-500/15 text-amber-600 border-amber-500/30"
                                    : "bg-indigo-500/15 text-indigo-600 border-indigo-500/30"
                          )}
                        >
                          {(issue.status || "valid").replaceAll("_", " ")}
                        </span>
                      </td>
                      <td className="px-5 py-3.5 text-sm ui-text">
                        {issue.issue || issue.message}
                      </td>
                      <td className="px-5 py-3.5 whitespace-nowrap">
                        <span
                          className={clsx(
                            "inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-bold uppercase border",
                            issue.severity === "HIGH"
                              ? "bg-rose-500/15 text-rose-600 border-rose-500/30"
                              : issue.severity === "MEDIUM"
                                ? "bg-amber-500/15 text-amber-600 border-amber-500/30"
                                : "bg-yellow-500/15 text-yellow-600 border-yellow-500/30"
                          )}
                        >
                          {issue.severity}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
          {renderPagination(
            filteredIssues.length,
            countsByTab.validation,
            safeIssuesPage,
            setIssuesPage
          )}
        </div>
      </div>

      {/* Duplicates Panel */}
      <div
        role="tabpanel"
        aria-labelledby={`${baseId}-tab-duplicates`}
        hidden={activeTab !== "duplicates"}
      >
        <div className="max-h-[600px] overflow-y-auto custom-scrollbar overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="ui-subtle border-b ui-border sticky top-0 z-10">
              <tr>
                <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                  Row 1
                </th>
                <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                  Row 2
                </th>
                <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                  Matched Fields
                </th>
                <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                  Similarity
                </th>
                <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                  Classification
                </th>
              </tr>
            </thead>
            <tbody className="divide-y ui-border">
              {duplicates.length === 0 ? (
                <tr>
                  <td colSpan="5" className="px-6 py-12 text-center ui-text-muted">
                    <div className="flex flex-col items-center gap-2">
                      <CheckCircle2 className="w-10 h-10 text-emerald-500" />
                      <span className="text-sm font-medium">
                        No duplicate pairs detected.
                      </span>
                    </div>
                  </td>
                </tr>
              ) : (
                visibleDuplicates.map((dup, idx) => (
                  <tr
                    key={idx}
                    className="hover:bg-indigo-500/5 transition-colors"
                  >
                    <td className="px-5 py-3.5 whitespace-nowrap">
                      <span className="font-mono text-xs font-semibold ui-subtle px-2.5 py-1 rounded-md">
                        #{Number(dup.row_1 ?? 0) + 1}
                      </span>
                    </td>
                    <td className="px-5 py-3.5 whitespace-nowrap">
                      <span className="font-mono text-xs font-semibold ui-subtle px-2.5 py-1 rounded-md">
                        #{Number(dup.row_2 ?? 0) + 1}
                      </span>
                    </td>
                    <td className="px-5 py-3.5">
                      <div className="flex flex-wrap gap-1">
                        {(dup.matched_fields || []).length > 0 ? (
                          dup.matched_fields.map((f) => (
                            <span
                              key={f}
                              className="text-[11px] font-mono px-2 py-0.5 rounded ui-subtle ui-text-secondary"
                            >
                              {f}
                            </span>
                          ))
                        ) : (
                          <span className="text-xs ui-text-muted">company</span>
                        )}
                      </div>
                    </td>
                    <td className="px-5 py-3.5">
                      <div className="flex items-center gap-2.5">
                        <div className="w-24 h-2 rounded-full bg-slate-200 dark:bg-slate-700 overflow-hidden">
                          <div
                            className={clsx(
                              "h-full rounded-full",
                              dup.classification === "duplicate"
                                ? "bg-rose-500"
                                : dup.classification === "review"
                                  ? "bg-amber-500"
                                  : "bg-indigo-500"
                            )}
                            style={{ width: `${Math.min(100, dup.similarity || 0)}%` }}
                          />
                        </div>
                        <span className="text-xs font-mono font-bold ui-text">
                          {dup.similarity || 0}%
                        </span>
                      </div>
                    </td>
                    <td className="px-5 py-3.5 whitespace-nowrap">
                      <div className="flex flex-col gap-1">
                        <span
                          className={clsx(
                            "inline-flex w-fit items-center px-2.5 py-0.5 rounded-full text-[11px] font-bold border capitalize",
                            dup.classification === "duplicate"
                              ? "bg-rose-500/15 text-rose-600 border-rose-500/30"
                              : dup.classification === "review"
                                ? "bg-amber-500/15 text-amber-600 border-amber-500/30"
                                : "bg-indigo-500/15 text-indigo-600 border-indigo-500/30"
                          )}
                        >
                          {dup.match_type === "exact"
                            ? "Exact Duplicate"
                            : dup.classification === "duplicate"
                              ? "Fuzzy Duplicate"
                              : dup.classification === "review"
                                ? "Needs Review"
                                : "Unique"}
                        </span>
                        {dup.match_reason && (
                          <span className="text-[11px] ui-text-muted max-w-[260px] truncate" title={dup.match_reason}>
                            {dup.match_reason}
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
          {renderPagination(
            duplicates.length,
            countsByTab.duplicates,
            safeDupsPage,
            setDupsPage
          )}
        </div>
      </div>

      {/* AI Suggestions Panel (Interactive Accept/Reject wired to Export) */}
      <div
        role="tabpanel"
        aria-labelledby={`${baseId}-tab-ai`}
        hidden={activeTab !== "ai"}
      >
        <div className="max-h-[600px] overflow-y-auto custom-scrollbar">
          {suggestions.length > 0 && (
            <div className="px-5 py-3 border-b ui-border ui-subtle flex flex-wrap items-center justify-between gap-3">
              <div className="text-xs ui-text-secondary">
                <span className="font-mono font-bold ui-text">{acceptedCount}</span>{" "}
                fix{acceptedCount === 1 ? "" : "es"} queued for next CSV/JSON export
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <MotionButton
                  sheen={!autoCleaningAll}
                  onClick={handleAutoCleanAll}
                  disabled={autoCleaningAll}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-semibold cursor-pointer transition-colors"
                >
                  {autoCleaningAll ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <Wand2 size={13} />
                  )}
                  {autoCleaningAll ? "Cleaning All Rows..." : "Auto-Clean Entire Dataset"}
                </MotionButton>
                <MotionButton
                  onClick={handleAcceptHighConfidence}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold cursor-pointer transition-colors"
                >
                  <Sparkles size={13} />
                  Accept All ≥ 80%
                </MotionButton>
                {acceptedCount > 0 && (
                  <MotionButton
                    onClick={handleClearAccepted}
                    className="px-3 py-1.5 rounded-lg ui-card hover:border-rose-400 text-xs font-semibold ui-text-secondary cursor-pointer transition-colors"
                  >
                    Clear Selection
                  </MotionButton>
                )}
              </div>
            </div>
          )}

          {suggestions.length === 0 ? (
            <div className="px-6 py-12 text-center ui-text-muted">
              <div className="flex flex-col items-center gap-2">
                <Wand2 className="w-10 h-10 opacity-40" />
                <span className="text-sm font-medium">
                  No AI normalization suggestions generated for this dataset.
                </span>
              </div>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead className="ui-subtle border-b ui-border sticky top-0 z-10">
                  <tr>
                    <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                      Row
                    </th>
                    <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                      Field
                    </th>
                    <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                      Original
                    </th>
                    <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                      Suggested Fix
                    </th>
                    <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                      Confidence
                    </th>
                    <th className="px-5 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted">
                      Apply on Export
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y ui-border">
                  {visibleSuggestions.map((sug, idx) =>
                    Object.entries(sug.suggestions || {}).map(
                      ([field, correction], fieldIdx) => {
                        const suggestedVal =
                          correction.normalized ||
                          correction.corrected ||
                          correction.standardized ||
                          correction.function ||
                          correction.domain ||
                          "N/A";
                        const isDirectFix = Boolean(
                          (correction.corrected ||
                            correction.normalized ||
                            correction.standardized) &&
                          !String(correction.original || "").startsWith(
                            "Column '"
                          )
                        );
                        const accepted = isAccepted(sug.row, field);

                        return (
                          <tr
                            key={`${idx}-${fieldIdx}`}
                            className="hover:bg-indigo-500/5 transition-colors"
                          >
                            <td className="px-5 py-3.5 whitespace-nowrap">
                              <span className="font-mono text-xs font-semibold ui-subtle px-2.5 py-1 rounded-md">
                                #{Number(sug.row ?? 0) + 1}
                              </span>
                            </td>
                            <td className="px-5 py-3.5 whitespace-nowrap">
                              <span className="text-xs font-mono font-semibold ui-subtle px-2 py-0.5 rounded ui-text-secondary">
                                {field}
                              </span>
                            </td>
                            <td className="px-5 py-3.5">
                              {correction.original ? (
                                <span className="text-xs font-mono ui-text-muted line-through">
                                  {correction.original}
                                </span>
                              ) : (
                                <span className="ui-text-muted italic text-xs">
                                  —
                                </span>
                              )}
                            </td>
                            <td className="px-5 py-3.5">
                              <span className="inline-block text-xs font-mono font-semibold text-emerald-600 bg-emerald-500/10 border border-emerald-500/20 px-2.5 py-1 rounded-lg">
                                {suggestedVal}
                              </span>
                            </td>
                            <td className="px-5 py-3.5 whitespace-nowrap">
                              {correction.confidence !== undefined ? (
                                <div className="flex items-center gap-2">
                                  <div className="w-16 h-1.5 rounded-full bg-slate-200 dark:bg-slate-700 overflow-hidden">
                                    <div
                                      className={clsx(
                                        "h-full rounded-full",
                                        correction.confidence > 0.8
                                          ? "bg-emerald-500"
                                          : correction.confidence > 0.5
                                            ? "bg-amber-500"
                                            : "bg-rose-500"
                                      )}
                                      style={{
                                        width: `${Math.min(
                                          100,
                                          correction.confidence * 100
                                        )}%`,
                                      }}
                                    />
                                  </div>
                                  <span className="text-xs font-mono font-bold ui-text-secondary">
                                    {Math.round(correction.confidence * 100)}%
                                  </span>
                                </div>
                              ) : (
                                <span className="ui-text-muted text-xs">—</span>
                              )}
                            </td>
                            <td className="px-5 py-3.5 whitespace-nowrap">
                              {isDirectFix ? (
                                <MotionButton
                                  aria-pressed={accepted}
                                  onClick={() => toggleSuggestion(sug.row, field)}
                                  className={clsx(
                                    "inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold border transition-colors cursor-pointer",
                                    accepted
                                      ? "bg-emerald-600 text-white border-emerald-600 shadow-xs"
                                      : "ui-card ui-text-secondary hover:border-indigo-400"
                                  )}
                                >
                                  <Check size={13} />
                                  {accepted ? "Queued" : "Accept"}
                                </MotionButton>
                              ) : (
                                <span className="text-[11px] ui-text-muted">
                                  Advisory
                                </span>
                              )}
                            </td>
                          </tr>
                        );
                      }
                    )
                  )}
                </tbody>
              </table>
            </div>
          )}
          {renderPagination(
            suggestions.length,
            countsByTab.ai,
            safeSuggsPage,
            setSuggsPage
          )}
        </div>
      </div>
    </div>
  );
};

export default IssuesList;
