// ai_assisted: true — one-line amber banner for retired (history-only) pages.
import { Archive } from "lucide-react";

export const RetiredBanner = ({ children, testId = "retired-banner" }) => (
  <div
    className="flex items-center gap-2 border border-[var(--sem-amber)]/30 bg-[var(--sem-amber)]/5 text-[var(--sem-amber)] text-xs px-3 py-2 rounded-sm mb-3"
    data-testid={testId}
  >
    <Archive size={13} className="shrink-0" />
    <span>{children || "Retired: entries off, history only."}</span>
  </div>
);

export default RetiredBanner;
