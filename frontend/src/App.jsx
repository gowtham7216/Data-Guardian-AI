import { useContext, useEffect, useRef, useState } from "react";
import axios from "axios";
import { AnimatePresence, MotionConfig, motion as Motion } from "framer-motion";
import {
  AlertTriangle,
  Check,
  Database,
  Download,
  FileSpreadsheet,
  FileText,
  LayoutDashboard,
  Loader2,
  Moon,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Sun,
  Table2,
  UploadCloud,
  X,
} from "lucide-react";
import FileUpload from "./components/FileUpload";
import ChatBot from "./components/ChatBot";
import Dashboard from "./components/Dashboard";
import IssuesList from "./components/IssuesList";
import DataTable from "./components/DataTable";
import Profile from "./components/Profile";
import ToastViewport from "./components/ToastViewport";
import { MotionButton } from "./components/MotionPrimitives";
import { DataContext, ThemeContext, ToastContext } from "./context/contexts";
import "./App.css";

const API_BASE_URL = "http://localhost:8000";

const buildExportFilename = (rawName, format) => {
  const base = String(rawName || "dataset")
    .trim()
    .replace(/\.[^.]+$/, "")
    .replace(/[^a-zA-Z0-9._-]+/g, "_")
    .replace(/^[._-]+|[._-]+$/g, "") || "dataset";
  if (format === "pdf") return `${base}_cleaned_report.pdf`;
  if (format === "json") return `${base}_cleaned_data.json`;
  if (format === "xlsx" || format === "xls") return `${base}_cleaned_data.xlsx`;
  return `${base}_cleaned_data.csv`;
};

const getPrimaryExportFormat = (rawName) => {
  const lower = String(rawName || "").trim().toLowerCase();
  if (lower.endsWith(".json")) return "json";
  if (lower.endsWith(".xlsx") || lower.endsWith(".xls")) return "xlsx";
  return "csv";
};

const WORKSPACE_VIEWS = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "schema", label: "Schema & Profile", icon: SlidersHorizontal },
  { id: "issues", label: "Issues & Auto-Fix", icon: AlertTriangle },
  { id: "data", label: "Data Explorer", icon: Table2 },
];

