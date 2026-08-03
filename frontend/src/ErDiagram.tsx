import { useMemo, useState } from "react";

import {
  Background,
  Controls,
  Handle,
  MarkerType,
  MiniMap,
  type Edge,
  type Node,
  type NodeProps,
  Position,
  ReactFlow,
  useNodesState,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import dagre from "@dagrejs/dagre";
import { KeyRound, Link2 } from "lucide-react";

import type { DatabaseSchemaMetadata } from "./types";
import {
  buildErModel,
  collapseColumns,
  connectedColumnsByNode,
  type ErColumn,
  type ErEdge,
  type ErModel,
} from "./lib/erModel";

type TableNodeData = {
  table: string;
  schema: string | null;
  columns: ErColumn[];
  connected: Set<string>;
};
type TableNode = Node<TableNodeData, "table">;

const EDGE_COLOR = "#9b948b";
const NODE_WIDTH = 230;
const HEADER_HEIGHT = 32;
const ROW_HEIGHT = 26;
// Tables wider than this collapse their non-key columns behind an expand
// affordance so a large schema does not render thousands of DOM rows/handles.
const COLUMN_CAP = 8;

const EMPTY_CONNECTED: ReadonlySet<string> = new Set<string>();

// Lay tables out by relationship with dagre so connected tables sit close
// together and FK edges stay short, instead of crossing behind unrelated tables
// on a scattered grid. Users can still drag freely afterward. Node heights use
// the collapsed row count so the initial layout matches what actually renders.
function layoutPositions(
  model: ErModel,
  connected: Map<string, Set<string>>,
): Map<string, { x: number; y: number }> {
  const graph = new dagre.graphlib.Graph();
  graph.setGraph({ rankdir: "LR", nodesep: 40, ranksep: 110, marginx: 24, marginy: 24 });
  graph.setDefaultEdgeLabel(() => ({}));
  for (const node of model.nodes) {
    const { visible, hiddenCount } = collapseColumns(
      node.columns,
      connected.get(node.id) ?? new Set(),
      COLUMN_CAP,
    );
    const rowCount = visible.length + (hiddenCount > 0 ? 1 : 0);
    graph.setNode(node.id, {
      width: NODE_WIDTH,
      height: HEADER_HEIGHT + rowCount * ROW_HEIGHT,
    });
  }
  for (const edge of model.edges) {
    graph.setEdge(edge.source, edge.target);
  }
  dagre.layout(graph);

  const positions = new Map<string, { x: number; y: number }>();
  for (const node of model.nodes) {
    const laidOut = graph.node(node.id);
    // dagre reports node centers; React Flow positions are top-left corners.
    positions.set(node.id, {
      x: laidOut.x - laidOut.width / 2,
      y: laidOut.y - laidOut.height / 2,
    });
  }
  return positions;
}

type ErLayout = {
  model: ErModel;
  positions: Map<string, { x: number; y: number }>;
  connected: Map<string, Set<string>>;
};

// The ER diagram unmounts when the metadata view switches tabs and remounts
// when the user returns. Keying the built model + dagre layout on the schema
// object (a stable reference from the metadata hook) means the O(tables+edges)
// layout runs once per schema, not once per mount or render.
const layoutCache = new WeakMap<DatabaseSchemaMetadata, ErLayout>();

function getErLayout(schema: DatabaseSchemaMetadata): ErLayout {
  const cached = layoutCache.get(schema);
  if (cached !== undefined) {
    return cached;
  }
  const model = buildErModel(schema);
  const connected = connectedColumnsByNode(model);
  const layout: ErLayout = { model, positions: layoutPositions(model, connected), connected };
  layoutCache.set(schema, layout);
  return layout;
}

// Each column exposes a source and target handle on BOTH sides; the edge picks a
// side at render time, so a relationship leaves/enters from whichever side keeps
// the line shortest as tables are dragged around.
function handleId(kind: "s" | "t", side: "l" | "r", column: string): string {
  return `${kind}-${side}-${column}`;
}

function TableNodeView({ data }: NodeProps<TableNode>) {
  const [expanded, setExpanded] = useState(false);
  const { visible, hiddenCount } = useMemo(
    () => collapseColumns(data.columns, data.connected, COLUMN_CAP),
    [data.columns, data.connected],
  );
  const rows = expanded ? data.columns : visible;

  return (
    <div className="er-table-node">
      <div className="er-table-node-header">
        {data.schema ? <span className="er-table-node-schema">{data.schema}.</span> : null}
        {data.table}
      </div>
      <div className="er-table-node-columns">
        {rows.map((column) => {
          const keyClass = column.isPrimaryKey ? "pk" : column.isForeignKey ? "fk" : "";
          // Only related columns need handles; edges attach to them. Rendering a
          // handle for every column is what makes a wide schema expensive.
          const isConnected = data.connected.has(column.name);
          return (
            <div className={`er-col ${keyClass}`} key={column.name}>
              {isConnected ? (
                <>
                  <Handle
                    type="target"
                    position={Position.Left}
                    id={handleId("t", "l", column.name)}
                    className="er-handle"
                    isConnectable={false}
                  />
                  <Handle
                    type="source"
                    position={Position.Left}
                    id={handleId("s", "l", column.name)}
                    className="er-handle"
                    isConnectable={false}
                  />
                </>
              ) : null}
              <span className="er-col-name">
                {column.isPrimaryKey ? <KeyRound size={12} aria-label="primary key" /> : null}
                {!column.isPrimaryKey && column.isForeignKey ? (
                  <Link2 size={12} aria-label="foreign key" />
                ) : null}
                {column.name}
              </span>
              <span className="er-col-type">
                {column.dataType}
                {column.isNullable ? "" : " ·"}
              </span>
              {isConnected ? (
                <>
                  <Handle
                    type="source"
                    position={Position.Right}
                    id={handleId("s", "r", column.name)}
                    className="er-handle"
                    isConnectable={false}
                  />
                  <Handle
                    type="target"
                    position={Position.Right}
                    id={handleId("t", "r", column.name)}
                    className="er-handle"
                    isConnectable={false}
                  />
                </>
              ) : null}
            </div>
          );
        })}
      </div>
      {hiddenCount > 0 ? (
        <button
          type="button"
          className="er-col-toggle nodrag nopan"
          onClick={() => setExpanded((value) => !value)}
        >
          {expanded ? "Show fewer columns" : `+${hiddenCount} more column${hiddenCount === 1 ? "" : "s"}`}
        </button>
      ) : null}
    </div>
  );
}

const nodeTypes = { table: TableNodeView };

function nodeCenterX(node: TableNode): number {
  const width = node.measured?.width ?? node.width ?? NODE_WIDTH;
  return node.position.x + width / 2;
}

// Re-derived whenever node positions change so the chosen side (and therefore the
// routed path) follows the tables as the user drags them.
function buildEdges(modelEdges: ErEdge[], nodes: TableNode[]): Edge[] {
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const edges: Edge[] = [];
  for (const edge of modelEdges) {
    const source = byId.get(edge.source);
    const target = byId.get(edge.target);
    if (source === undefined || target === undefined) {
      continue;
    }
    const sourceOnLeft = nodeCenterX(source) <= nodeCenterX(target);
    edges.push({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      sourceHandle: handleId("s", sourceOnLeft ? "r" : "l", edge.sourceColumn),
      targetHandle: handleId("t", sourceOnLeft ? "l" : "r", edge.targetColumn),
      type: "smoothstep",
      // Concrete colour because SVG markers can't resolve CSS variables; this
      // warm neutral reads on both the dark and light canvases.
      style: { stroke: EDGE_COLOR, strokeWidth: 1.5 },
      markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16, color: EDGE_COLOR },
    });
  }
  return edges;
}

export function ErDiagram({ schema }: { schema: DatabaseSchemaMetadata }) {
  const { model, positions, connected } = useMemo(() => getErLayout(schema), [schema]);
  const initialNodes = useMemo<TableNode[]>(
    () =>
      model.nodes.map((node) => ({
        id: node.id,
        type: "table",
        position: positions.get(node.id) ?? node.position,
        data: {
          table: node.table,
          schema: node.schema,
          columns: node.columns,
          connected: connected.get(node.id) ?? (EMPTY_CONNECTED as Set<string>),
        },
      })),
    [model, positions, connected],
  );

  const [nodes, , onNodesChange] = useNodesState(initialNodes);
  const edges = useMemo(() => buildEdges(model.edges, nodes), [model.edges, nodes]);

  return (
    <div className="er-flow">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        colorMode="dark"
        fitView
        minZoom={0.1}
        maxZoom={2}
        nodesConnectable={false}
        proOptions={{ hideAttribution: true }}
      >
        <Background gap={18} />
        <Controls showInteractive={false} />
        <MiniMap pannable zoomable />
      </ReactFlow>
    </div>
  );
}
