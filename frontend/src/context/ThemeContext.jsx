import { useCallback, useEffect, useState } from "react";
import { ThemeContext } from "./contexts";

const STORAGE_KEY = "color-scheme";

function getSystemScheme() {
  if (typeof window === "undefined" || !window.matchMedia) return "light";
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function readStoredScheme() {
  try {
    const val = localStorage.getItem(STORAGE_KEY);
    return val === "light" || val === "dark" ? val : null;
  } catch {
    return null;
  }
}

function syncMetaTag(storedScheme) {
  if (typeof document === "undefined") return;
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) {
    meta.content = storedScheme ?? "light dark";
  }
}

export const ThemeProvider = ({ children }) => {
  const [storedScheme, setStoredScheme] = useState(() => readStoredScheme());
  const [systemScheme, setSystemScheme] = useState(() => getSystemScheme());

  const renderedScheme = storedScheme ?? systemScheme;

  useEffect(() => {
    syncMetaTag(storedScheme);
  }, [storedScheme]);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (event) => {
      // Never remove storedScheme when OS changes; only track live system preference
      setSystemScheme(event.matches ? "dark" : "light");
    };
    mq.addEventListener("change", onChange);

    const onStorage = (event) => {
      if (event.key === STORAGE_KEY) {
        setStoredScheme(readStoredScheme());
      }
    };
    window.addEventListener("storage", onStorage);

    return () => {
      mq.removeEventListener("change", onChange);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  const toggleColorScheme = useCallback(() => {
    const currentSystem = getSystemScheme();
    const currentRendered = storedScheme ?? currentSystem;
    const target = currentRendered === "dark" ? "light" : "dark";

    if (target === currentSystem) {
      try {
        localStorage.removeItem(STORAGE_KEY);
      } catch {
        // ignore storage errors
      }
      setStoredScheme(null);
      syncMetaTag(null);
    } else {
      try {
        localStorage.setItem(STORAGE_KEY, target);
      } catch {
        // ignore storage errors
      }
      setStoredScheme(target);
      syncMetaTag(target);
    }
  }, [storedScheme]);

  return (
    <ThemeContext.Provider
      value={{
        renderedScheme,
        storedScheme,
        systemScheme,
        toggleColorScheme,
      }}
    >
      <div className="min-h-screen ui-page">{children}</div>
    </ThemeContext.Provider>
  );
};
