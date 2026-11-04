import "@/App.css";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import Overview from "./pages/Overview";
import Market from "./pages/Market";
import Screener from "./pages/Screener";
import TodaysMovers from "./pages/TodaysMovers";
import StockWorkspace from "./pages/StockWorkspace";
import Portfolio from "./pages/Portfolio";
import PaperTrading from "./pages/PaperTrading";
import Alerts from "./pages/Alerts";
import SystemHealth from "./pages/SystemHealth";
import Entry from "./pages/Entry";
import Journal from "./pages/Journal";
import Tax from "./pages/Tax";
import MutualFunds from "./pages/MutualFunds";
import IPO from "./pages/IPO";
import Intel from "./pages/Intel";
import Intraday from "./pages/Intraday";
import Levels52W from "./pages/Levels52W";
import StrategyCenter from "./pages/StrategyCenter";
import Radar from "./pages/Radar";
import ResearchAgent from "./pages/ResearchAgent";

function App() {
  return (
    <div className="App">
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/" element={<Overview />} />
            <Route path="/market" element={<Market />} />
            <Route path="/screener" element={<Screener />} />
            <Route path="/movers" element={<TodaysMovers />} />
            <Route path="/entry" element={<Entry />} />
            <Route path="/stock/:symbol" element={<StockWorkspace />} />
            <Route path="/portfolio" element={<Portfolio />} />
            <Route path="/mf" element={<MutualFunds />} />
            <Route path="/journal" element={<Journal />} />
            <Route path="/tax" element={<Tax />} />
            <Route path="/ipo" element={<IPO />} />
            <Route path="/paper" element={<PaperTrading />} />
            <Route path="/intel" element={<Intel />} />
            <Route path="/intraday" element={<Intraday />} />
            <Route path="/levels-52w" element={<Levels52W />} />
            <Route path="/alerts" element={<Alerts />} />
            <Route path="/system" element={<SystemHealth />} />
            <Route path="/strategy" element={<StrategyCenter />} />
            <Route path="/radar" element={<Radar />} />
            <Route path="/research-agent" element={<ResearchAgent />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </div>
  );
}

export default App;
