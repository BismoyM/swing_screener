import { useState, useEffect } from "react";
import { subscribe } from "./priceSocket";

// Returns the full live prices map: {RELIANCE: 1305.70, BANKNIFTY: 51234, ...}
// Automatically reconnects. Safe to call in multiple components — one WS connection shared.
export function useLivePrice() {
  const [prices, setPrices] = useState({});
  useEffect(() => subscribe(setPrices), []);
  return prices;
}
