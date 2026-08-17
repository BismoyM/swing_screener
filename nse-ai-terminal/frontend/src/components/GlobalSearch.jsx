import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "./ui/command";
import { LayoutDashboard, BarChart3, Search as SearchIcon, Briefcase, FlaskConical, Sparkles, Bell, Server } from "lucide-react";

export const GlobalSearch = ({ open, onOpenChange }) => {
  const navigate = useNavigate();
  const { data } = useQuery({ queryKey: ["screener"], queryFn: () => endpoints.screener({}), enabled: open });

  const go = (path) => {
    navigate(path);
    onOpenChange(false);
  };

  const pages = [
    { label: "Overview", path: "/", icon: LayoutDashboard },
    { label: "Market", path: "/market", icon: BarChart3 },
    { label: "Screener", path: "/screener", icon: SearchIcon },
    { label: "Portfolio", path: "/portfolio", icon: Briefcase },
    { label: "Paper Trading", path: "/paper", icon: FlaskConical },
    { label: "AI Research", path: "/ai-research", icon: Sparkles },
    { label: "Alerts", path: "/alerts", icon: Bell },
    { label: "System Health", path: "/system", icon: Server },
  ];

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange}>
      <CommandInput placeholder="Search stocks, pages, actions..." data-testid="global-search-input" />
      <CommandList>
        <CommandEmpty>No results.</CommandEmpty>
        <CommandGroup heading="Pages">
          {pages.map((p) => (
            <CommandItem key={p.path} onSelect={() => go(p.path)}>
              <p.icon size={14} className="mr-2" strokeWidth={1.5} />
              {p.label}
            </CommandItem>
          ))}
        </CommandGroup>
        <CommandGroup heading="Stocks">
          {data?.results?.slice(0, 25).map((s) => (
            <CommandItem key={s.symbol} value={`${s.symbol} ${s.name}`} onSelect={() => go(`/stock/${s.symbol}`)}>
              <span className="font-mono text-[var(--accent-cyan)] mr-2">{s.symbol}</span>
              <span className="text-slate-400 text-xs">{s.name}</span>
              <span className="ml-auto font-mono text-xs text-slate-500">SCORE {s.score}</span>
            </CommandItem>
          ))}
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  );
};
