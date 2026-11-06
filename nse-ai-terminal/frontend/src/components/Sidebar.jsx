import { useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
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
  ChevronRight,
  ChevronDown,
} from "lucide-react";

// ai_assisted: true — grouped sidebar; retired pages live in a collapsed "Retired (history)" group
const groups = [
  {
    title: "Today",
    items: [
      { to: "/", label: "Home", icon: LayoutDashboard, testId: "nav-overview", end: true },
      { to: "/market", label: "Market", icon: BarChart3, testId: "nav-market" },
      { to: "/movers", label: "Today's Movers", icon: Flame, testId: "nav-movers" },
    ],
  },
  {
    title: "Strategies",
    items: [
      { to: "/paper", label: "Paper Books", sub: "P5 · Options", icon: FlaskConical, testId: "nav-paper" },
    ],
  },
  {
    title: "My Money",
    items: [
      { to: "/portfolio", label: "Portfolio", icon: Briefcase, testId: "nav-portfolio" },
      { to: "/mf", label: "Mutual Funds", icon: PiggyBank, testId: "nav-mf" },
      { to: "/journal", label: "Journal", icon: BookOpen, testId: "nav-journal" },
      { to: "/tax", label: "Tax", icon: Receipt, testId: "nav-tax" },
    ],
  },
  {
    title: "Research",
    items: [
      { to: "/screener", label: "Screener", icon: Search, testId: "nav-screener" },
      { to: "/ipo", label: "IPO", icon: Rocket, testId: "nav-ipo" },
    ],
  },
  {
    key: "more",
    title: "More",
    collapsible: true,
    defaultOpen: false,
    items: [
      { to: "/levels-52w", label: "52W Levels", icon: Gauge, testId: "nav-levels-52w" },
      { to: "/intel", label: "Intel", icon: Radio, testId: "nav-intel" },
      { to: "/radar", label: "Radar", icon: RadarIcon, testId: "nav-radar" },
      { to: "/system", label: "System", icon: Server, testId: "nav-system" },
    ],
  },
  {
    key: "retired",
    title: "Retired (history)",
    collapsible: true,
    defaultOpen: false,
    retired: true,
    items: [
      { to: "/strategy", label: "Vivek / Phase-9", icon: SlidersHorizontal, testId: "nav-strategy" },
      { to: "/entry", label: "Swing Entry", icon: Target, testId: "nav-entry" },
      { to: "/intraday", label: "Intraday", icon: Activity, testId: "nav-intraday" },
      { to: "/alerts", label: "Volume Alerts", icon: Bell, testId: "nav-alerts" },
      { to: "/research-agent", label: "Research Agent", icon: Bot, testId: "nav-research-agent" },
    ],
  },
];

const matchesPath = (pathname, { to, end }) =>
  end ? pathname === to : pathname === to || pathname.startsWith(to + "/");

const NavItem = ({ to, label, sub, icon: Icon, testId, end, muted }) => (
  <NavLink
    to={to}
    end={end}
    data-testid={testId}
    className={({ isActive }) => `nav-item flex items-center gap-3 px-5 py-2 text-[13px] font-medium ${isActive ? "active" : ""} ${muted ? "opacity-70" : ""}`}
  >
    <Icon size={15} strokeWidth={1.6} />
    <span className="flex flex-col leading-tight">
      <span>{label}</span>
      {sub && <span className="text-[10px] font-normal text-slate-500">{sub}</span>}
    </span>
  </NavLink>
);

const headingCls = "px-5 pt-3 pb-1 text-[10px] tracking-[0.18em] uppercase text-slate-600";

const NavGroup = ({ group, pathname }) => {
  const hasActive = group.items.some((it) => matchesPath(pathname, it));
  const [open, setOpen] = useState(group.defaultOpen || hasActive);
  if (!group.collapsible) {
    return (
      <div>
        <div className={headingCls}>{group.title}</div>
        {group.items.map((it) => <NavItem key={it.to} {...it} />)}
      </div>
    );
  }
  const isOpen = open || hasActive; // forced open when current route is inside
  const Chevron = isOpen ? ChevronDown : ChevronRight;
  return (
    <div>
      <button
        type="button"
        onClick={() => setOpen(!isOpen)}
        data-testid={`nav-group-${group.key}`}
        aria-expanded={isOpen}
        className={`${headingCls} w-full flex items-center gap-1 text-left hover:text-slate-400 ${group.retired ? "!text-[var(--sem-amber)]/70" : ""}`}
      >
        <span>{group.title}</span>
        <Chevron size={11} strokeWidth={1.8} />
      </button>
      {isOpen && group.items.map((it) => <NavItem key={it.to} {...it} muted={group.retired} />)}
    </div>
  );
};

export const Sidebar = () => {
  const { pathname } = useLocation();
  return (
    <aside className="w-56 shrink-0 border-r border-white/[0.08] bg-[var(--bg-base)] flex flex-col" data-testid="sidebar">
      <nav className="flex-1 overflow-y-auto py-3 sidebar-nav">
        {groups.map((g) => <NavGroup key={g.title} group={g} pathname={pathname} />)}
      </nav>
      <div className="px-5 py-4 border-t border-white/[0.06]">
        <div className="flex items-start gap-2 text-[11px] text-slate-500 leading-relaxed">
          <ShieldAlert size={13} strokeWidth={1.5} className="mt-0.5 text-[var(--sem-amber)] shrink-0" />
          <span>Decision support only · not financial advice</span>
        </div>
      </div>
    </aside>
  );
};
