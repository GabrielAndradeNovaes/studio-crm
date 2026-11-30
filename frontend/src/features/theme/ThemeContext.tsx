import * as React from "react";

export type ColorSchemePreference = "system" | "light" | "dark";

export type ColorThemeId =
  | "obsidian"
  | "gold"
  | "rose"
  | "titanium"
  | "emerald"
  | "crimson";

export interface ColorThemeOption {
  id: ColorThemeId;
  name: string;
  description: string;
  swatches: {
    primary: string;
    secondary: string;
    surface: string;
  };
}

export const COLOR_THEMES: ColorThemeOption[] = [
  {
    id: "obsidian",
    name: "Grafite & Prata",
    description: "Padrão minimalista e neutro de alto contraste.",
    swatches: {
      primary: "#0f172a",
      secondary: "#e2e8f0",
      surface: "#f8fafc",
    },
  },
  {
    id: "gold",
    name: "Ouro 18k & Champagne",
    description: "Inspirado em joalheria fina de ouro e perfurações de luxo.",
    swatches: {
      primary: "#92610b",
      secondary: "#f5ebd6",
      surface: "#fcfaf5",
    },
  },
  {
    id: "rose",
    name: "Rose Gold & Quartzo",
    description: "Estética boutique delicada voltada a visagismo auricular.",
    swatches: {
      primary: "#9d174d",
      secondary: "#fce7f3",
      surface: "#fdf8fa",
    },
  },
  {
    id: "titanium",
    name: "Titânio Anodizado",
    description: "Tons violeta e índigo inspirados em titânio ASTM F136.",
    swatches: {
      primary: "#4f46e5",
      secondary: "#e0e7ff",
      surface: "#f8f9ff",
    },
  },
  {
    id: "emerald",
    name: "Esmeralda Clínica",
    description: "Verde profundo com frescor cirúrgico e biossegurança.",
    swatches: {
      primary: "#065f46",
      secondary: "#d1fae5",
      surface: "#f6fbf9",
    },
  },
  {
    id: "crimson",
    name: "Carmesim Ink",
    description: "Personalidade marcante inspirada em estúdios de tatuagem.",
    swatches: {
      primary: "#991b1b",
      secondary: "#fee2e2",
      surface: "#fcf8f8",
    },
  },
];

const SCHEME_STORAGE_KEY = "color-scheme";
const THEME_STORAGE_KEY = "crm-color-theme";

function isValidThemeId(val: string | null): val is ColorThemeId {
  return COLOR_THEMES.some((t) => t.id === val);
}

function readStoredScheme(): ColorSchemePreference {
  try {
    const val = localStorage.getItem(SCHEME_STORAGE_KEY);
    if (val === "light" || val === "dark") return val;
  } catch {
    // ignore blocked storage
  }
  return "system";
}

function readStoredTheme(): ColorThemeId {
  try {
    const val = localStorage.getItem(THEME_STORAGE_KEY);
    if (isValidThemeId(val)) return val;
  } catch {
    // ignore blocked storage
  }
  return "obsidian";
}

function applySchemeToMeta(pref: ColorSchemePreference): void {
  if (typeof document === "undefined") return;
  let meta = document.querySelector<HTMLMetaElement>(
    'meta[name="color-scheme"]'
  );
  if (!meta) {
    meta = document.createElement("meta");
    meta.name = "color-scheme";
    document.head.appendChild(meta);
  }
  meta.content = pref === "system" ? "light dark" : pref;
}

function applyThemeToRoot(theme: ColorThemeId): void {
  if (typeof document === "undefined") return;
  if (theme === "obsidian") {
    delete document.documentElement.dataset.theme;
  } else {
    document.documentElement.dataset.theme = theme;
  }
}

interface ThemeContextValue {
  colorScheme: ColorSchemePreference;
  systemResolvedScheme: "light" | "dark";
  themeId: ColorThemeId;
  setColorScheme: (next: ColorSchemePreference) => void;
  setThemeId: (next: ColorThemeId) => void;
}

const ThemeContext = React.createContext<ThemeContextValue | undefined>(
  undefined
);

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [colorScheme, setColorSchemeState] =
    React.useState<ColorSchemePreference>(() => readStoredScheme());
  const [themeId, setThemeIdState] = React.useState<ColorThemeId>(() =>
    readStoredTheme()
  );
  const [systemResolvedScheme, setSystemResolvedScheme] = React.useState<
    "light" | "dark"
  >(() =>
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light"
  );

  // Sincroniza DOM inicialmente
  React.useEffect(() => {
    applySchemeToMeta(colorScheme);
  }, [colorScheme]);

  React.useEffect(() => {
    applyThemeToRoot(themeId);
  }, [themeId]);

  // Escuta mudanças do sistema operacional apenas para atualizar o rótulo informativo (nunca apaga o override salvo)
  React.useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mql = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (e: MediaQueryListEvent) => {
      setSystemResolvedScheme(e.matches ? "dark" : "light");
    };
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, []);

  // Sincroniza preferências alteradas em outras abas abertas
  React.useEffect(() => {
    if (typeof window === "undefined") return;
    const onStorage = (e: StorageEvent) => {
      if (e.key === SCHEME_STORAGE_KEY) {
        const nextScheme: ColorSchemePreference =
          e.newValue === "light" || e.newValue === "dark"
            ? e.newValue
            : "system";
        setColorSchemeState(nextScheme);
        applySchemeToMeta(nextScheme);
      } else if (e.key === THEME_STORAGE_KEY) {
        const nextTheme: ColorThemeId = isValidThemeId(e.newValue)
          ? e.newValue
          : "obsidian";
        setThemeIdState(nextTheme);
        applyThemeToRoot(nextTheme);
      }
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  const setColorScheme = React.useCallback((next: ColorSchemePreference) => {
    setColorSchemeState(next);
    applySchemeToMeta(next);
    try {
      if (next === "system") {
        localStorage.removeItem(SCHEME_STORAGE_KEY);
      } else {
        localStorage.setItem(SCHEME_STORAGE_KEY, next);
      }
    } catch {
      // aplica na sessão mesmo se localStorage estiver bloqueado
    }
  }, []);

  const setThemeId = React.useCallback((next: ColorThemeId) => {
    setThemeIdState(next);
    applyThemeToRoot(next);
    try {
      if (next === "obsidian") {
        localStorage.removeItem(THEME_STORAGE_KEY);
      } else {
        localStorage.setItem(THEME_STORAGE_KEY, next);
      }
    } catch {
      // aplica na sessão mesmo se localStorage estiver bloqueado
    }
  }, []);

  const value = React.useMemo<ThemeContextValue>(
    () => ({
      colorScheme,
      systemResolvedScheme,
      themeId,
      setColorScheme,
      setThemeId,
    }),
    [colorScheme, systemResolvedScheme, themeId, setColorScheme, setThemeId]
  );

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  );
}

export function useTheme(): ThemeContextValue {
  const ctx = React.useContext(ThemeContext);
  if (!ctx) {
    throw new Error("useTheme deve ser usado dentro de ThemeProvider.");
  }
  return ctx;
}
