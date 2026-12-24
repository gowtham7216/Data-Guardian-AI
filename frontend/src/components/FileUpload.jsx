import { useState, useContext, useEffect, useRef } from "react";
import axios from "axios";
import { AnimatePresence, motion as Motion } from "framer-motion";
import { DataContext, ToastContext } from "../context/contexts";
import { MotionButton } from "./MotionPrimitives";
import {
  Upload,
  FileText,
  FileSpreadsheet,
  X,
  CheckCircle2,
  AlertCircle,
  ArrowRight,
  ShieldCheck,
  Loader2,
} from "lucide-react";

const API_BASE_URL = "http://localhost:8000";
const MAX_UPLOAD_SIZE_MB = 500;
const MAX_UPLOAD_SIZE_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024;

const ANALYSIS_STAGES = [
  "Uploading & parsing records",
  "Profiling columns & canonical schema",
  "Running validation & fuzzy dedup",
  "Enriching fixes with Gemini AI",
];

export default function FileUpload({ onSuccess, llmLabel = "Data Guardian AI" }) {
  const {
    setFileName,
    setAnalysisData,
    loading,
    setLoading,
    uploadProgress,
    setUploadProgress,
    uploadStatus,
    setUploadStatus,
  } = useContext(DataContext);

  const toast = useContext(ToastContext);

  const status = uploadStatus?.message || "";
  const statusType = uploadStatus?.type || "";
  const setStatus = (message) =>
    setUploadStatus((prev) => ({ ...(prev || {}), message }));
  const setStatusType = (type) =>
    setUploadStatus((prev) => ({ ...(prev || {}), type }));
  const [selectedFile, setSelectedFile] = useState(null);
  const [isDragging, setIsDragging] = useState(false);
  const [stageIndex, setStageIndex] = useState(0);
  const fileInputRef = useRef(null);

  useEffect(() => {
    if (!loading || (uploadProgress !== null && uploadProgress < 100)) {
      return undefined;
    }
    const timer = window.setInterval(() => {
      setStageIndex((prev) => Math.min(ANALYSIS_STAGES.length - 1, Math.max(1, prev + 1)));
    }, 1800);
    return () => window.clearInterval(timer);
  }, [loading, uploadProgress]);

  const activeStageIndex =
    uploadProgress !== null && uploadProgress < 100
      ? 0
      : Math.max(1, stageIndex);

  const handleFileChange = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;

    const filename = file.name.toLowerCase();
    const validExtensions = [".csv", ".xlsx", ".xls", ".json"];
    const isValidFile = validExtensions.some((ext) => filename.endsWith(ext));

    if (!isValidFile) {
      setStatus("Only CSV, Excel (.xlsx, .xls), and JSON (.json) files are supported.");
      setStatusType("error");
      return;
    }

    if (file.size > MAX_UPLOAD_SIZE_BYTES) {
      const sizeMb = (file.size / (1024 * 1024)).toFixed(1);
      setSelectedFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      setStatus(
        `File is too large (${sizeMb} MB). Maximum allowed upload size is ${MAX_UPLOAD_SIZE_MB} MB.`
      );
      setStatusType("error");
      return;
    }

    setSelectedFile(file);
    setFileName(file.name);
    setStatus("File ready. Click 'Analyze Dataset' to inspect quality.");
    setStatusType("info");
  };

  const handleAnalyze = async () => {
    if (!selectedFile) {
      setStatus("Please select a file first.");
      setStatusType("error");
      return;
    }

    setStageIndex(0);
    setLoading(true);
    setUploadProgress(0);
    setUploadStatus({
      message: `Uploading & analyzing dataset via ${llmLabel}...`,
      type: "info",
    });

    try {
      const formData = new FormData();
      formData.append("file", selectedFile);

      const response = await axios.post(`${API_BASE_URL}/analyze`, formData, {
        headers: { "Content-Type": "multipart/form-data" },
        timeout: 600000,
        maxBodyLength: Infinity,
        maxContentLength: Infinity,
        onUploadProgress: (progressEvent) => {
          if (progressEvent.total) {
            const pct = Math.min(
              100,
              Math.round((progressEvent.loaded * 100) / progressEvent.total)
            );
            setUploadProgress(pct);
          }
        },
      });

      if (!response.data || response.data.error) {
        throw new Error(response.data?.error || "Invalid response from server");
      }

      setAnalysisData(response.data);
      const analyzedMsg = `Analyzed ${Number(response.data.rows || 0).toLocaleString()} rows — Quality Score: ${Math.round(
        response.data.score
      )}/100`;
      setUploadStatus({
        message: analyzedMsg,
        type: "success",
      });
      toast.success("Dataset ready", {
        description: `${selectedFile.name} · ${analyzedMsg}`,
      });
      onSuccess?.();
    } catch (error) {
      if (import.meta.env.DEV) {
        console.error("Analyze error:", error);
      }
      if (error.code === "ECONNABORTED") {
        setUploadStatus({
          message: "Analysis timed out after 5 minutes. Try splitting the CSV or checking backend logs.",
          type: "error",
        });
      } else if (error.response) {
        setUploadStatus({
          message:
            error.response.data?.error || `Server error (${error.response.status})`,
          type: "error",
        });
      } else {
        setUploadStatus({
          message:
            "Backend unreachable or connection reset during upload. Ensure python3 backend_server.py is running on port 8000.",
          type: "error",
        });
      }
    } finally {
      setUploadProgress(null);
      setLoading(false);
    }
  };

  const handleDragOver = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(true);
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      handleFileChange({ target: { files: [file] } });
    }
  };

  const clearFile = () => {
    setSelectedFile(null);
    setStatus("");
    setStatusType("");
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const getFileIcon = (filename) => {
    if (!filename) return <Upload className="w-7 h-7 text-indigo-500" />;
    const lower = filename.toLowerCase();
    if (lower.endsWith(".csv"))
      return <FileText className="w-7 h-7 text-emerald-500" />;
    if (lower.endsWith(".xlsx") || lower.endsWith(".xls"))
      return <FileSpreadsheet className="w-7 h-7 text-emerald-600" />;
    return <Upload className="w-7 h-7 text-indigo-500" />;
  };

  return (
    <div className="w-full space-y-4">
      <div
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={`relative rounded-2xl border-2 border-dashed p-8 sm:p-10 transition-all duration-200 text-center ${
          loading
            ? "border-indigo-500/80 bg-indigo-500/5 ring-4 ring-indigo-500/10"
            : isDragging
            ? "border-indigo-500 bg-indigo-500/10 ring-4 ring-indigo-500/15 scale-[1.005]"
            : selectedFile
            ? "border-emerald-500/70 bg-emerald-500/5"
            : "ui-border ui-subtle hover:border-indigo-400/80 hover:bg-indigo-500/[0.02]"
        }`}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".csv,.xlsx,.xls,.json"
          className="hidden"
          onChange={handleFileChange}
          disabled={loading}
        />

        <div className="flex flex-col items-center justify-center">
          {loading ? (
            <Motion.div
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              className="w-full max-w-md space-y-4 py-2 text-left"
            >
              <div className="flex items-center gap-3">
                <div className="w-11 h-11 rounded-2xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center shrink-0">
                  <Loader2 className="w-5 h-5 text-indigo-500 animate-spin" aria-hidden="true" />
                </div>
                <div className="min-w-0">
                  <p className="text-sm font-bold ui-text">
                    {uploadProgress !== null && uploadProgress < 100
                      ? `Uploading dataset (${uploadProgress}%)...`
                      : ANALYSIS_STAGES[activeStageIndex]}
                  </p>
                  <p className="text-xs ui-text-muted mt-0.5 truncate">{llmLabel}</p>
                </div>
              </div>

              <progress
                aria-label="Dataset analysis progress"
                className="ui-progress"
                max={100}
                value={uploadProgress !== null && uploadProgress < 100 ? uploadProgress : undefined}
              />

              <div className="grid grid-cols-2 gap-1.5 pt-1">
                {ANALYSIS_STAGES.map((label, idx) => {
                  const done = idx < activeStageIndex;
                  const active = idx === activeStageIndex;
                  return (
                    <div
                      key={label}
                      className={`flex items-center gap-1.5 text-[11px] px-2.5 py-1.5 rounded-lg border transition-colors ${
                        done
                          ? "bg-emerald-500/10 border-emerald-500/25 text-emerald-600 dark:text-emerald-400 font-semibold"
                          : active
                          ? "bg-indigo-500/10 border-indigo-500/30 text-indigo-600 dark:text-indigo-400 font-semibold"
                          : "ui-subtle ui-text-muted opacity-70"
                      }`}
                    >
                      {done ? (
                        <CheckCircle2 className="w-3 h-3 shrink-0" aria-hidden="true" />
                      ) : active ? (
                        <Loader2 className="w-3 h-3 shrink-0 animate-spin" aria-hidden="true" />
                      ) : (
                        <span className="w-2 h-2 rounded-full bg-current opacity-40 shrink-0 mx-0.5" />
                      )}
                      <span className="truncate">{label}</span>
                    </div>
                  );
                })}
              </div>
            </Motion.div>
          ) : selectedFile ? (
            <Motion.div
              initial={{ opacity: 0, scale: 0.97 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ duration: 0.2 }}
              className="flex flex-col items-center"
            >
              <div className="w-14 h-14 rounded-2xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center mb-3 shadow-xs">
                {getFileIcon(selectedFile.name)}
              </div>
              <p className="text-base font-bold ui-text mb-1 break-all max-w-md">
                {selectedFile.name}
              </p>
              <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full ui-card text-xs font-mono ui-text-muted mb-5">
                <span>
                  {selectedFile.size >= 1024 * 1024
                    ? `${(selectedFile.size / (1024 * 1024)).toFixed(2)} MB`
                    : `${(selectedFile.size / 1024).toFixed(1)} KB`}
                </span>
                <span aria-hidden="true">·</span>
                <span className="text-emerald-600 dark:text-emerald-400 font-semibold">
                  Ready
                </span>
              </div>
              <div className="flex flex-wrap items-center justify-center gap-2.5">
                <MotionButton
                  sheen
                  onClick={handleAnalyze}
                  disabled={loading}
                  className="px-5 py-2.5 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white rounded-xl font-semibold text-sm transition-colors cursor-pointer shadow-sm inline-flex items-center gap-2"
                >
                  <span>Analyze Dataset</span>
                  <ArrowRight className="w-4 h-4" aria-hidden="true" />
                </MotionButton>
                <MotionButton
                  onClick={clearFile}
                  disabled={loading}
                  className="px-4 py-2.5 ui-card hover:border-rose-400/60 hover:text-rose-500 rounded-xl font-medium text-sm transition-colors cursor-pointer inline-flex items-center gap-1.5"
                >
                  <X className="w-4 h-4" aria-hidden="true" />
                  <span>Remove</span>
                </MotionButton>
              </div>
            </Motion.div>
          ) : (
            <>
              <Motion.div
                animate={isDragging ? { y: -4, scale: 1.06 } : { y: 0, scale: 1 }}
                transition={{ type: "spring", stiffness: 420, damping: 24 }}
                className="w-14 h-14 rounded-2xl bg-indigo-500/10 border border-indigo-500/25 flex items-center justify-center mb-4 shadow-xs"
              >
                <Upload className="w-6 h-6 text-indigo-500" aria-hidden="true" />
              </Motion.div>
              <p className="text-base sm:text-lg font-extrabold tracking-tight ui-text mb-1.5">
                Drop your CSV or Excel file here
              </p>
              <p className="text-xs sm:text-sm ui-text-muted mb-5 max-w-md leading-relaxed">
                Supports <span className="font-mono font-semibold ui-text">.csv</span>,{" "}
                <span className="font-mono font-semibold ui-text">.xlsx</span>, and{" "}
                <span className="font-mono font-semibold ui-text">.xls</span> up to{" "}
                <span className="font-mono font-semibold ui-text">{MAX_UPLOAD_SIZE_MB} MB</span>.
              </p>
              <MotionButton
                sheen
                onClick={() => fileInputRef.current?.click()}
                className="px-6 py-2.5 bg-indigo-600 hover:bg-indigo-700 text-white font-semibold text-sm rounded-xl shadow-sm transition-colors cursor-pointer inline-flex items-center gap-2"
              >
                <span>Choose File</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </MotionButton>

              <div className="mt-6 pt-4 border-t ui-border w-full flex flex-wrap items-center justify-center gap-2 text-[11px] ui-text-muted">
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full ui-card">
                  <ShieldCheck className="w-3.5 h-3.5 text-emerald-500" aria-hidden="true" />
                  B2B + Universal Validation
                </span>
                <span className="px-2.5 py-1 rounded-full ui-card">
                  Fuzzy Deduplication
                </span>
                <span className="px-2.5 py-1 rounded-full ui-card">
                  CSV · JSON · PDF Export
                </span>
              </div>
            </>
          )}
        </div>
      </div>

      <AnimatePresence>
        {status && (
          <Motion.div
            role="status"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.18 }}
            className={`p-3.5 rounded-xl flex items-start gap-2.5 border text-sm ${
              statusType === "success"
                ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
                : statusType === "error"
                ? "bg-rose-500/10 border-rose-500/30 text-rose-700 dark:text-rose-300"
                : "bg-indigo-500/10 border-indigo-500/30 ui-text"
            }`}
          >
            {statusType === "success" ? (
              <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0 mt-0.5" aria-hidden="true" />
            ) : statusType === "error" ? (
              <AlertCircle className="w-4 h-4 text-rose-500 shrink-0 mt-0.5" aria-hidden="true" />
            ) : (
              <div className="w-4 h-4 border-2 border-indigo-500 border-t-transparent rounded-full animate-spin shrink-0 mt-0.5" aria-hidden="true" />
            )}
            <span className="font-medium leading-snug">{status}</span>
          </Motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
