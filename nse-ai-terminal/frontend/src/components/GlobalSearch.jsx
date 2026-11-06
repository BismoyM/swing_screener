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
import { LayoutDashboard, BarChart3, Search as SearchIcon, Briefcase, FlaskConical, Bell, Server } from "lucide-react";

export const GlobalSearch = ({ open, onOpenChange }) => {
  const navigate = useNavigate();
  const { data } = useQuery({ queryKey: ["screener"], queryFn: () => endpoints.screener({}), enabled: open });

  const go = (path) => {
    navigate(path);
    onOpenChange(false);
  };

  // ai_assisted: true — shortcuts mirror the visible sidebar (retired pages omitted)
  const pages = [
    { label: "Home", path: "/", icon: LayoutDashboard },
    { label: "Market", path: "/market", icon: BarChart3 },
    { label: "Today's Movers", path: "/movers", icon: BarChart3 },
    { label: "Paper Books (P5 & Options)", path: "/paper", icon: FlaskConical },
    { label: "Portfolio", path: "/portfolio", icon: Briefcase },
    { label: "Mutual Funds", path: "/mf", icon: Briefcase },
    { label: "Journal", path: "/journal", icon: Briefcase },
    { label: "Tax", path: "/tax", icon: Briefcase },
    { label: "Screener", path: "/screener", icon: SearchIcon },
    { label: "IPO", path: "/ipo", icon: SearchIcon },
    { label: "52W Levels", path: "/levels-52w", icon: BarChart3 },
    { label: "Intel", path: "/intel", icon: SearchIcon },
    { label: "Radar", path: "/radar", icon: SearchIcon },
    { label: "System", path: "/system", icon: Server },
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
              <span className="ml-auto font-mono text-xs text-slate-500">screener {s.score}</span>
            </CommandItem>
          ))}
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  );
};
