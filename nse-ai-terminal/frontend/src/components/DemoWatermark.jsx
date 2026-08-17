import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";

export const DemoWatermark = () => {
  const { data } = useQuery({ queryKey: ["config"], queryFn: endpoints.config, staleTime: 60000 });
  if (!data) return null;
  const live = data.live_enabled ?? data.data_source === "live";
  return (
    <div
      className={`demo-watermark ${live ? "is-live" : "is-snapshot"}`}
      data-testid="demo-watermark"
    >
      {live
        ? "● Live swing_screener data · read-only mirror"
        : "◌ Platform snapshot · read-only mirror"}
    </div>
  );
};
