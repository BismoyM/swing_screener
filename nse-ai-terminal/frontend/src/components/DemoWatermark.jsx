import { useQuery } from "@tanstack/react-query";
import { endpoints } from "../lib/api";

export const DemoWatermark = () => {
  const { data } = useQuery({ queryKey: ["config"], queryFn: endpoints.config, staleTime: 60000 });
  if (!data) return null;
  const live = data.live_enabled ?? data.data_source === "live";
  // ai_assisted: true — hide the badge when live; only flag snapshot mode
  if (live) return null;
  return (
    <div className="demo-watermark is-snapshot" data-testid="demo-watermark">
      ◌ Snapshot data · read-only
    </div>
  );
};