export default function App() {
  const { analysisData, fileName, loading, uploadProgress, acceptedCount, getAcceptedPayload } =
    useContext(DataContext);
  const { renderedScheme, toggleColorScheme } = useContext(ThemeContext);
  const toast = useContext(ToastContext);

  const [activeView, setActiveView] = useState("overview");
  const [exportingFormat, setExportingFormat] = useState(null);
  const [exportedFormat, setExportedFormat] = useState(null);
  const [health, setHealth] = useState({ status: "checking", label: "Checking backend..." });
  const uploadDialogRef = useRef(null);
  const pressedOutsideRef = useRef(false);
  const exportedTimerRef = useRef(null);

  useEffect(() => {
    return () => {
      if (exportedTimerRef.current) {
        window.clearTimeout(exportedTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    let mounted = true;
    axios
      .get(`${API_BASE_URL}/health`, { timeout: 5000 })
      .then((res) => {
        if (!mounted) return;
        const llm = res.data?.llm;
        const label = llm?.provider
          ? `${llm.provider}${llm.model ? ` · ${llm.model}` : ""}`
          : "Backend Connected";
        setHealth({ status: "online", label });
      })
      .catch(() => {
        if (!mounted) return;
        setHealth({ status: "offline", label: "Backend Offline" });
      });
    return () => {
      mounted = false;
    };
  }, []);

  // Light-dismiss fallback for browsers without native dialog closedby="any"
  const isOutsideDialog = (event, dialogEl) => {
    const r = dialogEl.getBoundingClientRect();
    return (
      event.clientX < r.left ||
      event.clientX > r.right ||
      event.clientY < r.top ||
      event.clientY > r.bottom
    );
  };

  const openUploadModal = () => {
    uploadDialogRef.current?.showModal();
  };

  const closeUploadModal = () => {
    uploadDialogRef.current?.close();
  };

  const handleExport = async (format = "csv") => {
    if (!analysisData || exportingFormat) return;

    setExportingFormat(format);
    setExportedFormat(null);
    try {
      const acceptedSuggestions = getAcceptedPayload();
      const datasetName = fileName || analysisData?.dataset_name || "dataset";
      const downloadName = buildExportFilename(datasetName, format);
      const response = await axios.post(
        `${API_BASE_URL}/export`,
        {
          format,
          accepted_suggestions: acceptedSuggestions,
          dataset_name: datasetName,
        },
        {
          responseType: format === "json" ? "json" : "blob",
        }
      );

      if (format === "csv" || format === "pdf" || format === "xlsx") {
        const mimeType =
          format === "pdf"
            ? "application/pdf"
            : format === "xlsx"
            ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            : "text/csv";
        const url = window.URL.createObjectURL(
          new Blob([response.data], { type: mimeType })
        );
        const link = document.createElement("a");
        link.href = url;
        link.setAttribute("download", downloadName);
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
      } else {
        const dataStr = JSON.stringify(response.data, null, 2);
        const dataBlob = new Blob([dataStr], { type: "application/json" });
        const url = window.URL.createObjectURL(dataBlob);
        const link = document.createElement("a");
        link.href = url;
        link.setAttribute("download", downloadName);
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
      }

      setExportedFormat(format);
      if (exportedTimerRef.current) {
        window.clearTimeout(exportedTimerRef.current);
      }
      exportedTimerRef.current = window.setTimeout(() => {
        setExportedFormat(null);
      }, 2200);

      toast.success(`Exported ${format.toUpperCase()}`, {
        description:
          acceptedCount > 0
            ? `Saved ${downloadName} with ${acceptedCount} queued fix${acceptedCount === 1 ? "" : "es"}.`
            : `Saved ${downloadName}`,
      });
    } catch (error) {
      if (import.meta.env.DEV) {
        console.error("Export error:", error);
      }
      toast.error("Export failed", {
        description:
          error.response?.data?.error ||
          "Could not generate the export file. Please verify the backend is running.",
      });
    } finally {
      setExportingFormat(null);
    }
  };

  const exporting = Boolean(exportingFormat);
  const issueCount = analysisData?.total_issues_count ?? analysisData?.issues?.length ?? 0;
  const dupCount = analysisData?.total_duplicates_count ?? analysisData?.duplicates?.length ?? 0;
  const activeDatasetName = fileName || analysisData?.dataset_name || "dataset.csv";
  const primaryExportFormat = getPrimaryExportFormat(activeDatasetName);
  const isPrimaryExporting = exportingFormat === primaryExportFormat;
  const isPrimaryExported = exportedFormat === primaryExportFormat;

  return (
    <MotionConfig reducedMotion="user">
      <div className="min-h-screen flex flex-col">
        {/* Sticky Minimalist Header */}
        <header className="ui-header sticky top-0 z-40">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <Motion.div
                whileHover={{ rotate: -6, scale: 1.05 }}
                transition={{ type: "spring", stiffness: 400, damping: 22 }}
                className="w-9 h-9 rounded-xl bg-indigo-600 flex items-center justify-center text-white shadow-sm shrink-0"
              >
                <ShieldCheck className="w-5 h-5" />
              </Motion.div>
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <h1 className="text-base sm:text-lg font-extrabold tracking-tight ui-text truncate">
                    Data Guardian <span className="text-indigo-500">AI</span>
                  </h1>
                  <span className="hidden sm:inline-block text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-500 border border-indigo-500/20">
                    v2.0
                  </span>
                </div>
                <p className="text-[11px] ui-text-muted truncate hidden sm:block">
                  {fileName ? `Active dataset: ${fileName}` : "Autonomous Data Quality & Schema Validation"}
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2 sm:gap-2.5 shrink-0">
              {/* Live Health Status Pill */}
              <div
                className={`hidden md:flex items-center gap-2 px-3 py-1.5 rounded-full border text-xs font-semibold ${
                  health.status === "online"
                    ? "bg-emerald-500/10 border-emerald-500/25 text-emerald-600 dark:text-emerald-400"
                    : health.status === "offline"
                    ? "bg-rose-500/10 border-rose-500/25 text-rose-600 dark:text-rose-400"
                    : "ui-subtle ui-text-muted"
                }`}
              >
                <span
                  className={`w-2 h-2 rounded-full ${
                    health.status === "online"
                      ? "bg-emerald-500 text-emerald-500 status-beacon"
                      : health.status === "offline"
                      ? "bg-rose-500"
                      : "bg-slate-400 animate-pulse"
                  }`}
                />
                <span>{health.label}</span>
              </div>

              {analysisData && (
                <>
                  <MotionButton
                    onClick={openUploadModal}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl ui-card hover:border-indigo-400 text-xs font-semibold transition-colors cursor-pointer"
                  >
                    <UploadCloud className="w-3.5 h-3.5 text-indigo-500" />
                    <span className="hidden sm:inline">New Dataset</span>
                  </MotionButton>

                  <MotionButton
                    sheen={!isPrimaryExporting && !isPrimaryExported}
                    onClick={() => handleExport(primaryExportFormat)}
                    disabled={exporting}
                    title={`Download cleaned dataset as ${primaryExportFormat.toUpperCase()} (matches uploaded format)`}
                    className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl disabled:opacity-50 text-white text-xs font-semibold shadow-xs transition-colors cursor-pointer ${
                      isPrimaryExported
                        ? "bg-emerald-600 hover:bg-emerald-700"
                        : "bg-indigo-600 hover:bg-indigo-700"
                    }`}
                  >
                    <AnimatePresence mode="wait" initial={false}>
                      {isPrimaryExporting ? (
                        <Motion.span
                          key="exporting"
                          initial={{ opacity: 0, y: 4 }}
                          animate={{ opacity: 1, y: 0 }}
                          exit={{ opacity: 0, y: -4 }}
                          transition={{ duration: 0.14 }}
                          className="inline-flex items-center gap-1.5"
                        >
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          <span>Exporting...</span>
                        </Motion.span>
                      ) : isPrimaryExported ? (
                        <Motion.span
                          key="exported"
                          initial={{ opacity: 0, scale: 0.9 }}
                          animate={{ opacity: 1, scale: 1 }}
                          exit={{ opacity: 0, scale: 0.9 }}
                          transition={{ duration: 0.15 }}
                          className="inline-flex items-center gap-1.5"
                        >
                          <Check className="w-3.5 h-3.5" />
                          <span>Saved!</span>
                        </Motion.span>
                      ) : (
                        <Motion.span
                          key="idle"
                          initial={{ opacity: 0, y: 4 }}
                          animate={{ opacity: 1, y: 0 }}
                          exit={{ opacity: 0, y: -4 }}
                          transition={{ duration: 0.14 }}
                          className="inline-flex items-center gap-1.5"
                        >
                          <Download className="w-3.5 h-3.5" />
                          <span>
                            {acceptedCount > 0
                              ? `Export ${primaryExportFormat.toUpperCase()} (${acceptedCount})`
                              : `Export ${primaryExportFormat.toUpperCase()}`}
                          </span>
                        </Motion.span>
                      )}
                    </AnimatePresence>
                  </MotionButton>

                  <MotionButton
                    onClick={() => handleExport("json")}
                    disabled={exporting}
                    className="hidden sm:inline-flex items-center gap-1.5 px-3 py-2 rounded-xl ui-card hover:border-indigo-400 disabled:opacity-50 text-xs font-semibold transition-colors cursor-pointer"
                  >
                    {exportingFormat === "json" ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-500" />
                    ) : exportedFormat === "json" ? (
                      <Check className="w-3.5 h-3.5 text-emerald-500" />
                    ) : null}
                    <span>JSON</span>
                  </MotionButton>

                  <MotionButton
                    onClick={() => handleExport("pdf")}
                    disabled={exporting}
                    title="Export human-readable PDF quality report"
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl ui-card hover:border-indigo-400 disabled:opacity-50 text-xs font-semibold transition-colors cursor-pointer"
                  >
                    {exportingFormat === "pdf" ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin text-rose-500" />
                    ) : exportedFormat === "pdf" ? (
                      <Check className="w-3.5 h-3.5 text-emerald-500" />
                    ) : (
                      <FileText className="w-3.5 h-3.5 text-rose-500" />
                    )}
                    <span>PDF</span>
                  </MotionButton>
                </>
              )}

              {/* Two-State Dark/Light Toggle */}
              <MotionButton
                onClick={toggleColorScheme}
                aria-label={
                  renderedScheme === "dark"
                    ? "Switch to light theme"
                    : "Switch to dark theme"
                }
                title={
                  renderedScheme === "dark"
                    ? "Switch to light theme"
                    : "Switch to dark theme"
                }
                className="p-2 rounded-xl ui-card hover:border-indigo-400 ui-text-secondary transition-colors cursor-pointer"
              >
                <AnimatePresence mode="wait" initial={false}>
                  <Motion.span
                    key={renderedScheme}
                    initial={{ rotate: -45, opacity: 0, scale: 0.8 }}
                    animate={{ rotate: 0, opacity: 1, scale: 1 }}
                    exit={{ rotate: 45, opacity: 0, scale: 0.8 }}
                    transition={{ duration: 0.16 }}
                    className="flex items-center justify-center"
                  >
                    {renderedScheme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
                  </Motion.span>
                </AnimatePresence>
              </MotionButton>
            </div>
          </div>

          {/* Workspace Navigation Bar (Only shown once dataset is loaded) */}
          {analysisData && !loading && (
            <nav
              aria-label="Workspace views"
              className="border-t ui-border max-w-7xl mx-auto px-4 sm:px-6 flex overflow-x-auto gap-1"
            >
              {WORKSPACE_VIEWS.map((view) => {
                const Icon = view.icon;
                const isCurrent = activeView === view.id;
                const badge =
                  view.id === "issues" ? issueCount + dupCount : null;
                return (
                  <button
                    key={view.id}
                    type="button"
                    aria-current={isCurrent ? "page" : undefined}
                    onClick={() => setActiveView(view.id)}
                    className={`relative shrink-0 inline-flex items-center gap-2 px-4 py-3 text-xs sm:text-sm font-semibold transition-colors cursor-pointer ${
                      isCurrent
                        ? "text-indigo-500"
                        : "ui-text-secondary hover:text-indigo-500"
                    }`}
                  >
                    <Icon size={15} aria-hidden="true" />
                    <span>{view.label}</span>
                    {badge !== null && badge > 0 && (
                      <Motion.span
                        key={badge}
                        initial={{ scale: 0.85 }}
                        animate={{ scale: 1 }}
                        className="px-1.5 py-0.5 rounded-full text-[10px] font-mono font-bold bg-indigo-500/15 text-indigo-500 tabular-nums"
                      >
                        {badge}
                      </Motion.span>
                    )}
                    {isCurrent && (
                      <Motion.span
                        layoutId="workspace-tab-indicator"
                        aria-hidden="true"
                        transition={{ type: "spring", stiffness: 460, damping: 34 }}
                        className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-indigo-500"
                      />
                    )}
                  </button>
                );
              })}
            </nav>
          )}
        </header>

        {/* Main Content */}
        <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6 sm:py-8">
          {/* Initial Ingestion State */}
          {!analysisData && !loading && (
            <Motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.25 }}
              className="max-w-3xl mx-auto space-y-6"
            >
              <div className="text-center space-y-2.5 pt-2">
                <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-indigo-500/10 border border-indigo-500/20 text-indigo-500 text-xs font-semibold">
                  <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Smart Profiling, Validation & Fuzzy Deduplication</span>
                </div>
                <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight ui-text">
                  Inspect & Clean Your Dataset
                </h2>
                <p className="text-sm ui-text-muted max-w-xl mx-auto leading-relaxed">
                  Upload any CSV or Excel file up to 500 MB to score completeness, validity,
                  uniqueness, and consistency across B2B fields and universal columns.
                </p>
              </div>

              <div className="ui-card rounded-2xl p-5 sm:p-8 shadow-sm">
                <FileUpload llmLabel={health.label} />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                {[
                  {
                    icon: <Database className="w-4 h-4 text-indigo-500" aria-hidden="true" />,
                    iconBg: "bg-indigo-500/10 border-indigo-500/20",
                    title: "Schema Detection",
                    desc: "Auto-maps business fields with per-row Accept or Clear overrides.",
                  },
                  {
                    icon: <AlertTriangle className="w-4 h-4 text-amber-500" aria-hidden="true" />,
                    iconBg: "bg-amber-500/10 border-amber-500/20",
                    title: "Deep Validation",
                    desc: "Detects typos, date conflicts, pattern drift, custom rules & fuzzy duplicates.",
                  },
                  {
                    icon: <FileSpreadsheet className="w-4 h-4 text-emerald-500" aria-hidden="true" />,
                    iconBg: "bg-emerald-500/10 border-emerald-500/20",
                    title: "Verified Export",
                    desc: "Apply auto-fixes and download dataset-named CSV, JSON, or PDF reports.",
                  },
                ].map((item, idx) => (
                  <Motion.div
                    key={item.title}
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: 0.08 + idx * 0.06, duration: 0.25 }}
                    className="ui-card-interactive rounded-2xl p-4 sm:p-5 space-y-2.5"
                  >
                    <div className="flex items-center gap-2.5">
                      <span className={`w-8 h-8 rounded-xl border flex items-center justify-center shrink-0 ${item.iconBg}`}>
                        {item.icon}
                      </span>
                      <span className="font-bold text-xs sm:text-sm ui-text">{item.title}</span>
                    </div>
                    <p className="text-xs ui-text-muted leading-relaxed">{item.desc}</p>
                  </Motion.div>
                ))}
              </div>
            </Motion.div>
          )}

          {/* Loading State */}
          {loading && (
            <Motion.div
              role="status"
              initial={{ opacity: 0, scale: 0.98 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ duration: 0.2 }}
              className="max-w-xl mx-auto ui-card rounded-2xl p-10 sm:p-12 text-center my-8 space-y-4"
            >
              <div className="w-12 h-12 mx-auto rounded-2xl bg-indigo-500/10 border border-indigo-500/25 flex items-center justify-center">
                <div className="animate-spin rounded-full h-6 w-6 border-2 border-indigo-600 border-t-transparent" />
              </div>
              <div>
                <p className="text-base font-bold ui-text">
                  {uploadProgress !== null && uploadProgress < 100
                    ? `Uploading Dataset (${uploadProgress}%)...`
                    : "Analyzing Dataset..."}
                </p>
                <p className="text-xs ui-text-muted mt-1">
                  Profiling columns, running validation rules, and calculating quality scores
                </p>
              </div>
              <div className="max-w-sm mx-auto">
                <progress
                  aria-label="Dataset analysis progress"
                  className="ui-progress"
                  max={100}
                  value={uploadProgress !== null && uploadProgress < 100 ? uploadProgress : undefined}
                />
              </div>
            </Motion.div>
          )}

          {/* Active Workspace Views */}
          {analysisData && !loading && (
            <div className="space-y-6">
              {/* Compact Dataset Context Strip */}
              <Motion.div
                initial={{ opacity: 0, y: -6 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.2 }}
                className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-2xl ui-card text-xs shadow-2xs"
              >
                <div className="flex flex-wrap items-center gap-2.5 min-w-0">
                  <span className="inline-flex items-center gap-1.5 font-bold ui-text truncate">
                    <FileSpreadsheet className="w-4 h-4 text-indigo-500 shrink-0" aria-hidden="true" />
                    {fileName || "Uploaded Dataset"}
                  </span>
                  <span className="px-2.5 py-0.5 rounded-full ui-subtle font-mono text-[11px] ui-text-muted tabular-nums">
                    {Number(analysisData.rows || 0).toLocaleString()} rows · {analysisData.profile?.column_count ?? 0} cols
                  </span>
                  {analysisData.is_cleaned && (
                    <Motion.span
                      initial={{ scale: 0.85, opacity: 0 }}
                      animate={{ scale: 1, opacity: 1 }}
                      className="px-2.5 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-600 dark:text-emerald-400 font-semibold text-[11px]"
                    >
                      Cleaned
                    </Motion.span>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] tabular-nums">
                  <span className="px-2.5 py-1 rounded-lg ui-subtle ui-text-secondary">
                    Issues: <strong className="ui-text">{Number(issueCount).toLocaleString()}</strong>
                  </span>
                  <span className="px-2.5 py-1 rounded-lg ui-subtle ui-text-secondary">
                    Duplicates: <strong className="ui-text">{Number(dupCount).toLocaleString()}</strong>
                  </span>
                </div>
              </Motion.div>

              <AnimatePresence mode="wait">
                <Motion.div
                  key={activeView}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
                >
                  {activeView === "overview" && <Dashboard data={analysisData} />}
                  {activeView === "schema" && <Profile profile={analysisData.profile} />}
                  {activeView === "issues" && <IssuesList data={analysisData} />}
                  {activeView === "data" && (
                    <DataTable
                      data={analysisData.sample_data}
                      title="Dataset Preview (First 100 Rows)"
                    />
                  )}
                </Motion.div>
              </AnimatePresence>
            </div>
          )}
        </main>

        {/* Native Accessible Modal Dialog for Uploading a New Dataset */}
        <dialog
          ref={uploadDialogRef}
          closedby="any"
          aria-labelledby="upload-dialog-title"
          onPointerDown={(e) => {
            pressedOutsideRef.current = isOutsideDialog(e, e.currentTarget);
          }}
          onPointerUp={(e) => {
            if (pressedOutsideRef.current && isOutsideDialog(e, e.currentTarget)) {
              closeUploadModal();
            }
            pressedOutsideRef.current = false;
          }}
          className="rounded-2xl shadow-2xl w-[94vw] max-w-2xl p-0 m-auto"
        >
          <div className="px-6 py-4 border-b ui-border flex items-center justify-between">
            <h1 id="upload-dialog-title" className="text-base font-bold ui-text">
              Upload New Dataset
            </h1>
            <button
              type="button"
              autoFocus
              aria-label="Close upload dialog"
              onClick={closeUploadModal}
              className="p-1.5 rounded-lg ui-subtle hover:border-indigo-400 ui-text-secondary cursor-pointer"
            >
              <X size={16} />
            </button>
          </div>
          <div className="p-6">
            <FileUpload
              llmLabel={health.label}
              onSuccess={() => {
                closeUploadModal();
                setActiveView("overview");
              }}
            />
          </div>
        </dialog>

        <ToastViewport />
        <ChatBot />
      </div>
    </MotionConfig>
  );
}
