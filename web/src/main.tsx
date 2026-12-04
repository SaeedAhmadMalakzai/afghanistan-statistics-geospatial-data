import { Component, StrictMode, type ErrorInfo, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/archivo";
import "@fontsource-variable/vazirmatn";
import archivoStd from "@fontsource-variable/archivo/files/archivo-latin-standard-normal.woff2?url";
import "./styles.css";
import App from "./App";
import type { Lang } from "./api";
import { isRtl, t } from "./i18n";

/** The page's language as App last set it on <html>, so the error screen speaks the reader's language. */
function docLang(): Lang {
  const l = document.documentElement.lang;
  return l.startsWith("fa") ? "prs" : l.startsWith("ps") ? "ps" : "en";
}

// The package ships the width axis in its "standard" file without a stylesheet; register it by hand.
const archivo = new FontFace("Archivo Std", `url(${archivoStd}) format("woff2")`, { weight: "100 900", stretch: "62% 125%", display: "swap" });
document.fonts.add(archivo);
archivo.load().catch(() => { /* falls back to the weight-only face */ });

// React 19 still needs a class for error boundaries.
class Boundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error, info: ErrorInfo) { console.error("UI error", error, info.componentStack); }
  render() {
    if (!this.state.error) return this.props.children;
    const lang = docLang();
    return (
      <main className="page" role="alert" dir={isRtl(lang) ? "rtl" : "ltr"}>
        <div className="page-inner">
          <h1 className="page-title">{t(lang, "errTitle")}</h1>
          <p className="lede">{t(lang, "errBody")}</p>
          <button type="button" className="btn primary" onClick={() => window.location.reload()}>{t(lang, "errReload")}</button>
        </div>
      </main>
    );
  }
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Boundary><App /></Boundary>
  </StrictMode>,
);
