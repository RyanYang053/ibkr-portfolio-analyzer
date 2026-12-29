"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

import { ApiError, request } from "./api";

const FRESH_MS = 60_000;
const cache = new Map<string, { at: number; data: unknown }>();
const pending = new Map<string, Promise<unknown>>();
const listeners = new Set<() => void>();
let epoch = 0;

/** Drop cached answers and make every mounted page load again. */
export function invalidate(): void {
  cache.clear();
  pending.clear();
  epoch += 1;
  listeners.forEach((notify) => notify());
}

export function useDataEpoch(): number {
  return useSyncExternalStore(
    (notify) => {
      listeners.add(notify);
      return () => listeners.delete(notify);
    },
    () => epoch,
    () => 0,
  );
}

function load<T>(path: string): Promise<T> {
  const running = pending.get(path);
  if (running) return running as Promise<T>;
  const started = request<T>(path)
    .then((data) => {
      if (pending.get(path) === started) cache.set(path, { at: Date.now(), data });
      return data;
    })
    .finally(() => {
      if (pending.get(path) === started) pending.delete(path);
    });
  pending.set(path, started);
  return started;
}

export type Resource<T> = {
  data: T | null;
  error: ApiError | null;
  /** Nothing to show yet. */
  loading: boolean;
  /** Showing the previous answer while the next one loads. */
  stale: boolean;
  reload: () => void;
};

export function useResource<T>(path: string | null): Resource<T> {
  const version = useDataEpoch();
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{ path: string | null; data: T | null; error: ApiError | null }>({
    path: null,
    data: null,
    error: null,
  });

  useEffect(() => {
    if (path === null) return;
    const cached = cache.get(path);
    let active = true;
    const settle = (data: T | null, error: ApiError | null) => {
      if (active) setState((current) => ({ path, data: data ?? (error && current.path !== path ? null : current.data), error }));
    };
    if (cached && Date.now() - cached.at < FRESH_MS) {
      settle(cached.data as T, null);
    } else {
      load<T>(path).then(
        (data) => settle(data, null),
        (reason: unknown) => settle(null, reason instanceof ApiError ? reason : new ApiError(0, String(reason))),
      );
    }
    return () => {
      active = false;
    };
  }, [path, version, attempt]);

  const reload = useCallback(() => {
    if (path !== null) cache.delete(path);
    setAttempt((value) => value + 1);
  }, [path]);
  const current = state.path === path;
  return {
    data: state.data,
    error: current ? state.error : null,
    loading: path !== null && state.data === null && !(current && state.error),
    stale: path !== null && !current && state.data !== null,
    reload,
  };
}
