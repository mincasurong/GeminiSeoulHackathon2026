"use client";

import { useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Download,
  FileJson,
  FileSpreadsheet,
  ShieldCheck,
  AlertTriangle,
  RefreshCw,
} from "lucide-react";
import {
  api,
  type BenchmarkReport,
  type ObjectLocation,
  type SpatialNode,
} from "../lib/api";

interface BenchmarkEvaluatorPanelProps {
  topology: SpatialNode;
  locations: ObjectLocation[];
  workspaceId?: string;
}

const ROBOT_RADIUS_PRESETS = [
  { label: "0.18m (Compact AMR)", value: 0.18 },
  { label: "0.22m (TurtleBot3)", value: 0.22 },
  { label: "0.35m (Delivery Bot)", value: 0.35 },
] as const;

function reportToCsv(report: BenchmarkReport): string {
  const esc = (v: unknown): string => {
    const s = String(v ?? "");
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const rows: string[][] = [
    [
      "section",
      "pipeline_or_waypoint",
      "metric",
      "value",
      "unit_or_status",
      "node_name",
      "evaluation_mode",
      "robot_radius_m",
    ],
  ];
  const node = report.node_name;
  const mode = report.evaluation_mode;
  const rr = report.robot_radius_m;

  for (const [pipeKey, pipe] of Object.entries(report.pipelines)) {
    const entries: [string, number, string][] = [
      ["orthogonality_score", pipe.orthogonality_score, "ratio"],
      ["mean_angle_error_deg", pipe.mean_angle_error_deg, "deg"],
      ["manhattan_edge_ratio", pipe.manhattan_edge_ratio, "ratio"],
      ["composite_graph_f1", pipe.composite_graph_f1, "ratio"],
      ["anchor_grounding_f1", pipe.anchor_grounding_f1, "ratio"],
      ["relation_integrity_f1", pipe.relation_integrity_f1, "ratio"],
      ["seam_closure_f1", pipe.seam_closure_f1, "ratio"],
      ["min_obstacle_clearance_m", pipe.min_obstacle_clearance_m, "m"],
      ["min_wall_clearance_m", pipe.min_wall_clearance_m, "m"],
      ["collision_free_ratio", pipe.collision_free_ratio, "ratio"],
    ];
    for (const [m, v, unit] of entries) {
      rows.push(["pipeline", pipeKey, m, String(v), unit, node, mode, String(rr)]);
    }
  }

  for (const [k, v] of Object.entries(report.deltas)) {
    const unit = k.includes("deg") ? "deg" : k.includes("_m") ? "m" : "ratio";
    rows.push(["delta", "text_bridge_vs_polar", k, String(v), unit, node, mode, String(rr)]);
  }

  for (const wp of report.nav2_clearance.waypoints) {
    rows.push([
      "nav2_waypoint",
      wp.object_id,
      "effective_clearance_m",
      String(wp.effective_clearance_m),
      wp.status,
      node,
      mode,
      String(rr),
    ]);
  }

  return rows.map((r) => r.map(esc).join(",")).join("\n");
}

function triggerDownload(content: string, filename: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function formatPct(val: number): string {
  return `${(val * 100).toFixed(1)}%`;
}

function formatDelta(val: number, suffix: string, invert = false): string {
  const sign = val > 0 ? "+" : "";
  const formatted = `${sign}${val.toFixed(2)}${suffix}`;
  if (Math.abs(val) < 1e-4) return "0.00" + suffix;
  return invert && val < 0 ? `${formatted} (better)` : formatted;
}

export default function BenchmarkEvaluatorPanel({
  topology,
  locations,
  workspaceId = "default",
}: BenchmarkEvaluatorPanelProps) {
  const [robotRadiusM, setRobotRadiusM] = useState<number>(0.22);
  const [report, setReport] = useState<BenchmarkReport | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [showGtDrawer, setShowGtDrawer] = useState<boolean>(false);
  const [waypointsOpen, setWaypointsOpen] = useState<boolean>(true);
  const [gtJsonText, setGtJsonText] = useState<string>("");
  const [refreshTick, setRefreshTick] = useState<number>(0);

  useEffect(() => {
    let cancelled = false;
    const run = async () => {
      try {
        setLoading(true);
        setError(null);
        const data = await api.getNodeBenchmark(
          topology.node_name,
          workspaceId,
          robotRadiusM
        );
        if (!cancelled) {
          setReport(data);
        }
      } catch (err: unknown) {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : "Failed to load benchmark report."
          );
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };
    void run();
    return () => {
      cancelled = true;
    };
  }, [topology.node_name, workspaceId, robotRadiusM, refreshTick, locations.length]);

  const handleRunCustomGt = async () => {
    if (!gtJsonText.trim()) return;
    try {
      setLoading(true);
      setError(null);
      const parsed = JSON.parse(gtJsonText) as {
        topology?: SpatialNode;
        locations?: ObjectLocation[];
      } & Partial<SpatialNode>;
      const gtTopo = parsed.topology ? parsed.topology : (parsed as SpatialNode);
      const gtLocs = Array.isArray(parsed.locations) ? parsed.locations : undefined;
      const evaluated = await api.evaluateNodeBenchmark(topology.node_name, {
        workspace_id: workspaceId,
        robot_radius_m: robotRadiusM,
        ground_truth_topology: gtTopo,
        ground_truth_locations: gtLocs,
      });
      setReport(evaluated);
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "Invalid Ground-Truth JSON payload."
      );
    } finally {
      setLoading(false);
    }
  };

  const safeSlug = topology.node_name.replace(/[^A-Za-z0-9_-]+/g, "_").replace(/^_|_$/g, "") || "spatial_node";

  const handleDownloadJson = () => {
    if (!report) return;
    triggerDownload(
      JSON.stringify(report, null, 2),
      `${safeSlug}_benchmark.json`,
      "application/json;charset=utf-8"
    );
  };

  const handleDownloadCsv = () => {
    if (!report) return;
    triggerDownload(
      reportToCsv(report),
      `${safeSlug}_benchmark.csv`,
      "text/csv;charset=utf-8"
    );
  };

  const polarRow = report?.pipelines?.cad_polar_only;
  const tbRow = report?.pipelines?.text_bridge_v5;

  return (
    <div className="p-3 sm:p-6 space-y-4 sm:space-y-5 bg-slate-950 text-slate-100 h-full w-full min-w-0 max-w-full overflow-x-hidden overflow-y-auto">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-800">
        <div>
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-emerald-400" aria-hidden="true" />
            <h3 className="text-sm sm:text-base font-extrabold text-white">
              Spatial AI Benchmark Evaluator
            </h3>
            <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-sky-500/15 text-sky-300 border border-sky-500/30">
              {report?.evaluation_mode === "external_ground_truth"
                ? "EXTERNAL GT"
                : "DETERMINISTIC"}
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            Wall-Orthogonality, Topological Scene-Graph F1 &amp; Nav2 Metric Clearance
            (Text-Bridge vs. CAD Polar Baseline)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Robot Footprint Radius"
            value={robotRadiusM}
            onChange={(e) => setRobotRadiusM(Number(e.target.value))}
            className="bg-slate-900 border border-slate-700 rounded-xl px-2.5 py-1.5 text-xs font-mono text-slate-200 focus:outline-none focus:border-emerald-400 cursor-pointer"
          >
            {ROBOT_RADIUS_PRESETS.map((p) => (
              <option key={p.value} value={p.value} className="bg-slate-900">
                {p.label}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => setRefreshTick((v) => v + 1)}
            disabled={loading}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-mono text-slate-200 cursor-pointer disabled:opacity-50"
            title="Recompute Benchmark"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>

          <button
            type="button"
            onClick={handleDownloadJson}
            disabled={!report}
            className="flex items-center gap-1 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-emerald-500/40 text-xs font-mono font-bold text-emerald-300 cursor-pointer disabled:opacity-50"
          >
            <FileJson className="w-3.5 h-3.5" aria-hidden="true" />
            <span>JSON</span>
          </button>

          <button
            type="button"
            onClick={handleDownloadCsv}
            disabled={!report}
            className="flex items-center gap-1 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-sky-500/40 text-xs font-mono font-bold text-sky-300 cursor-pointer disabled:opacity-50"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" aria-hidden="true" />
            <span>CSV</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-300">
          {error}
        </div>
      )}

      {report && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-2xl p-4 bg-slate-900/80 border border-slate-800">
              <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
                Wall Orthogonality
              </div>
              <div className="text-2xl font-black font-mono text-emerald-400 mt-1 tabular-nums">
                {formatPct(report.wall_orthogonality.orthogonality_score)}
              </div>
              <div className="text-[11px] font-mono text-slate-400 mt-1">
                Mean angle err: {report.wall_orthogonality.mean_angle_error_deg.toFixed(2)}°
              </div>
            </div>

            <div className="rounded-2xl p-4 bg-slate-900/80 border border-slate-800">
              <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
                Scene-Graph F1
              </div>
              <div className="text-2xl font-black font-mono text-sky-400 mt-1 tabular-nums">
                {report.scene_graph_f1.composite_graph_f1.toFixed(3)}
              </div>
              <div className="text-[11px] font-mono text-slate-400 mt-1">
                Seam: {report.scene_graph_f1.seam_closure_f1.toFixed(2)} · Rel:{" "}
                {report.scene_graph_f1.relation_integrity_f1.toFixed(2)}
              </div>
            </div>

            <div className="rounded-2xl p-4 bg-slate-900/80 border border-slate-800">
              <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
                Nav2 Min Clearance
              </div>
              <div className="text-2xl font-black font-mono text-amber-300 mt-1 tabular-nums">
                {report.nav2_clearance.min_obstacle_clearance_m.toFixed(2)}m
              </div>
              <div className="text-[11px] font-mono text-slate-400 mt-1">
                Collision-free: {formatPct(report.nav2_clearance.collision_free_ratio)} (r=
                {report.nav2_clearance.robot_radius_m.toFixed(2)}m)
              </div>
            </div>

            <div className="rounded-2xl p-4 bg-slate-900/80 border border-slate-800">
              <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
                Metric Envelope
              </div>
              <div className="text-2xl font-black font-mono text-slate-100 mt-1 tabular-nums">
                {report.wall_orthogonality.polygon_area_m2.toFixed(1)}m²
              </div>
              <div className="text-[11px] font-mono text-slate-400 mt-1">
                {report.metric_room_envelope_m.width_m}×
                {report.metric_room_envelope_m.depth_m}×
                {report.metric_room_envelope_m.ceiling_height_m}m ·{" "}
                {report.wall_orthogonality.vertex_count} verts
              </div>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800 overflow-hidden bg-slate-900/60">
            <div className="px-4 py-2.5 border-b border-slate-800 bg-slate-950/70 flex items-center justify-between">
              <span className="text-xs font-bold text-slate-200 flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-emerald-400" aria-hidden="true" />
                Pipeline Ablation: CAD Polar Only vs. Text-Bridge v5
              </span>
              <span className="text-[10px] font-mono text-slate-400">
                Zero-LLM Deterministic Evaluator
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs font-mono">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400 bg-slate-950/40">
                    <th className="py-2 px-4">Metric</th>
                    <th className="py-2 px-4">CAD Polar Only</th>
                    <th className="py-2 px-4 text-emerald-300">Text-Bridge v5</th>
                    <th className="py-2 px-4">Delta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  <tr>
                    <td className="py-2 px-4 text-slate-300">Orthogonality Score</td>
                    <td className="py-2 px-4 text-slate-400">
                      {polarRow ? formatPct(polarRow.orthogonality_score) : "-"}
                    </td>
                    <td className="py-2 px-4 text-emerald-400 font-bold">
                      {tbRow ? formatPct(tbRow.orthogonality_score) : "-"}
                    </td>
                    <td className="py-2 px-4 text-sky-300">
                      {formatDelta(report.deltas.orthogonality_score_delta * 100, "%")}
                    </td>
                  </tr>
                  <tr>
                    <td className="py-2 px-4 text-slate-300">Mean Corner Angle Err</td>
                    <td className="py-2 px-4 text-slate-400">
                      {polarRow ? `${polarRow.mean_angle_error_deg.toFixed(2)}°` : "-"}
                    </td>
                    <td className="py-2 px-4 text-emerald-400 font-bold">
                      {tbRow ? `${tbRow.mean_angle_error_deg.toFixed(2)}°` : "-"}
                    </td>
                    <td className="py-2 px-4 text-sky-300">
                      {formatDelta(report.deltas.mean_angle_error_deg_delta, "°", true)}
                    </td>
                  </tr>
                  <tr>
                    <td className="py-2 px-4 text-slate-300">Composite Scene-Graph F1</td>
                    <td className="py-2 px-4 text-slate-400">
                      {polarRow ? polarRow.composite_graph_f1.toFixed(3) : "-"}
                    </td>
                    <td className="py-2 px-4 text-emerald-400 font-bold">
                      {tbRow ? tbRow.composite_graph_f1.toFixed(3) : "-"}
                    </td>
                    <td className="py-2 px-4 text-sky-300">
                      {formatDelta(report.deltas.composite_graph_f1_delta, "")}
                    </td>
                  </tr>
                  <tr>
                    <td className="py-2 px-4 text-slate-300">Min Wall Clearance</td>
                    <td className="py-2 px-4 text-slate-400">
                      {polarRow ? `${polarRow.min_wall_clearance_m.toFixed(3)}m` : "-"}
                    </td>
                    <td className="py-2 px-4 text-emerald-400 font-bold">
                      {tbRow ? `${tbRow.min_wall_clearance_m.toFixed(3)}m` : "-"}
                    </td>
                    <td className="py-2 px-4 text-sky-300">
                      {formatDelta(report.deltas.min_wall_clearance_m_delta, "m")}
                    </td>
                  </tr>
                  <tr>
                    <td className="py-2 px-4 text-slate-300">Nav2 Collision-Free Ratio</td>
                    <td className="py-2 px-4 text-slate-400">
                      {polarRow ? formatPct(polarRow.collision_free_ratio) : "-"}
                    </td>
                    <td className="py-2 px-4 text-emerald-400 font-bold">
                      {tbRow ? formatPct(tbRow.collision_free_ratio) : "-"}
                    </td>
                    <td className="py-2 px-4 text-sky-300">
                      {formatDelta(report.deltas.collision_free_ratio_delta * 100, "%")}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800 overflow-hidden bg-slate-900/60">
            <div className="px-3 sm:px-4 py-2.5 border-b border-slate-800 bg-slate-950/70 flex flex-wrap items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => setWaypointsOpen((v) => !v)}
                className="text-xs font-bold text-slate-200 hover:text-emerald-300 cursor-pointer text-left"
              >
                Per-Waypoint Nav2 Clearance Audit ({report.nav2_clearance.safe_waypoint_count}/
                {report.nav2_clearance.total_waypoint_count} safe) {waypointsOpen ? "▾" : "▸"}
              </button>
              <span className="text-[10px] font-mono text-slate-400">
                Path: {report.nav2_clearance.path_length_m.toFixed(2)}m · Directness:{" "}
                {formatPct(report.nav2_clearance.direct_ratio)}
              </span>
            </div>
            {waypointsOpen && (
            <div className="overflow-x-auto max-h-60">
              <table className="w-full text-left border-collapse text-xs font-mono">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400 bg-slate-950/40">
                    <th className="py-2 px-4">Target Entity</th>
                    <th className="py-2 px-4">Pose (x, y)</th>
                    <th className="py-2 px-4">Obs Clear</th>
                    <th className="py-2 px-4">Wall Clear</th>
                    <th className="py-2 px-4">Nearest Obs</th>
                    <th className="py-2 px-4">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {report.nav2_clearance.waypoints.map((wp) => (
                    <tr key={wp.object_id}>
                      <td className="py-2 px-4 text-slate-200 font-semibold">
                        {wp.object_id}
                      </td>
                      <td className="py-2 px-4 text-slate-400 tabular-nums">
                        ({wp.x_m.toFixed(2)}, {wp.y_m.toFixed(2)})m
                      </td>
                      <td className="py-2 px-4 text-sky-300 tabular-nums">
                        {wp.obstacle_clearance_m.toFixed(3)}m
                      </td>
                      <td className="py-2 px-4 text-slate-300 tabular-nums">
                        {wp.wall_clearance_m.toFixed(3)}m
                      </td>
                      <td className="py-2 px-4 text-slate-400">{wp.nearest_obstacle}</td>
                      <td className="py-2 px-4">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold ${
                            wp.status === "SAFE"
                              ? "bg-emerald-500/20 text-emerald-300"
                              : wp.status === "TIGHT"
                              ? "bg-amber-500/20 text-amber-300"
                              : "bg-red-500/20 text-red-300"
                          }`}
                        >
                          {wp.status === "SAFE" ? (
                            <CheckCircle2 className="w-3 h-3" aria-hidden="true" />
                          ) : (
                            <AlertTriangle className="w-3 h-3" aria-hidden="true" />
                          )}
                          {wp.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            )}
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-3 sm:p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <button
                type="button"
                onClick={() => setShowGtDrawer((v) => !v)}
                className="text-xs font-bold text-sky-300 hover:text-sky-200 cursor-pointer"
              >
                {showGtDrawer ? "Hide" : "Compare Against"} Custom Ground-Truth JSON (Paper #5)
              </button>
              <a
                href={api.getBenchmarkDownloadUrl(
                  topology.node_name,
                  "csv",
                  workspaceId,
                  robotRadiusM
                )}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-[11px] font-mono text-emerald-300 hover:text-emerald-200"
              >
                <Download className="w-3 h-3" aria-hidden="true" />
                API CSV Endpoint
              </a>
            </div>
            {showGtDrawer && (
              <div className="space-y-2 pt-1">
                <textarea
                  value={gtJsonText}
                  onChange={(e) => setGtJsonText(e.target.value)}
                  rows={5}
                  placeholder='{"topology": { ... }, "locations": [ ... ]}'
                  className="w-full rounded-xl p-3 font-mono text-xs bg-slate-950 border border-slate-700 text-slate-200 focus:outline-none focus:border-emerald-400"
                />
                <button
                  type="button"
                  onClick={handleRunCustomGt}
                  disabled={loading || !gtJsonText.trim()}
                  className="px-3.5 py-1.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs cursor-pointer disabled:opacity-50"
                >
                  Evaluate External GT (Precision / Recall / F1 / IoU@0.5)
                </button>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
