"""Deterministic join graph and shortest-path join resolver for RetailPulse."""

from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class JoinEdge:
    """Approved foreign-key join edge between two tables."""

    source: str
    target: str
    condition: str
    cardinality: str


APPROVED_JOIN_EDGES: tuple[JoinEdge, ...] = (
    JoinEdge(
        source="customers",
        target="regions",
        condition="customers.region_id = regions.region_id",
        cardinality="many-to-one",
    ),
    JoinEdge(
        source="orders",
        target="customers",
        condition="orders.customer_id = customers.customer_id",
        cardinality="many-to-one",
    ),
    JoinEdge(
        source="orders",
        target="order_items",
        condition="orders.order_id = order_items.order_id",
        cardinality="one-to-many",
    ),
    JoinEdge(
        source="orders",
        target="payments",
        condition="orders.order_id = payments.order_id",
        cardinality="one-to-many",
    ),
    JoinEdge(
        source="order_items",
        target="products",
        condition="order_items.product_id = products.product_id",
        cardinality="many-to-one",
    ),
    JoinEdge(
        source="order_items",
        target="returns",
        condition="order_items.order_item_id = returns.order_item_id",
        cardinality="one-to-many",
    ),
    JoinEdge(
        source="products",
        target="categories",
        condition="products.category_id = categories.category_id",
        cardinality="many-to-one",
    ),
    JoinEdge(
        source="products",
        target="suppliers",
        condition="products.supplier_id = suppliers.supplier_id",
        cardinality="many-to-one",
    ),
    JoinEdge(
        source="products",
        target="inventory_snapshots",
        condition="products.product_id = inventory_snapshots.product_id",
        cardinality="one-to-many",
    ),
)


def _build_adjacency() -> dict[str, list[JoinEdge]]:
    """Build an undirected adjacency map from approved join edges."""
    adjacency: dict[str, list[JoinEdge]] = {}
    for edge in APPROVED_JOIN_EDGES:
        adjacency.setdefault(edge.source, []).append(edge)
        adjacency.setdefault(edge.target, []).append(
            JoinEdge(
                source=edge.target,
                target=edge.source,
                condition=edge.condition,
                cardinality=edge.cardinality,
            )
        )
    return adjacency


_ADJACENCY = _build_adjacency()


def _shortest_path(start: str, goal: str) -> list[JoinEdge]:
    """Find shortest list of JoinEdges connecting start to goal via BFS."""
    if start == goal:
        return []
    queue: deque[tuple[str, list[JoinEdge]]] = deque([(start, [])])
    visited: set[str] = {start}
    while queue:
        current, path = queue.popleft()
        for edge in _ADJACENCY.get(current, []):
            if edge.target == goal:
                return [*path, edge]
            if edge.target not in visited:
                visited.add(edge.target)
                queue.append((edge.target, [*path, edge]))
    return []


def resolve_join_paths(tables: list[str]) -> tuple[list[str], list[JoinEdge]]:
    """Compute a connected set of tables and deterministic join edges via Steiner-like BFS."""
    unique_targets = list(dict.fromkeys(t for t in tables if t in _ADJACENCY))
    if not unique_targets:
        return [], []
    if len(unique_targets) == 1:
        return unique_targets, []

    connected: list[str] = [unique_targets[0]]
    connected_set: set[str] = {unique_targets[0]}
    selected_edges: list[JoinEdge] = []
    seen_conditions: set[str] = set()

    for target in unique_targets[1:]:
        if target in connected_set:
            continue
        best_path: list[JoinEdge] | None = None
        for anchor in connected:
            candidate = _shortest_path(anchor, target)
            if candidate and (best_path is None or len(candidate) < len(best_path)):
                best_path = candidate
        if best_path:
            for edge in best_path:
                if edge.condition not in seen_conditions:
                    seen_conditions.add(edge.condition)
                    selected_edges.append(edge)
                for node in (edge.source, edge.target):
                    if node not in connected_set:
                        connected_set.add(node)
                        connected.append(node)

    return connected, selected_edges
