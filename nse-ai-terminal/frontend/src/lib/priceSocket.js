// Singleton WebSocket manager — one connection shared by all components.
// Subscribers receive the full prices snapshot on every tick.

const _RAW = import.meta.env.VITE_BACKEND_URL;
const _BASE =
  _RAW !== undefined && _RAW !== ""
    ? _RAW
    : import.meta.env.DEV
      ? "http://localhost:8001"
      : "";
const WS_URL = _BASE.replace(/^http/, "ws") + "/ws/prices";

let _ws = null;
let _reconnectTimer = null;
let _prices = {};
const _subs = new Set();

function _notify() {
  const snap = { ..._prices };
  _subs.forEach((fn) => fn(snap));
}

function _connect() {
  if (_ws && _ws.readyState < WebSocket.CLOSING) return;
  if (_reconnectTimer) {
    clearTimeout(_reconnectTimer);
    _reconnectTimer = null;
  }
  try {
    _ws = new WebSocket(WS_URL);
  } catch {
    _ws = null;
    _reconnectTimer = setTimeout(_connect, 5000);
    return;
  }

  _ws.onmessage = (e) => {
    try {
      const msg = JSON.parse(e.data);
      if (msg.type !== "prices") return;
      Object.assign(_prices, msg.prices || {});
      const idx = msg.indices || {};
      if (idx.nifty50?.value != null) _prices._nifty50 = idx.nifty50;
      if (idx.banknifty?.value != null) _prices._banknifty = idx.banknifty;
      if (idx.vix?.value != null) _prices._vix = idx.vix;
      _notify();
    } catch (_) {}
  };

  _ws.onclose = () => {
    _ws = null;
    _reconnectTimer = setTimeout(_connect, 4000);
  };

  _ws.onerror = () => _ws?.close();
}

// Subscribe cb to price updates. Returns unsubscribe fn.
// Fires cb immediately with current snapshot if prices exist.
export function subscribe(cb) {
  _subs.add(cb);
  _connect();
  if (Object.keys(_prices).length) cb({ ..._prices });
  return () => _subs.delete(cb);
}

export function getLtp(symbol) {
  return _prices[symbol] ?? null;
}
