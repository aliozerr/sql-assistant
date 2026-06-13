import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ReactNode } from "react";

type QueryResultPreview = {
  columns: string[];
  durationMs: number | null;
  rowCount: number | null;
  rowLimit: number | null;
  rows: Record<string, unknown>[];
};

type VisualizationEncodingField = {
  field: string;
  type: string;
};

type VisualizationSort = {
  direction: "ascending" | "descending";
  field: string;
};

type VisualizationPlanPreview = {
  chartType: string;
  confidence: number;
  encoding: Record<string, VisualizationEncodingField>;
  limits: Record<string, number>;
  reason: string;
  sort: VisualizationSort | null;
  title: string;
};

type PieSliceCalloutLabelProps = {
  name?: unknown;
  payload?: Record<string, unknown>;
  percent?: unknown;
  value?: unknown;
};

const CHART_COLORS = ["#e85d3a", "#0f766e", "#2563eb", "#a16207", "#7c3aed", "#be123c"];
const MAX_DECIMAL_DISPLAY_DIGITS = 4;

export function VisualizationChart({
  result,
  visualization,
}: {
  result: QueryResultPreview;
  visualization: VisualizationPlanPreview;
}): ReactNode {
  if (visualization.chartType === "metric") {
    return <MetricChart result={result} visualization={visualization} />;
  }

  const categoryField =
    visualization.encoding.x?.field ?? visualization.encoding.category?.field ?? null;
  const valueField =
    visualization.encoding.y?.field ?? visualization.encoding.value?.field ?? null;
  if (valueField === null) {
    return null;
  }

  if (visualization.chartType === "histogram") {
    return <HistogramChart field={valueField} result={result} />;
  }

  const seriesField = visualization.encoding.series?.field ?? null;
  if (categoryField === null) {
    return null;
  }

  if (visualization.chartType === "pie" || visualization.chartType === "donut") {
    const pieRows = chartRows(result, visualization, [categoryField, valueField]);
    return (
      <div className="chat-chart-frame">
        <ResponsiveContainer height={276} width="100%">
          <PieChart>
            <Tooltip formatter={(value) => formatChartValue(value)} />
            <Pie
              cx="50%"
              cy="50%"
              data={pieRows}
              dataKey={valueField}
              innerRadius={visualization.chartType === "donut" ? 64 : 0}
              label={formatPieSliceCalloutLabel}
              labelLine={{ stroke: "#b8aea3", strokeWidth: 1.4 }}
              nameKey={categoryField}
              outerRadius={104}
              paddingAngle={2}
            >
              {pieRows.map((row, index) => (
                <Cell
                  fill={CHART_COLORS[index % CHART_COLORS.length]}
                  key={`chart-cell-${String(row[categoryField])}-${index}`}
                />
              ))}
            </Pie>
          </PieChart>
        </ResponsiveContainer>
      </div>
    );
  }

  if (visualization.chartType === "line") {
    const lineRows = chartRows(result, visualization, [categoryField, valueField], seriesField);
    const seriesKeys = seriesField === null ? [valueField] : chartSeriesKeys(lineRows, categoryField);
    return (
      <div className="chat-chart-frame">
        <ResponsiveContainer height={276} width="100%">
          <LineChart data={lineRows}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey={categoryField} tickLine={false} />
            <YAxis tickLine={false} width={58} />
            <Tooltip formatter={(value) => formatChartValue(value)} />
            {seriesKeys.map((seriesKey, index) => (
              <Line
                dataKey={seriesKey}
                dot={{ r: 3 }}
                key={seriesKey}
                stroke={CHART_COLORS[index % CHART_COLORS.length]}
                strokeWidth={2.5}
                type="monotone"
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    );
  }

  return (
    <div className="chat-chart-frame">
      <ResponsiveContainer height={276} width="100%">
        <BarChart
          barCategoryGap="28%"
          data={chartRows(result, visualization, [categoryField, valueField], seriesField)}
        >
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey={categoryField} tickLine={false} />
          <YAxis tickLine={false} width={58} />
          <Tooltip formatter={(value) => formatChartValue(value)} />
          {(seriesField === null
            ? [valueField]
            : chartSeriesKeys(
                chartRows(result, visualization, [categoryField, valueField], seriesField),
                categoryField,
              )
          ).map((seriesKey, index) => (
            <Bar
              dataKey={seriesKey}
              fill={CHART_COLORS[index % CHART_COLORS.length]}
              key={seriesKey}
              maxBarSize={56}
              radius={[4, 4, 0, 0]}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

function MetricChart({
  result,
  visualization,
}: {
  result: QueryResultPreview;
  visualization: VisualizationPlanPreview;
}): ReactNode {
  const metricFields = Object.values(visualization.encoding)
    .map((field) => field.field)
    .filter(
      (field, index, fields) => result.columns.includes(field) && fields.indexOf(field) === index,
    );
  const fallbackFields = result.columns.filter(
    (column) => numericValue(result.rows[0]?.[column]) !== null,
  );
  const fields = (metricFields.length > 0 ? metricFields : fallbackFields).slice(0, 3);

  return (
    <div className="chat-metric-grid">
      {fields.map((field) => (
        <div className="chat-metric-tile" key={field}>
          <span>{field}</span>
          <strong>{formatChartValue(result.rows[0]?.[field])}</strong>
        </div>
      ))}
    </div>
  );
}

function HistogramChart({
  field,
  result,
}: {
  field: string;
  result: QueryResultPreview;
}): ReactNode {
  const values = result.rows
    .map((row) => numericValue(row[field]))
    .filter((value): value is number => value !== null);
  if (values.length === 0) {
    return null;
  }
  const min = Math.min(...values);
  const max = Math.max(...values);
  const binCount = Math.min(8, Math.max(3, Math.ceil(Math.sqrt(values.length))));
  const span = max - min || 1;
  const bins = Array.from({ length: binCount }, (_, index) => ({
    label: `${formatChartValue(min + (span / binCount) * index)}`,
    count: 0,
  }));
  values.forEach((value) => {
    const binIndex = Math.min(binCount - 1, Math.floor(((value - min) / span) * binCount));
    bins[binIndex].count += 1;
  });

  return (
    <div className="chat-chart-frame">
      <ResponsiveContainer height={276} width="100%">
        <BarChart barCategoryGap="28%" data={bins}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="label" tickLine={false} />
          <YAxis allowDecimals={false} tickLine={false} width={58} />
          <Tooltip formatter={(value) => formatChartValue(value)} />
          <Bar dataKey="count" fill={CHART_COLORS[1]} maxBarSize={56} radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function chartRows(
  result: QueryResultPreview,
  visualization: VisualizationPlanPreview,
  fields: [string, string],
  seriesField: string | null = null,
): Record<string, string | number>[] {
  const [categoryField, valueField] = fields;
  const rows = result.rows.flatMap((row) => {
    const value = numericValue(row[valueField]);
    if (value === null) {
      return [];
    }
    const category = formatChartValue(row[categoryField]);
    if (seriesField !== null) {
      return [
        {
          [categoryField]: category,
          [formatChartValue(row[seriesField])]: value,
        },
      ];
    }
    return [
      {
        [categoryField]: category,
        [valueField]: value,
      },
    ];
  });
  const mergedRows = mergeSeriesRows(rows, categoryField);
  return limitChartRows(sortChartRows(mergedRows, visualization), visualization);
}

function mergeSeriesRows(
  rows: Record<string, string | number>[],
  categoryField: string,
): Record<string, string | number>[] {
  const mergedRows = new Map<string, Record<string, string | number>>();
  rows.forEach((row) => {
    const category = String(row[categoryField]);
    const existingRow = mergedRows.get(category) ?? { [categoryField]: row[categoryField] };
    Object.entries(row).forEach(([key, value]) => {
      existingRow[key] = value;
    });
    mergedRows.set(category, existingRow);
  });
  return Array.from(mergedRows.values());
}

function limitChartRows(
  rows: Record<string, string | number>[],
  visualization: VisualizationPlanPreview,
): Record<string, string | number>[] {
  const maxCategories = visualization.limits.max_categories;
  if (!Number.isInteger(maxCategories) || maxCategories <= 0) {
    return rows;
  }
  return rows.slice(0, maxCategories);
}

function sortChartRows(
  rows: Record<string, string | number>[],
  visualization: VisualizationPlanPreview,
): Record<string, string | number>[] {
  const sort = visualization.sort;
  if (sort === null) {
    return rows;
  }
  const sortedRows = [...rows].sort((left, right) => {
    const leftValue = left[sort.field];
    const rightValue = right[sort.field];
    const leftNumeric = numericValue(leftValue);
    const rightNumeric = numericValue(rightValue);
    if (leftNumeric !== null && rightNumeric !== null) {
      return leftNumeric - rightNumeric;
    }
    return String(leftValue ?? "").localeCompare(String(rightValue ?? ""));
  });
  return sort.direction === "descending" ? sortedRows.reverse() : sortedRows;
}

export function chartSeriesKeys(
  rows: Record<string, string | number>[],
  categoryField: string,
): string[] {
  return Array.from(
    new Set(
      rows.flatMap((row) =>
        Object.keys(row).filter((key) => key !== categoryField),
      ),
    ),
  );
}

export function formatPieSliceCalloutLabel(props: PieSliceCalloutLabelProps): string {
  const label = props.name ?? props.payload?.name ?? "Slice";
  const value = props.value ?? props.payload?.value;
  const percent =
    typeof props.percent === "number" && Number.isFinite(props.percent)
      ? ` · ${Math.round(props.percent * 100)}%`
      : "";
  return `${formatChartValue(label)}: ${formatChartValue(value)}${percent}`;
}

function numericValue(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === "string" && value.trim()) {
    const parsedValue = Number(value);
    return Number.isFinite(parsedValue) ? parsedValue : null;
  }
  return null;
}

function formatChartValue(value: unknown): string {
  if (value === null || value === undefined) {
    return "NULL";
  }
  if (typeof value === "number") {
    return truncateDecimalDisplay(String(value));
  }
  if (typeof value === "string") {
    return truncateDecimalDisplay(value);
  }
  if (typeof value === "boolean") {
    return String(value);
  }
  return "Structured value";
}

function truncateDecimalDisplay(value: string): string {
  const trimmedValue = value.trim();
  const match = trimmedValue.match(/^(-?\d+)\.(\d+)$/);
  if (match === null || match[2].length <= MAX_DECIMAL_DISPLAY_DIGITS) {
    return value;
  }

  const truncatedFraction = match[2].slice(0, MAX_DECIMAL_DISPLAY_DIGITS).replace(/0+$/, "");
  return truncatedFraction ? `${match[1]}.${truncatedFraction}` : match[1];
}
