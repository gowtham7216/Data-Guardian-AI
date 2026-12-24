import { useCallback, useMemo, useRef, useState } from "react";
import { ToastContext } from "./contexts";

const MAX_VISIBLE_TOASTS = 4;

export const ToastProvider = ({ children }) => {
  const [toasts, setToasts] = useState([]);
  const [liveAnnouncement, setLiveAnnouncement] = useState({
    polite: "",
    assertive: "",
  });
  const counterRef = useRef(0);

  const announce = useCallback((message, isAssertive = false) => {
    if (!message) return;
    if (typeof document !== "undefined" && typeof document.ariaNotify === "function") {
      document.ariaNotify(message, {
        priority: isAssertive ? "high" : "normal",
      });
      return;
    }
    setLiveAnnouncement((prev) => ({
      ...prev,
      [isAssertive ? "assertive" : "polite"]: `${message}`,
    }));
  }, []);

  const dismiss = useCallback((id) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const clearAll = useCallback(() => {
    setToasts([]);
  }, []);

  const notify = useCallback(
    ({
      title,
      description = "",
      variant = "info",
      duration = 4500,
      action = null,
    }) => {
      counterRef.current += 1;
      const id = `toast-${Date.now()}-${counterRef.current}`;
      const nextToast = {
        id,
        title,
        description,
        variant,
        duration,
        action,
      };

      setToasts((prev) => [...prev.slice(-(MAX_VISIBLE_TOASTS - 1)), nextToast]);

      const spoken = [title, description].filter(Boolean).join(". ");
      const withActionHint = action ? `${spoken}. Actions available.` : spoken;
      announce(withActionHint, variant === "error");

      return id;
    },
    [announce]
  );

  const toast = useMemo(
    () => ({
      notify,
      dismiss,
      clearAll,
      success: (title, opts = {}) =>
        notify({ title, variant: "success", ...opts }),
      error: (title, opts = {}) =>
        notify({ title, variant: "error", duration: 6500, ...opts }),
      info: (title, opts = {}) => notify({ title, variant: "info", ...opts }),
      warning: (title, opts = {}) =>
        notify({ title, variant: "warning", duration: 5500, ...opts }),
    }),
    [notify, dismiss, clearAll]
  );

  const value = useMemo(
    () => ({
      toasts,
      liveAnnouncement,
      ...toast,
    }),
    [toasts, liveAnnouncement, toast]
  );

  return <ToastContext.Provider value={value}>{children}</ToastContext.Provider>;
};
