import { useCallback, useMemo, useState } from "react";
import { DataContext } from "./contexts";

const makeKey = (row, field) => `${row}::${field}`;

export const DataProvider = ({ children }) => {
  const [dataset, setDataset] = useState(null);
  const [fileName, setFileName] = useState("");
  const [analysisData, setAnalysisDataState] = useState(null);
  const [loading, setLoading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(null);
  const [uploadStatus, setUploadStatus] = useState({ message: "", type: "" });
  const [acceptedKeys, setAcceptedKeys] = useState(() => new Set());

  const setAnalysisData = useCallback((nextData) => {
    setAnalysisDataState(nextData);
    setAcceptedKeys(new Set());
  }, []);

  const isAccepted = useCallback(
    (row, field) => acceptedKeys.has(makeKey(row, field)),
    [acceptedKeys]
  );

  const toggleSuggestion = useCallback((row, field) => {
    const key = makeKey(row, field);
    setAcceptedKeys((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }, []);

  const acceptHighConfidence = useCallback(
    (minConfidence = 0.8) => {
      const suggestions = analysisData?.suggestions || analysisData?.ai_suggestions || [];
      const previousKeys = Array.from(acceptedKeys);
      const next = new Set(acceptedKeys);
      let addedCount = 0;
      for (const item of suggestions) {
        const row = item?.row;
        if (row === undefined || row === null) continue;
        for (const [field, corr] of Object.entries(item.suggestions || {})) {
          const val = corr?.corrected || corr?.normalized || corr?.standardized;
          const key = makeKey(row, field);
          if (val && Number(corr?.confidence ?? 0) >= minConfidence && !next.has(key)) {
            next.add(key);
            addedCount += 1;
          }
        }
      }
      setAcceptedKeys(next);
      return { addedCount, previousKeys };
    },
    [analysisData, acceptedKeys]
  );

  const clearAccepted = useCallback(() => {
    const previousKeys = Array.from(acceptedKeys);
    setAcceptedKeys(new Set());
    return previousKeys;
  }, [acceptedKeys]);

  const restoreAccepted = useCallback((keys = []) => {
    setAcceptedKeys(new Set(keys));
  }, []);

  const acceptedCount = acceptedKeys.size;

  const getAcceptedPayload = useCallback(() => {
    if (acceptedKeys.size === 0) return null;
    const suggestions = analysisData?.suggestions || analysisData?.ai_suggestions || [];
    const payload = [];

    for (const item of suggestions) {
      const row = item?.row;
      if (row === undefined || row === null) continue;
      const selectedForRow = {};
      for (const [field, corr] of Object.entries(item.suggestions || {})) {
        if (acceptedKeys.has(makeKey(row, field))) {
          selectedForRow[field] = corr;
        }
      }
      if (Object.keys(selectedForRow).length > 0) {
        payload.push({ row: Number(row), suggestions: selectedForRow });
      }
    }
    return payload.length > 0 ? payload : null;
  }, [analysisData, acceptedKeys]);

  const value = useMemo(
    () => ({
      dataset,
      setDataset,
      fileName,
      setFileName,
      analysisData,
      setAnalysisData,
      loading,
      setLoading,
      uploadProgress,
      setUploadProgress,
      uploadStatus,
      setUploadStatus,
      acceptedCount,
      isAccepted,
      toggleSuggestion,
      acceptHighConfidence,
      clearAccepted,
      restoreAccepted,
      getAcceptedPayload,
    }),
    [
      dataset,
      fileName,
      analysisData,
      setAnalysisData,
      loading,
      uploadProgress,
      uploadStatus,
      acceptedCount,
      isAccepted,
      toggleSuggestion,
      acceptHighConfidence,
      clearAccepted,
      restoreAccepted,
      getAcceptedPayload,
    ]
  );

  return <DataContext.Provider value={value}>{children}</DataContext.Provider>;
};
