"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/** Fetch on mount, when `deps` change, and on `reload()`. Keeps the previous data while refetching. */
export function useApi<T>(load: () => Promise<T>, deps: readonly unknown[] = []) {
  const [state, setState] = useState<{ data: T | null; error: string | null }>({ data: null, error: null });
  const [version, setVersion] = useState(0);
  const waiters = useRef<(() => void)[]>([]);

  useEffect(() => {
    let live = true;
    load()
      .then(
        (data) => live && setState({ data, error: null }),
        (e: unknown) => live && setState((s) => ({ data: s.data, error: e instanceof Error ? e.message : String(e) })),
      )
      .finally(() => {
        if (!live) return;
        waiters.current.splice(0).forEach((resolve) => resolve());
      });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version, ...deps]);

  /** Refetch; the returned promise settles once fresh data (or an error) is in state. */
  const reload = useCallback(
    () =>
      new Promise<void>((resolve) => {
        waiters.current.push(resolve);
        setVersion((v) => v + 1);
      }),
    [],
  );

  return { data: state.data, error: state.error, reload };
}
