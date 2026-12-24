import React from "react";
import { motion as Motion } from "framer-motion";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  Cell,
} from "recharts";
import {
  AlertTriangle,
  CheckCircle2,
  CopyCheck,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import AutoCleanPanel from "./AutoCleanPanel";
import { AnimatedNumber } from "./MotionPrimitives";

const Dashboard = ({ data }) => {
  if (!data) return null;

  const rawScore = Number(data.score ?? data.quality_score ?? 0);
  const clampedRaw = Math.min(100, Math.max(0, rawScore));
  const clampedScore =
    clampedRaw < 100 && Math.round(clampedRaw) === 100
      ? Number(clampedRaw.toFixed(1))
      : Math.round(clampedRaw);

  const scoreMeta =
    clampedScore >= 80
      ? {
          label: "Production Ready",
          ringColor: "#10b981",
          badgeClass: "bg-emerald-500/15 text-emerald-600 border-emerald-500/30",
        }
      : clampedScore >= 50
      ? {
          label: "Needs Attention",
          ringColor: "#f59e0b",
          badgeClass: "bg-amber-500/15 text-amber-600 border-amber-500/30",
        }
      : {
          label: "Critical Issues",
          ringColor: "#ef4444",
          badgeClass: "bg-rose-500/15 text-rose-600 border-rose-500/30",
        };

  const radius = 54;
  const circumference = 2 * Math.PI * radius;
  const strokeOffset = circumference - (clampedScore / 100) * circumference;

  const riskData = [
    { name: "High Risk", value: data.risk_summary?.high || 0, color: "#ef4444" },
    { name: "Medium Risk", value: data.risk_summary?.medium || 0, color: "#f59e0b" },
    { name: "Low Risk", value: data.risk_summary?.low || 0, color: "#eab308" },
    { name: "Clean", value: data.risk_summary?.clean || 0, color: "#10b981" },
  ];

  const dimensions = [
    {
      key: "completeness",
      label: "Completeness",
      weight: "35%",
      value: data.completeness_score ?? data.quality_breakdown?.completeness?.score ?? 0,
      fillStyle: "#4f46e5",
    },
    {
      key: "validity",
      label: "Validity",
      weight: "35%",
      value: data.validity_score ?? data.quality_breakdown?.validity?.score ?? 0,
      fillStyle: "#10b981",
    },
    {
      key: "uniqueness",
      label: "Uniqueness",
      weight: "20%",
      value: data.uniqueness_score ?? data.quality_breakdown?.uniqueness?.score ?? 0,
      fillStyle: "#0ea5e9",
    },
    {
      key: "consistency",
      label: "Consistency",
      weight: "10%",
      value: data.consistency_score ?? data.quality_breakdown?.consistency?.score ?? 0,
      fillStyle: "#8b5cf6",
    },
  ];

  const priorityCards = [
    {
      label: "High Priority",
      value: data.risk_summary?.high || 0,
      hint: "Immediate action",
      accent: "border-l-rose-500",
      icon: <ShieldAlert className="w-4 h-4 text-rose-500" />,
    },
    {
      label: "Medium Priority",
      value: data.risk_summary?.medium || 0,
      hint: "Standardization needed",
      accent: "border-l-amber-500",
      icon: <AlertTriangle className="w-4 h-4 text-amber-500" />,
    },
    {
      label: "Low Priority",
      value: data.risk_summary?.low || 0,
      hint: "Minor formatting",
      accent: "border-l-yellow-500",
      icon: <AlertTriangle className="w-4 h-4 text-yellow-500" />,
    },
    {
      label: "Clean Records",
      value: data.risk_summary?.clean || 0,
      hint: "Ready for export",
      accent: "border-l-emerald-500",
      icon: <CheckCircle2 className="w-4 h-4 text-emerald-500" />,
    },
  ];

  const duplicateCount =
    data.total_duplicates_count ?? data.metrics?.duplicate_pairs ?? data.duplicates?.length ?? 0;
  const suggestionCount =
    data.total_suggestions_count ??
    data.metrics?.suggestions_count ??
    (data.suggestions || data.ai_suggestions || []).length;

  return (
    <div className="space-y-6">
      {/* Full-Dataset Auto-Clean Engine & Before/After Audit */}
      <AutoCleanPanel data={data} />

      {/* Top Row: Score Gauge + 4 Quality Dimensions */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Quality Score Ring Card */}
        <Motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.25 }}
          className="lg:col-span-4 ui-card rounded-2xl p-6 shadow-xs flex flex-col items-center justify-between text-center"
        >
          <div className="w-full flex items-center justify-between mb-3">
            <span className="text-xs font-bold uppercase tracking-wider ui-text-muted">
              Overall Quality Score
            </span>
            <Motion.span
              key={scoreMeta.label}
              initial={{ scale: 0.9, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={{ duration: 0.2 }}
              className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${scoreMeta.badgeClass}`}
            >
              {scoreMeta.label}
            </Motion.span>
          </div>

          <div className="relative w-36 h-36 my-2 flex items-center justify-center">
            <svg className="w-36 h-36 -rotate-90" viewBox="0 0 128 128" aria-hidden="true">
              <circle
                cx="64"
                cy="64"
                r={radius}
                fill="none"
                stroke="currentColor"
                strokeWidth="10"
                className="opacity-15"
              />
              <Motion.circle
                cx="64"
                cy="64"
                r={radius}
                fill="none"
                stroke={scoreMeta.ringColor}
                strokeWidth="10"
                strokeLinecap="round"
                strokeDasharray={circumference}
                initial={{ strokeDashoffset: circumference }}
                animate={{ strokeDashoffset: strokeOffset }}
                transition={{ duration: 0.85, ease: [0.22, 1, 0.36, 1] }}
              />
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-4xl font-extrabold font-mono tracking-tight ui-text tabular-nums">
                <AnimatedNumber
                  value={clampedScore}
                  decimals={Number.isInteger(clampedScore) ? 0 : 1}
                  format={false}
                />
              </span>
              <span className="text-xs ui-text-muted font-medium">/ 100</span>
            </div>
          </div>

          <div className="w-full pt-3 mt-2 border-t ui-border grid grid-cols-2 gap-3 text-xs">
            <div className="ui-subtle rounded-xl px-3 py-2.5">
              <span className="block ui-text-muted">Duplicate Pairs</span>
              <span className="font-mono font-bold text-sm ui-text inline-flex items-center gap-1 mt-0.5 tabular-nums">
                <CopyCheck className="w-3.5 h-3.5 text-indigo-500" aria-hidden="true" />
                <AnimatedNumber value={duplicateCount} />
              </span>
            </div>
            <div className="ui-subtle rounded-xl px-3 py-2.5">
              <span className="block ui-text-muted">Auto-Fixes</span>
              <span className="font-mono font-bold text-sm ui-text inline-flex items-center gap-1 mt-0.5 tabular-nums">
                <Sparkles className="w-3.5 h-3.5 text-emerald-500" aria-hidden="true" />
                <AnimatedNumber value={suggestionCount} />
              </span>
            </div>
          </div>
        </Motion.div>

        {/* Dimensions Card */}
        <Motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.25, delay: 0.05 }}
          className="lg:col-span-8 ui-card rounded-2xl p-6 shadow-xs flex flex-col justify-between"
        >
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-base font-bold ui-text">Quality Dimensions</h3>
              <p className="text-xs ui-text-muted">
                Weighted score across completeness, validity, uniqueness, and consistency
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {dimensions.map((dimension, idx) => {
              const rawPct = Math.min(100, Math.max(0, (dimension.value || 0) * 100));
              const pct =
                rawPct < 100 && Math.round(rawPct) === 100
                  ? Number(rawPct.toFixed(1))
                  : Math.round(rawPct);
              const labelId = `dim-${dimension.key}`;
              return (
                <Motion.div
                  key={dimension.key}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.22, delay: 0.06 + idx * 0.04 }}
                  className="ui-subtle rounded-xl p-4 flex flex-col justify-between gap-2.5"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span
                        id={labelId}
                        className="text-xs font-bold uppercase tracking-wider ui-text-secondary"
                      >
                        {dimension.label}
                      </span>
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded ui-card ui-text-muted">
                        {dimension.weight}
                      </span>
                    </div>
                    <span className="text-base font-extrabold font-mono ui-text tabular-nums">
                      <AnimatedNumber
                        value={pct}
                        decimals={Number.isInteger(pct) ? 0 : 1}
                        format={false}
                      />
                      %
                    </span>
                  </div>
                  <progress
                    aria-labelledby={labelId}
                    className="ui-progress"
                    max={100}
                    value={pct}
                    style={{ "--progress-bar-fill": dimension.fillStyle }}
                  />
                </Motion.div>
              );
            })}
          </div>
        </Motion.div>
      </div>

      {/* Priority KPI Row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {priorityCards.map((card, idx) => (
          <Motion.div
            key={card.label}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.22, delay: 0.1 + idx * 0.05 }}
            className={`ui-card-interactive rounded-2xl p-5 shadow-xs border-l-4 ${card.accent}`}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-semibold uppercase tracking-wider ui-text-muted">
                {card.label}
              </span>
              {card.icon}
            </div>
            <div className="text-3xl font-extrabold font-mono ui-text tabular-nums">
              <AnimatedNumber value={card.value || 0} />
            </div>
            <div className="text-xs ui-text-muted mt-1">{card.hint}</div>
          </Motion.div>
        ))}
      </div>

      {/* Distribution Chart */}
      <div className="ui-card rounded-2xl p-6 shadow-xs">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h3 className="text-sm font-bold uppercase tracking-wider ui-text-secondary">
              Record Risk Distribution
            </h3>
            <p className="text-xs ui-text-muted">
              Breakdown of detected issue severities vs. clean rows
            </p>
          </div>
        </div>
        <div className="h-44 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={riskData} layout="vertical" margin={{ left: 10, right: 20 }}>
              <XAxis type="number" hide />
              <YAxis
                dataKey="name"
                type="category"
                width={96}
                tick={{ fontSize: 12, fill: "#94a3b8", fontWeight: 600 }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                cursor={{ fill: "rgba(99, 102, 241, 0.08)" }}
                contentStyle={{
                  backgroundColor: "var(--surface-card)",
                  borderColor: "var(--border-subtle)",
                  color: "var(--text-primary)",
                  borderRadius: "10px",
                  fontSize: "12px",
                }}
              />
              <Bar dataKey="value" radius={[0, 6, 6, 0]} barSize={22}>
                {riskData.map((entry, index) => (
                  <Cell key={index} fill={entry.color} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
};

export default Dashboard;
