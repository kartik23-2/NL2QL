"""Lightweight in-process observability metrics for AI2BI."""

from dataclasses import dataclass, field
from statistics import median


@dataclass
class MetricsRegistry:
    """Tracks request counts, clarifications, repairs, cache hits, and latencies."""

    requests_total: int = 0
    clarifications_total: int = 0
    repairs_total: int = 0
    cache_hits_total: int = 0
    errors_total: int = 0
    rejected_total: int = 0
    latencies_ms: list[int] = field(default_factory=list)

    def record(
        self,
        status: str,
        duration_ms: int,
        repair_attempts: int = 0,
        cache_hit: bool = False,
    ) -> None:
        """Record metrics for one completed API request."""
        self.requests_total += 1
        self.repairs_total += repair_attempts
        if cache_hit:
            self.cache_hits_total += 1
        if status == "clarification_required":
            self.clarifications_total += 1
        elif status == "rejected":
            self.rejected_total += 1
        elif status == "error":
            self.errors_total += 1

        self.latencies_ms.append(duration_ms)
        if len(self.latencies_ms) > 1000:
            self.latencies_ms = self.latencies_ms[-1000:]

    def snapshot(self) -> dict[str, float | int]:
        """Return a JSON-serializable summary of current metrics."""
        sorted_lat = sorted(self.latencies_ms)
        p95 = 0.0
        med = 0.0
        if sorted_lat:
            med = float(median(sorted_lat))
            idx = min(len(sorted_lat) - 1, int(0.95 * (len(sorted_lat) - 1)))
            p95 = float(sorted_lat[idx])
        return {
            "requests_total": self.requests_total,
            "clarifications_total": self.clarifications_total,
            "repairs_total": self.repairs_total,
            "cache_hits_total": self.cache_hits_total,
            "rejected_total": self.rejected_total,
            "errors_total": self.errors_total,
            "median_latency_ms": med,
            "p95_latency_ms": p95,
        }
