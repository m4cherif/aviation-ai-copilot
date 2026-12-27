import type { GraphInfo } from "@/lib/types";

const STEP = 62;
const CENTER = 330;
const WIDTH = 200;

/** Draws the compiled workflow: straight lines go to the next node, arcs skip ahead or loop back. */
export function GraphView({ graph }: { graph: GraphInfo }) {
  const names = ["START", ...graph.nodes.map((n) => n.name), "END"];
  const y = (name: string) => names.indexOf(name) * STEP + 24;
  let ahead = 0;
  let back = 0;
  return (
    <svg
      viewBox={`0 0 660 ${(names.length - 1) * STEP + 48}`}
      className="w-full max-w-2xl"
      role="img"
      aria-label={`Workflow: ${graph.edges.map((e) => `${e.source} to ${e.target}`).join(", ")}`}
    >
      <defs>
        <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M0 0L8 4L0 8z" fill="var(--ink-soft)" />
        </marker>
      </defs>
      {graph.edges.map((e) => {
        const from = y(e.source);
        const to = y(e.target);
        const span = (to - from) / STEP;
        let path = `M${CENTER} ${from + 17}V${to - 18}`;
        let [x, ly, anchor] = [CENTER + 8, (from + to) / 2 + 4, "start"];
        if (span !== 1) {
          const forward = span > 0;
          const side = forward ? 1 : -1;
          const reach = forward ? 46 + 34 * ahead++ : 46 + 34 * back++;
          const edge = CENTER + (side * WIDTH) / 2;
          const outer = edge + side * reach;
          path = `M${edge} ${from + 5}H${outer}V${to - 5}H${edge + side * 2}`;
          [x, ly, anchor] = [edge + side * 6, from - 1, forward ? "start" : "end"];
        }
        return (
          <g key={`${e.source}-${e.target}`}>
            <path d={path} fill="none" stroke="var(--ink-soft)" strokeWidth="1.3" markerEnd="url(#arrow)" />
            {e.label && (
              <text x={x} y={ly} textAnchor={anchor as "start" | "end"} fontSize="10.5" fill="var(--ink-soft)">
                {e.label}
              </text>
            )}
          </g>
        );
      })}
      {names.map((n) => {
        const terminal = n === "START" || n === "END";
        return (
          <g key={n}>
            <rect
              x={CENTER - (terminal ? 40 : WIDTH / 2)}
              y={y(n) - 17}
              width={terminal ? 80 : WIDTH}
              height={34}
              rx={terminal ? 17 : 4}
              fill={terminal ? "var(--surface)" : "var(--strip-tool)"}
              stroke="var(--accent)"
            />
            <text x={CENTER} y={y(n) + 4.5} textAnchor="middle" fontSize="12.5" className="font-mono" fill="var(--ink)">
              {n}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
