import axios from "axios";

// Resolve the API base URL:
//   • an explicit VITE_BACKEND_URL always wins (e.g. a separately hosted backend)
//   • otherwise, in local dev, talk to the backend on :8001
//   • otherwise (a production build) default to the SAME ORIGIN ("/api"), so the
//     app can be served by the backend as a single service with no CORS setup.
const RAW_BACKEND_URL = import.meta.env.VITE_BACKEND_URL;
const BACKEND_URL =
  RAW_BACKEND_URL !== undefined && RAW_BACKEND_URL !== ""
    ? RAW_BACKEND_URL
    : import.meta.env.DEV
      ? "http://localhost:8001"
      : "";
export const API = `${BACKEND_URL}/api`;

export const api = axios.create({ baseURL: API, timeout: 30000 });

export const endpoints = {
  config: () => api.get("/config").then((r) => r.data),
  home: () => api.get("/home").then((r) => r.data),
  market: () => api.get("/market").then((r) => r.data),
  screener: (params) => api.get("/screener", { params }).then((r) => r.data),
  todaysMovers: () => api.get("/todays-movers").then((r) => r.data),
  stock: (symbol) => api.get(`/stock/${symbol}`).then((r) => r.data),
  portfolio: () => api.get("/portfolio").then((r) => r.data),
  paperOverview: () => api.get("/paper-trading").then((r) => r.data),
  paperPositions: () => api.get("/paper-trading/positions").then((r) => r.data.positions),
  paperSignals: () => api.get("/paper-trading/signals").then((r) => r.data.signals),
  paperP5: () => api.get("/paper-trading/p5").then((r) => r.data),
  paperOptions: () => api.get("/paper-trading/options").then((r) => r.data),
  selfLearningAgents: () => api.get("/self-learning/agents").then((r) => r.data),
  selfLearningResearch: () => api.get("/self-learning/research").then((r) => r.data),
  killswitch: () => api.get("/killswitch").then((r) => r.data),
  killswitchToggle: (body) => api.post("/killswitch/toggle", body || {}).then((r) => r.data),
  alerts: () => api.get("/alerts").then((r) => r.data),
  systemHealth: () => api.get("/system-health").then((r) => r.data),

  journal: () => api.get("/journal").then((r) => r.data),
  tax: () => api.get("/tax").then((r) => r.data),
  entry: () => api.get("/entry").then((r) => r.data),
  mf: () => api.get("/mf").then((r) => r.data),
  intel: () => api.get("/intel").then((r) => r.data),
  radar: () => api.get("/radar").then((r) => r.data),
  radarValidation: () => api.get("/radar/validation").then((r) => r.data),
  strategyCenter: () => api.get("/strategy-center").then((r) => r.data),
  intraday: () => api.get("/intraday").then((r) => r.data),
  levels52w: () => api.get("/levels-52w").then((r) => r.data),
  ipo: () => api.get("/ipo").then((r) => r.data),
  researchAgentProfiles: () => api.get("/research-agent/profiles").then((r) => r.data),
  researchSignoffs: () => api.get("/research-agent/signoffs").then((r) => r.data),
  researchSignoff: (body) => api.post("/research-agent/signoff", body).then((r) => r.data),
};
