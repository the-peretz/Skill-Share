import { createContext, useContext, useState, type ReactNode } from "react";

export type Mode = "discover" | "installs" | "review";
const defaults = {
  query: "",
  team: "",
  status: "",
  sort: "recent",
  updatesOnly: false,
};
type Controls = typeof defaults;

const CatalogContext = createContext<{
  views: Record<Mode, Controls>;
  patch: (mode: Mode, values: Partial<Controls>) => void;
} | null>(null);

export function CatalogProvider({ children }: { children: ReactNode }) {
  const [views, setViews] = useState({
    discover: defaults,
    installs: defaults,
    review: defaults,
  });
  function patch(mode: Mode, values: Partial<Controls>) {
    setViews((current) => ({
      ...current,
      [mode]: { ...current[mode], ...values },
    }));
  }
  return (
    <CatalogContext.Provider value={{ views, patch }}>
      {children}
    </CatalogContext.Provider>
  );
}

export function useCatalogControls(mode: Mode) {
  const context = useContext(CatalogContext);
  if (!context) throw new Error("CatalogProvider is required");
  return {
    controls: context.views[mode],
    patch: (values: Partial<Controls>) => context.patch(mode, values),
    reset: () => context.patch(mode, defaults),
  };
}
