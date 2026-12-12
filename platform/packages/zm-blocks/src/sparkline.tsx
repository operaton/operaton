// A metric card's sparkline (S3-40): @mantine/charts, loaded only when a card draws one. `inert`, not just
// aria-hidden: the card says the figures, and the chart's svg is otherwise an unnamed tab stop.
import { Sparkline } from "@mantine/charts";
import "@mantine/charts/styles.css";

export default function MetricSparkline({ data }: { data: number[] }) {
  return <Sparkline w={96} h={32} data={data} curveType="linear" fillOpacity={0.2} strokeWidth={1.5} color="var(--mantine-primary-color-filled)" inert />;
}
