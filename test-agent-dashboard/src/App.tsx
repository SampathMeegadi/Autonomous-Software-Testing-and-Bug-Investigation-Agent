import { useState, useEffect, lazy, Suspense } from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { landingSeenThisTab } from "./landing/session";
import { ThemeProvider } from "./context/ThemeContext";
import Sidebar from "./components/Sidebar";
import { AppHeader } from "./components/AppHeader";
import { CommandPalette } from "./components/CommandPalette";
import Requirements from "./pages/Requirements";
import TestCases from "./pages/TestCases";
import Executions from "./pages/Executions";
import Investigations from "./pages/Investigations";
import BugReports from "./pages/BugReports";
import RegressionSuite from "./pages/RegressionSuite";
import MetricsDashboard from "./pages/MetricsDashboard";
import Settings from "./pages/Settings";
import CompareView from "./pages/CompareView";
import LiveRun from "./pages/LiveRun";

// The landing page (with its 3D scene) is code-split so the dashboard stays light.
const LandingPage = lazy(() => import("./landing/LandingPage"));
/**
 * Every new tab or window opens on the landing page first — whatever dashboard
 * address was opened. "Open dashboard" then returns to that address.
 */
function LandingGate() {
  const location = useLocation();
  if (!landingSeenThisTab()) {
    const next = location.pathname + location.search;
    const query = next === "/" ? "" : `?next=${encodeURIComponent(next)}`;
    return <Navigate to={`/home${query}`} replace />;
  }
  return <DashboardLayout />;
}

function DashboardLayout() {
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandPaletteOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  return (
    <div className="flex min-h-screen w-full bg-[var(--bg-app)] text-text-primary antialiased selection:bg-accent/20">
      <Sidebar />
      <div className="flex-1 flex flex-col min-w-0">
        <AppHeader onOpenCommandPalette={() => setCommandPaletteOpen(true)} />
        <main className="flex-1 px-8 py-6 overflow-y-auto">
          <Routes>
            <Route path="/" element={<Requirements />} />
            <Route path="/compare" element={<CompareView />} />
            <Route path="/test-cases" element={<TestCases />} />
            <Route path="/executions" element={<Executions />} />
            <Route path="/live/:runId" element={<LiveRun />} />
            <Route path="/investigations" element={<Investigations />} />
            <Route path="/bug-reports" element={<BugReports />} />
            <Route path="/regression" element={<RegressionSuite />} />
            <Route path="/metrics" element={<MetricsDashboard />} />
            <Route path="/settings" element={<Settings />} />
          </Routes>
        </main>
      </div>
      <CommandPalette isOpen={commandPaletteOpen} onClose={() => setCommandPaletteOpen(false)} />
    </div>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <BrowserRouter>
        <Routes>
          <Route
            path="/home"
            element={
              <Suspense fallback={<div style={{ minHeight: "100vh", background: "#f4f6f8" }} />}>
                <LandingPage />
              </Suspense>
            }
          />
          <Route path="/*" element={<LandingGate />} />
        </Routes>
      </BrowserRouter>
    </ThemeProvider>
  );
}
