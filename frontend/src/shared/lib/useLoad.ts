"use client";

// Load data once when a component appears, and again when `key` changes or reload() is called.
// Used by every feature that shows data from the backend.

import { useCallback, useEffect, useState } from "react";

import { errorText } from "./api";

export type LoadState<T> = {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
};

export function useLoad<T>(key: string, load: () => Promise<T>): LoadState<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [round, setRound] = useState(0);

  useEffect(() => {
    let current = true; // ignore an answer that arrives after the component changed
    setLoading(true);
    load()
      .then((result) => {
        if (current) {
          setData(result);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (current) setError(errorText(err));
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => {
      current = false;
    };
    // `load` is a new function on every render, so it is left out on purpose: `key` says when
    // the data really changes.
  }, [key, round]);

  const reload = useCallback(() => setRound((n) => n + 1), []);
  return { data, error, loading, reload };
}
