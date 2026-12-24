import { useContext, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion as Motion } from "framer-motion";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Info,
  X,
} from "lucide-react";
import { ToastContext } from "../context/contexts";

const VARIANT_STYLES = {
  success: {
    icon: CheckCircle2,
    iconColor: "text-emerald-500",
    border: "border-emerald-500/30",
    bar: "bg-emerald-500",
    badgeBg: "bg-emerald-500/10",
  },
  error: {
    icon: AlertCircle,
    iconColor: "text-rose-500",
    border: "border-rose-500/35",
    bar: "bg-rose-500",
    badgeBg: "bg-rose-500/10",
  },
  warning: {
    icon: AlertTriangle,
    iconColor: "text-amber-500",
    border: "border-amber-500/35",
    bar: "bg-amber-500",
    badgeBg: "bg-amber-500/10",
  },
  info: {
    icon: Info,
    iconColor: "text-indigo-500",
    border: "border-indigo-500/30",
    bar: "bg-indigo-500",
    badgeBg: "bg-indigo-500/10",
  },
};

function ToastItem({ toast, onDismiss }) {
  const [paused, setPaused] = useState(false);
  const remainingRef = useRef(toast.duration ?? 4500);
  const startedAtRef = useRef(null);
  const timerRef = useRef(null);

  useEffect(() => {
    if (!toast.duration || toast.duration <= 0) return undefined;
    if (paused) return undefined;

    startedAtRef.current = performance.now();
    timerRef.current = window.setTimeout(() => {
      onDismiss(toast.id);
    }, remainingRef.current);

    return () => {
      if (timerRef.current) {
        window.clearTimeout(timerRef.current);
      }
      if (startedAtRef.current !== null) {
        const elapsed = performance.now() - startedAtRef.current;
        remainingRef.current = Math.max(0, remainingRef.current - elapsed);
        startedAtRef.current = null;
      }
    };
  }, [paused, toast.duration, toast.id, onDismiss]);

  const style = VARIANT_STYLES[toast.variant] || VARIANT_STYLES.info;
  const Icon = style.icon;

  return (
    <Motion.div
      layout
      initial={{ opacity: 0, x: 28, scale: 0.96 }}
      animate={{ opacity: 1, x: 0, scale: 1 }}
      exit={{ opacity: 0, x: 28, scale: 0.95, transition: { duration: 0.16 } }}
      transition={{ type: "spring", stiffness: 420, damping: 32 }}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocusCapture={() => setPaused(true)}
      onBlurCapture={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) {
          setPaused(false);
        }
      }}
      className={`pointer-events-auto relative w-full sm:w-[360px] rounded-2xl ui-card ${style.border} shadow-xl overflow-hidden backdrop-blur-md`}
    >
      <div className="p-3.5 pr-3 flex items-start gap-3">
        <span
          className={`w-8 h-8 rounded-xl ${style.badgeBg} flex items-center justify-center shrink-0 mt-0.5`}
        >
          <Icon className={`w-4 h-4 ${style.iconColor}`} aria-hidden="true" />
        </span>

        <div className="flex-1 min-w-0">
          <p className="text-xs sm:text-sm font-bold ui-text leading-snug">
            {toast.title}
          </p>
          {toast.description && (
            <p className="text-xs ui-text-muted mt-0.5 leading-relaxed break-words">
              {toast.description}
            </p>
          )}
          {toast.action && (
            <div className="mt-2">
              <button
                type="button"
                onClick={() => {
                  toast.action.onClick?.();
                  onDismiss(toast.id);
                }}
                className="inline-flex items-center px-2.5 py-1 rounded-lg bg-indigo-500/12 hover:bg-indigo-500/20 text-indigo-600 dark:text-indigo-400 text-[11px] font-bold transition-colors cursor-pointer"
              >
                {toast.action.label}
              </button>
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={() => onDismiss(toast.id)}
          aria-label="Dismiss notification"
          className="min-w-7 min-h-7 rounded-lg flex items-center justify-center ui-text-muted hover:ui-text hover:bg-slate-500/10 transition-colors cursor-pointer shrink-0"
        >
          <X className="w-3.5 h-3.5" aria-hidden="true" />
        </button>
      </div>

      {toast.duration > 0 && (
        <Motion.div
          aria-hidden="true"
          className={`h-0.5 origin-left ${style.bar} opacity-75`}
          initial={{ scaleX: 1 }}
          animate={{ scaleX: paused ? undefined : 0 }}
          transition={{ duration: toast.duration / 1000, ease: "linear" }}
        />
      )}
    </Motion.div>
  );
}

export default function ToastViewport() {
  const { toasts, dismiss, liveAnnouncement } = useContext(ToastContext);

  return (
    <>
      {/* Centralized Screen Reader Announcements */}
      <div className="sr-only-live" aria-live="polite" aria-atomic="true">
        {liveAnnouncement.polite}
      </div>
      <div className="sr-only-live" aria-live="assertive" aria-atomic="true">
        {liveAnnouncement.assertive}
      </div>

      <section
        role="region"
        aria-label="Notifications"
        className="pointer-events-none fixed top-20 right-4 left-4 sm:left-auto z-50 flex flex-col items-end gap-2.5"
      >
        <AnimatePresence initial={false} mode="popLayout">
          {toasts.map((t) => (
            <ToastItem key={t.id} toast={t} onDismiss={dismiss} />
          ))}
        </AnimatePresence>
      </section>
    </>
  );
}
