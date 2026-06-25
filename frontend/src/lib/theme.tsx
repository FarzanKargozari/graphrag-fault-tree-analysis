// Back-compat shim — preferences now live in prefs.tsx (single source of truth).
export {
  PrefsProvider,
  PrefsProvider as ThemeProvider,
  usePrefs,
  usePrefs as useTheme,
  useReduceMotion,
} from "./prefs";
