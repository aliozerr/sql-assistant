import { useMemo } from "react";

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
  useEdgesState,
  useNodesState,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { KeyRound, Link2 } from "lucide-react";

import type { DatabaseSchemaMetadata } from "./types";
import { buildErModel, type ErColumn } from "./lib/erModel";

type TableNodeData = { table: string; columns: ErColumn[] };
type TableNode = Node<TableNodeData, "table">;

const EDGE_COLOR = "#9b948b";

function sourceHandleId(column: string): string {
  return `s-${column}`;
}

function targetHandleId(column: string): string {
  return `t-${column}`;
}

function TableNodeView({ data }: NodeProps<TableNode>) {
  return (
    <div className="er-table-node">
      <div className="er-table-node-header">{data.table}</div>
      <div className="er-table-node-columns">
        {data.columns.map((column) => {
          const keyClass = column.isPrimaryKey ? "pk" : column.isForeignKey ? "fk" : "";
          return (
            <div className={`er-col ${keyClass}`} key={column.name}>
              <Handle
                type="target"
                position={Position.Left}
                id={targetHandleId(column.name)}
                className="er-handle"
                isConnectable={false}
              />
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
              <Handle
                type="source"
                position={Position.Right}
                id={sourceHandleId(column.name)}
                className="er-handle"
                isConnectable={false}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
}

const nodeTypes = { table: TableNodeView };

export function ErDiagram({ schema }: { schema: DatabaseSchemaMetadata }) {
  const { initialNodes, initialEdges } = useMemo(() => {
    const model = buildErModel(schema);
    const builtNodes: TableNode[] = model.nodes.map((node) => ({
      id: node.id,
      type: "table",
      position: node.position,
      data: { table: node.table, columns: node.columns },
    }));
    const builtEdges: Edge[] = model.edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      sourceHandle: sourceHandleId(edge.sourceColumn),
      targetHandle: targetHandleId(edge.targetColumn),
      type: "smoothstep",
      // A warm neutral that reads on both the dark and light canvases (concrete
      // value because SVG markers can't resolve CSS variables).
      style: { stroke: EDGE_COLOR, strokeWidth: 1.5 },
      markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16, color: EDGE_COLOR },
    }));
    return { initialNodes: builtNodes, initialEdges: builtEdges };
  }, [schema]);

  const [nodes, , onNodesChange] = useNodesState(initialNodes);
  const [edges, , onEdgesChange] = useEdgesState(initialEdges);

  return (
    <div className="er-flow">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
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
