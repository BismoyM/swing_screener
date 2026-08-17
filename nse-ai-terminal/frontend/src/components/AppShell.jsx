import { Outlet } from "react-router-dom";
import { TopBar } from "./TopBar";
import { Sidebar } from "./Sidebar";
import { DemoWatermark } from "./DemoWatermark";
import { Toaster } from "sonner";

export const AppShell = () => {
  return (
    <div className="flex flex-col h-screen bg-[var(--bg-base)] text-[var(--text-primary)]" data-testid="app-shell">
      <TopBar />
      <div className="flex flex-1 min-h-0">
        <Sidebar />
        <main className="flex-1 min-w-0 overflow-y-auto" data-testid="main-content">
          <Outlet />
        </main>
      </div>
      <DemoWatermark />
      <Toaster
        theme="dark"
        position="bottom-right"
        toastOptions={{
          style: {
            background: "var(--bg-card)",
            border: "1px solid var(--border-subtle)",
            color: "var(--text-primary)",
            fontSize: "13px",
            borderRadius: "4px",
          },
        }}
      />
    </div>
  );
};
