import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";

export type CreateKind = "database" | "user";

interface CreateDrawerState {
  kind: CreateKind | null;
  presetDatabase: string | undefined;
  open: (kind: CreateKind, presetDatabase?: string) => void;
  close: () => void;
  switchTo: (kind: CreateKind) => void;
}

export function useCreateDrawer(): CreateDrawerState {
  const [params, setParams] = useSearchParams();

  const create = params.get("create");
  const kind: CreateKind | null =
    create === "database" || create === "user" ? create : null;
  const presetDatabase = params.get("database") ?? undefined;

  const open = useCallback(
    (next: CreateKind, preset?: string) => {
      const nextParams = new URLSearchParams(params);
      nextParams.set("create", next);
      if (preset === undefined) {
        nextParams.delete("database");
      } else {
        nextParams.set("database", preset);
      }
      setParams(nextParams);
    },
    [params, setParams],
  );

  const close = useCallback(() => {
    const nextParams = new URLSearchParams(params);
    nextParams.delete("create");
    nextParams.delete("database");
    setParams(nextParams, { replace: true });
  }, [params, setParams]);

  const switchTo = useCallback(
    (next: CreateKind) => {
      const nextParams = new URLSearchParams(params);
      nextParams.set("create", next);
      nextParams.delete("database");
      setParams(nextParams, { replace: true });
    },
    [params, setParams],
  );

  return { kind, presetDatabase, open, close, switchTo };
}
