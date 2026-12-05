"use client";

import { useState } from "react";

import { ChartRenderer } from "@/components/ChartRenderer";
import type { ChatResponse } from "@/lib/api";

interface MessageCardProps {
  response: ChatResponse;
  onSelectClarification: (option: string) => void;
}

type ViewTab = "chart" | "table" | "sql" | "meta";

export function MessageCard({ response, onSelectClarification }: MessageCardProps) {
  const hasChart = response.chart.chart_type !== "none" && response.data.rows.length > 0;
  const hasTable = response.data.columns.length > 0;
  const [activeTab, setActiveTab] = useState<ViewTab>(
    hasChart ? "chart" : hasTable ? "table" : "sql",
  );

  const badgeColor =
    response.status === "completed"
      ? "var(--success)"
      : response.status === "clarification_required"
        ? "var(--warning)"
        : "var(--danger)";

  return (
    <div className="card assistant-card">
      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
        <span style={{ fontSize: 12, fontWeight: 600, color: badgeColor, textTransform: "uppercase" }}>
          {response.status.replace("_", " ")}
        </span>
        {typeof response.metadata?.execution_ms === "number" && response.status === "completed" && (
          <span style={{ fontSize: 12, color: "var(--muted)" }}>
            {response.metadata.execution_ms} ms
          </span>
        )}
      </div>

      <p style={{ lineHeight: 1.55 }}>{response.answer}</p>

      {response.status === "clarification_required" && response.options.length > 0 && (
        <div className="tab-row">
          {response.options.map((opt) => (
            <button
              key={opt}
              type="button"
              className="chip"
              onClick={() => onSelectClarification(opt)}
            >
              {opt}
            </button>
          ))}
        </div>
      )}

      {(hasChart || hasTable || response.sql) && (
        <>
          <div className="tab-row">
            {hasChart && (
              <button
                type="button"
                className={`tab-btn ${activeTab === "chart" ? "active" : ""}`}
                onClick={() => setActiveTab("chart")}
              >
                Chart
              </button>
            )}
            {hasTable && (
              <button
                type="button"
                className={`tab-btn ${activeTab === "table" ? "active" : ""}`}
                onClick={() => setActiveTab("table")}
              >
                Table ({response.data.rows.length})
              </button>
            )}
            {response.sql && (
              <button
                type="button"
                className={`tab-btn ${activeTab === "sql" ? "active" : ""}`}
                onClick={() => setActiveTab("sql")}
              >
                SQL
              </button>
            )}
            <button
              type="button"
              className={`tab-btn ${activeTab === "meta" ? "active" : ""}`}
              onClick={() => setActiveTab("meta")}
            >
              Details
            </button>
          </div>

          {activeTab === "chart" && hasChart && (
            <ChartRenderer chart={response.chart} data={response.data} />
          )}

          {activeTab === "table" && hasTable && (
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    {response.data.columns.map((col) => (
                      <th key={col}>{col}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {response.data.rows.map((row, rIdx) => (
                    <tr key={rIdx}>
                      {row.map((cell, cIdx) => (
                        <td key={cIdx}>{cell === null ? "—" : String(cell)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {activeTab === "sql" && response.sql && (
            <pre className="sql-pre">
              <code>{response.sql}</code>
            </pre>
          )}

          {activeTab === "meta" && (
            <pre className="sql-pre">
              <code>{JSON.stringify(response.metadata, null, 2)}</code>
            </pre>
          )}
        </>
      )}
    </div>
  );
}
