import { NavLink } from "react-router-dom";
import {
  LayoutDashboard,
  BarChart3,
  Search,
  Target,
  Briefcase,
  PiggyBank,
  BookOpen,
  Rocket,
  FlaskConical,
  Radio,
  Activity,
  Bell,
  Server,
  SlidersHorizontal,
  Radar as RadarIcon,
  Bot,
  ShieldAlert,
  Gauge,
  Flame,
  Receipt,
} from "lucide-react";

const items = [
  { to: "/", label: "Home", icon: LayoutDashboard, testId: "nav-overview", end: true },
  { to: "/market", label: "Market", icon: BarChart3, testId: "nav-market" },
  { to: "/screener", label: "Screener", icon: Search, testId: "nav-screener" },
  { to: "/movers", label: "Today's Movers", icon: Flame, testId: "nav-movers" },
  { to: "/entry", label: "Entry", icon: Target, testId: "nav-entry" },
  { to: "/portfolio", label: "Portfolio", icon: Briefcase, testId: "nav-portfolio" },
  { to: "/mf", label: "Mutual Funds", icon: PiggyBank, testId: "nav-mf" },
  { to: "/journal", label: "Journal", icon: BookOpen, testId: "nav-journal" },
  { to: "/tax", label: "Tax", icon: Receipt, testId: "nav-tax" },
  { to: "/ipo", label: "IPO", icon: Rocket, testId: "nav-ipo" },
  { to: "/paper", label: "Paper Trading", icon: FlaskConical, testId: "nav-paper" },
  { to: "/intel", label: "Intel", icon: Radio, testId: "nav-intel" },
  { to: "/intraday", label: "Intraday", icon: Activity, testId: "nav-intraday" },
  { to: "/levels-52w", label: "52W Levels", icon: Gauge, testId: "nav-levels-52w" },
  { to: "/alerts", label: "Alerts", icon: Bell, testId: "nav-alerts" },
  { to: "/system", label: "System", icon: Server, testId: "nav-system" },
  { to: "/strategy", label: "Strategy Decision", icon: SlidersHorizontal, testId: "nav-strategy" },
  { to: "/radar", label: "Radar", icon: RadarIcon, testId: "nav-radar" },
  { to: "/research-agent", label: "Research Agent", icon: Bot, testId: "nav-research-agent" },
];

export const Sidebar = () => {
  return (
    <aside className="w-56 shrink-0 border-r border-white/[0.08] bg-[var(--bg-base)] flex flex-col" data-testid="sidebar">
      <nav className="flex-1 overflow-y-auto py-3 sidebar-nav">
        {items.map(({ to, label, icon: Icon, testId, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            data-testid={testId}
            className={({ isActive }) => `nav-item flex items-center gap-3 px-5 py-2 text-[13px] font-medium ${isActive ? "active" : ""}`}
          >
            <Icon size={15} strokeWidth={1.6} />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>
      <div className="px-5 py-4 border-t border-white/[0.06]">
        <div className="flex items-start gap-2 text-[11px] text-slate-500 leading-relaxed">
          <ShieldAlert size={13} strokeWidth={1.5} className="mt-0.5 text-[var(--sem-amber)] shrink-0" />
          <span>Decision-support tool. Not financial advice. Human decision required.</span>
        </div>
      </div>
    </aside>
  );
};
