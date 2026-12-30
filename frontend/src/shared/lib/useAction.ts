"use client";

// Run one action the founder starts with a button or form (buy, delete, send, confirm): the
// button shows it is busy, and a failure shows the backend's message. Used by every feature
// that changes something through the backend. Loading data uses useLoad instead.

import { useCallback, useRef, useState } from "react";

import { errorText } from "./api";

export type RunOptions = {
  // The page changes after success (a payment page, another session): the button stays off
  // until it does, so it can't be clicked twice.
  keepBusy?: boolean;
};

export type ActionState = {
  busy: boolean;
  error: string | null;
  // For a check made before calling the backend (for example "The file is empty").
  setError: (text: string | null) => void;
  // Never throws: a failure is shown through `error`.
  run: (work: () => Promise<void>, options?: RunOptions) => Promise<void>;
};

export function useAction(): ActionState {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // A second click can arrive before React has turned the button off, so the running action
  // is also kept here, where it is seen at once.
  const running = useRef(false);

  const run = useCallback(async (work: () => Promise<void>, options: RunOptions = {}) => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(null);
    try {
      await work();
      if (!options.keepBusy) {
        running.current = false;
        setBusy(false);
      }
    } catch (err) {
      setError(errorText(err));
      running.current = false;
      setBusy(false);
    }
  }, []);

  return { busy, error, setError, run };
}
