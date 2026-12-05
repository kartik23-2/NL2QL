"use client";

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { ChartSpec, TabularData } from "@/lib/api";

const PALETTE = ["#4f8cff", "#22c55e", "#f59e0b", "#ec4899", "#38bdf8", "#a855f7"];

interface ChartRendererProps {
  chart: ChartSpec;
  data: TabularData;
}

export function ChartRenderer({ chart, data }: ChartRendererProps) {
  if (chart.chart_type === "none" || !chart.x_column || chart.y_columns.length === 0) {
    return null;
  }

  const xIndex = data.columns.indexOf(chart.x_column);
  if (xIndex === -1) {
    return null;
  }

  const records = data.rows.map((row) => {
    const entry: Record<string, string | number> = {
      [chart.x_column as string]: String(row[xIndex] ?? ""),
    };
    for (const yCol of chart.y_columns) {
      const yIdx = data.columns.indexOf(yCol);
      if (yIdx !== -1) {
        const raw = row[yIdx];
        entry[yCol] = typeof raw === "number" ? raw : Number(raw ?? 0);
      }
    }
    return entry;
  });

  if (records.length === 0) {
    return null;
  }

  const xKey = chart.x_column;

  return (
    <div style={{ width: "100%", height: 300 }}>
      {chart.title && (
        <div style={{ fontSize: 13, color: "var(--muted)", marginBottom: 8 }}>{chart.title}</div>
      )}
      <ResponsiveContainer width="100%" height="90%">
        {chart.chart_type === "line" ? (
          <LineChart data={records}>
            <CartesianGrid strokeDasharray="3 3" stroke="#253358" />
            <XAxis dataKey={xKey} stroke="#9aa7c7" fontSize={12} />
            <YAxis stroke="#9aa7c7" fontSize={12} />
            <Tooltip contentStyle={{ background: "#121a2f", borderColor: "#253358" }} />
            <Legend />
            {chart.y_columns.map((yCol, idx) => (
              <Line
                key={yCol}
                type="monotone"
                dataKey={yCol}
                stroke={PALETTE[idx % PALETTE.length]}
                strokeWidth={2}
              />
            ))}
          </LineChart>
        ) : chart.chart_type === "area" ? (
          <AreaChart data={records}>
            <CartesianGrid strokeDasharray="3 3" stroke="#253358" />
            <XAxis dataKey={xKey} stroke="#9aa7c7" fontSize={12} />
            <YAxis stroke="#9aa7c7" fontSize={12} />
            <Tooltip contentStyle={{ background: "#121a2f", borderColor: "#253358" }} />
            <Legend />
            {chart.y_columns.map((yCol, idx) => (
              <Area
                key={yCol}
                type="monotone"
                dataKey={yCol}
                stroke={PALETTE[idx % PALETTE.length]}
                fill={PALETTE[idx % PALETTE.length]}
                fillOpacity={0.25}
              />
            ))}
          </AreaChart>
        ) : chart.chart_type === "pie" ? (
          <PieChart>
            <Tooltip contentStyle={{ background: "#121a2f", borderColor: "#253358" }} />
            <Legend />
            <Pie
              data={records}
              dataKey={chart.y_columns[0]}
              nameKey={xKey}
              outerRadius={100}
              label
            >
              {records.map((_, idx) => (
                <Cell key={idx} fill={PALETTE[idx % PALETTE.length]} />
              ))}
            </Pie>
          </PieChart>
        ) : (
          <BarChart data={records}>
            <CartesianGrid strokeDasharray="3 3" stroke="#253358" />
            <XAxis dataKey={xKey} stroke="#9aa7c7" fontSize={12} />
            <YAxis stroke="#9aa7c7" fontSize={12} />
            <Tooltip contentStyle={{ background: "#121a2f", borderColor: "#253358" }} />
            <Legend />
            {chart.y_columns.map((yCol, idx) => (
              <Bar key={yCol} dataKey={yCol} fill={PALETTE[idx % PALETTE.length]} radius={[4, 4, 0, 0]} />
            ))}
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}
