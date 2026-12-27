"use client";

import { useCallback, useEffect, useState } from "react";
import { getJson } from "./api";

interface Loaded<T> {
  key: string;
  data?: T;
  error?: string;
}

export interface Resource<T> {
  data: T | undefined;
  error: string | undefined;
  loading: boolean;
  reload: () => void;
}

/** Loads JSON from `url` (null: nothing to load). Late answers to an older URL are ignored. */
export function useResource<T>(url: string | null): Resource<T> {
  const [version, setVersion] = useState(0);
  const [state, setState] = useState<Loaded<T>>({ key: "" });
  const key = `${version} ${url}`;

  useEffect(() => {
    if (url === null) return;
    let active = true;
    getJson<T>(url).then(
      (data) => active && setState({ key, data }),
      (error: unknown) =>
        active && setState({ key, error: error instanceof Error ? error.message : "Loading failed" }),
    );
    return () => {
      active = false;
    };
  }, [url, key]);

  const current = state.key === key;
  return {
    data: current ? state.data : undefined,
    error: current ? state.error : undefined,
    loading: url !== null && !current,
    reload: useCallback(() => setVersion((v) => v + 1), []),
  };
}
