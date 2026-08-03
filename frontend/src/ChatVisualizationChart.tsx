import {
  Area,
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  Pie,
  PieChart,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useRef } from "react";
import type { ReactNode } from "react";
import { Download } from "lucide-react";

import {
  axisTitleForField,
  chartFileName,
  chartKindForType,
  formatCategoryLabel,
  formatChartTick,
  formatChartValue,
  numericValue,
  rawCategoryKey,
  truncateChartLabel,
} from "./lib/chartFormat";
import type { ChartLocale } from "./lib/chartFormat";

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

type ChartTheme = {
  series: string[];
  grid: string;
  axis: string;
  ink: string;
  surface: string;
};

// Fallback palette when the CSS tokens are unavailable (unit tests, SSR). The
// CSS custom properties in styles.css carry the theme-correct values at runtime.
const FALLBACK_CHART_SERIES = [
  "#2a78d6",
  "#1baf7a",
  "#eda100",
  "#008300",
  "#4a3aa7",
  "#e34948",
];
const FALLBACK_THEME: ChartTheme = {
  series: FALLBACK_CHART_SERIES,
  grid: "#e5e1d8",
  axis: "#c9c4b8",
  ink: "#898781",
  surface: "#ffffff",
};
const CHART_HEIGHT = 300;
const CHART_MARGIN = { top: 8, right: 16, bottom: 14, left: 8 };
const MAX_BAR_THICKNESS = 24;
const EMPTY_MESSAGES: Record<ChartLocale, string> = {
  "tr-TR": "Grafik için uygun veri yok.",
  "en-US": "No chartable data.",
};
const DOWNLOAD_LABELS: Record<ChartLocale, string> = {
  "tr-TR": "Grafiği PNG olarak indir",
  "en-US": "Download chart as PNG",
};

// Read the chart design tokens off the document root so charts follow the
// active theme (light/dark) and stay consistent with the app's palette.
function resolveChartTheme(): ChartTheme {
  if (typeof document === "undefined" || typeof getComputedStyle === "undefined") {
    return FALLBACK_THEME;
  }
  const style = getComputedStyle(document.documentElement);
  const token = (name: string, fallback: string): string => {
    const value = style.getPropertyValue(name).trim();
    return value || fallback;
  };
  return {
    series: FALLBACK_CHART_SERIES.map((fallback, index) =>
      token(`--chart-series-${index + 1}`, fallback),
    ),
    grid: token("--chart-grid", FALLBACK_THEME.grid),
    axis: token("--chart-axis", FALLBACK_THEME.axis),
    ink: token("--chart-ink-muted", FALLBACK_THEME.ink),
    surface: token("--surface-strong", FALLBACK_THEME.surface),
  };
}

export function VisualizationChart({
  result,
  visualization,
  locale = "en-US",
}: {
  result: QueryResultPreview;
  visualization: VisualizationPlanPreview;
  locale?: ChartLocale;
}): ReactNode {
  const kind = chartKindForType(visualization.chartType);
  if (kind === null) {
    return null;
  }
  const theme = resolveChartTheme();

  if (kind === "metric") {
    return <MetricChart locale={locale} result={result} visualization={visualization} />;
  }

  const xField =
    visualization.encoding.x?.field ?? visualization.encoding.category?.field ?? null;
  const yField =
    visualization.encoding.y?.field ?? visualization.encoding.value?.field ?? null;
  if (yField === null || !result.columns.includes(yField)) {
    return <ChartEmptyState locale={locale} />;
  }

  if (kind === "histogram") {
    return (
      <HistogramChart
        field={yField}
        locale={locale}
        result={result}
        theme={theme}
        title={visualization.title}
      />
    );
  }
  if (xField === null || !result.columns.includes(xField)) {
    return <ChartEmptyState locale={locale} />;
  }

  if (kind === "pie") {
    return (
      <PieDonutChart
        categoryField={xField}
        locale={locale}
        result={result}
        theme={theme}
        valueField={yField}
        visualization={visualization}
      />
    );
  }
  if (kind === "scatter") {
    return (
      <ScatterPlot
        locale={locale}
        result={result}
        theme={theme}
        title={visualization.title}
        xField={xField}
        yField={yField}
      />
    );
  }
  return (
    <CartesianChart
      kind={kind}
      locale={locale}
      result={result}
      theme={theme}
      visualization={visualization}
      xField={xField}
      yField={yField}
    />
  );
}

function ChartEmptyState({ locale }: { locale: ChartLocale }): ReactNode {
  return <div className="chat-chart-empty">{EMPTY_MESSAGES[locale]}</div>;
}

// The frame owns the PNG export button; it is a separate component so the
// hook-free VisualizationChart can still be invoked directly in unit tests.
function ChartFrame({
  children,
  locale,
  surface,
  title,
}: {
  children: ReactNode;
  locale: ChartLocale;
  surface: string;
  title: string;
}): ReactNode {
  const frameRef = useRef<HTMLDivElement>(null);
  return (
    <div className="chat-chart-frame" ref={frameRef}>
      <button
        aria-label={DOWNLOAD_LABELS[locale]}
        className="chart-download-button"
        onClick={() => {
          void downloadChartPng(frameRef.current, title, surface);
        }}
        title={DOWNLOAD_LABELS[locale]}
        type="button"
      >
        <Download size={13} />
      </button>
      {children}
    </div>
  );
}

// Render the frame's SVG onto a canvas and trigger a PNG download. Recharts
// draws with concrete attribute colors (the theme is resolved before render),
// so a plain serialize-and-rasterize round trip preserves the chart exactly.
async function downloadChartPng(
  frame: HTMLDivElement | null,
  title: string,
  surface: string,
): Promise<void> {
  const svg = frame?.querySelector("svg.recharts-surface") ?? frame?.querySelector("svg");
  if (!svg) {
    return;
  }
  const bounds = svg.getBoundingClientRect();
  const width = Math.max(Math.round(bounds.width), 1);
  const height = Math.max(Math.round(bounds.height), 1);
  const clone = svg.cloneNode(true) as SVGElement;
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("width", String(width));
  clone.setAttribute("height", String(height));
  // Text styling comes from the stylesheet (theme tokens), which a serialized
  // SVG loses — inline the computed values so the PNG matches the screen.
  const sourceTexts = svg.querySelectorAll("text");
  clone.querySelectorAll("text").forEach((textNode, index) => {
    const source = sourceTexts[index];
    if (!source) {
      return;
    }
    const computed = getComputedStyle(source);
    textNode.setAttribute("fill", computed.fill);
    textNode.setAttribute("font-family", computed.fontFamily);
    textNode.setAttribute("font-size", computed.fontSize);
    textNode.setAttribute("font-weight", computed.fontWeight);
  });
  const markup = new XMLSerializer().serializeToString(clone);
  const svgUrl = URL.createObjectURL(new Blob([markup], { type: "image/svg+xml" }));
  try {
    const image = await new Promise<HTMLImageElement>((resolve, reject) => {
      const element = new Image();
      element.onload = () => resolve(element);
      element.onerror = () => reject(new Error("Chart image could not be rasterized."));
      element.src = svgUrl;
    });
    const scale = 2;
    const canvas = document.createElement("canvas");
    canvas.width = width * scale;
    canvas.height = height * scale;
    const context = canvas.getContext("2d");
    if (!context) {
      return;
    }
    context.fillStyle = surface;
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const pngBlob = await new Promise<Blob | null>((resolve) => {
      canvas.toBlob(resolve, "image/png");
    });
    if (!pngBlob) {
      return;
    }
    const pngUrl = URL.createObjectURL(pngBlob);
    const anchor = document.createElement("a");
    anchor.href = pngUrl;
    anchor.download = chartFileName(title);
    anchor.click();
    URL.revokeObjectURL(pngUrl);
  } catch {
    // Export is a convenience; a failed rasterization must never break chat.
  } finally {
    URL.revokeObjectURL(svgUrl);
  }
}

function MetricChart({
  locale,
  result,
  visualization,
}: {
  locale: ChartLocale;
  result: QueryResultPreview;
  visualization: VisualizationPlanPreview;
}): ReactNode {
  const metricFields = Object.values(visualization.encoding)
    .map((field) => field.field)
    .filter(
      (field, index, fields) =>
        result.columns.includes(field) && fields.indexOf(field) === index,
    );
  const fallbackFields = result.columns.filter(
    (column) => numericValue(result.rows[0]?.[column]) !== null,
  );
  const fields = (metricFields.length > 0 ? metricFields : fallbackFields).slice(0, 3);
  if (fields.length === 0) {
    return <ChartEmptyState locale={locale} />;
  }

  return (
    <div className="chat-metric-grid">
      {fields.map((field) => (
        <div className="chat-metric-tile" key={field}>
          <span>{axisTitleForField(field)}</span>
          <strong>{formatChartValue(result.rows[0]?.[field], locale)}</strong>
        </div>
      ))}
    </div>
  );
}

function HistogramChart({
  field,
  locale,
  result,
  theme,
  title,
}: {
  field: string;
  locale: ChartLocale;
  result: QueryResultPreview;
  theme: ChartTheme;
  title: string;
}): ReactNode {
  const values = result.rows
    .map((row) => numericValue(row[field]))
    .filter((value): value is number => value !== null);
  if (values.length === 0) {
    return <ChartEmptyState locale={locale} />;
  }
  const min = Math.min(...values);
  const max = Math.max(...values);
  const binCount = Math.min(8, Math.max(3, Math.ceil(Math.sqrt(values.length))));
  const span = max - min || 1;
  const bins = Array.from({ length: binCount }, (_, index) => ({
    label: formatChartTick(min + (span / binCount) * index, locale),
    count: 0,
  }));
  values.forEach((value) => {
    const binIndex = Math.min(binCount - 1, Math.floor(((value - min) / span) * binCount));
    bins[binIndex].count += 1;
  });

  return (
    <ChartFrame locale={locale} surface={theme.surface} title={title}>
      <ResponsiveContainer height={CHART_HEIGHT} width="100%">
        <ComposedChart barCategoryGap="12%" data={bins} margin={CHART_MARGIN}>
          <CartesianGrid stroke={theme.grid} vertical={false} />
          <XAxis
            axisLine={{ stroke: theme.axis }}
            dataKey="label"
            label={axisLabel(axisTitleForField(field), theme, "x")}
            tickLine={false}
          />
          <YAxis
            allowDecimals={false}
            axisLine={false}
            tickFormatter={(value: number) => formatChartTick(value, locale)}
            tickLine={false}
            width={58}
          />
          <Tooltip
            contentStyle={tooltipStyle(theme)}
            cursor={{ fill: theme.grid, fillOpacity: 0.4 }}
            formatter={(value) => formatChartValue(value, locale)}
          />
          <Bar dataKey="count" fill={theme.series[0]} maxBarSize={40} radius={[4, 4, 0, 0]} />
        </ComposedChart>
      </ResponsiveContainer>
    </ChartFrame>
  );
}

function PieDonutChart({
  categoryField,
  locale,
  result,
  theme,
  valueField,
  visualization,
}: {
  categoryField: string;
  locale: ChartLocale;
  result: QueryResultPreview;
  theme: ChartTheme;
  valueField: string;
  visualization: VisualizationPlanPreview;
}): ReactNode {
  const pieRows = chartRows(result, visualization, [categoryField, valueField], null, locale);
  if (pieRows.length === 0) {
    return <ChartEmptyState locale={locale} />;
  }
  return (
    <ChartFrame locale={locale} surface={theme.surface} title={visualization.title}>
      <ResponsiveContainer height={CHART_HEIGHT} width="100%">
        <PieChart margin={CHART_MARGIN}>
          <Tooltip
            contentStyle={tooltipStyle(theme)}
            formatter={(value) => formatChartValue(value, locale)}
          />
          <Pie
            cx="50%"
            cy="50%"
            data={pieRows}
            dataKey={valueField}
            innerRadius={visualization.chartType === "donut" ? 62 : 0}
            label={(props: PieSliceCalloutLabelProps) =>
              formatPieSliceCalloutLabel(props, locale)
            }
            labelLine={{ stroke: theme.axis, strokeWidth: 1 }}
            nameKey={categoryField}
            outerRadius={102}
            paddingAngle={2}
            stroke={theme.surface}
            strokeWidth={2}
          >
            {pieRows.map((row, index) => (
              <Cell
                fill={theme.series[index % theme.series.length]}
                key={`chart-cell-${String(row[categoryField])}-${index}`}
              />
            ))}
          </Pie>
        </PieChart>
      </ResponsiveContainer>
    </ChartFrame>
  );
}

function ScatterPlot({
  locale,
  result,
  theme,
  title,
  xField,
  yField,
}: {
  locale: ChartLocale;
  result: QueryResultPreview;
  theme: ChartTheme;
  title: string;
  xField: string;
  yField: string;
}): ReactNode {
  const points = result.rows.flatMap((row) => {
    const x = numericValue(row[xField]);
    const y = numericValue(row[yField]);
    if (x === null || y === null) {
      return [];
    }
    return [{ [xField]: x, [yField]: y }];
  });
  if (points.length === 0) {
    return <ChartEmptyState locale={locale} />;
  }
  return (
    <ChartFrame locale={locale} surface={theme.surface} title={title}>
      <ResponsiveContainer height={CHART_HEIGHT} width="100%">
        <ComposedChart data={points} margin={CHART_MARGIN}>
          <CartesianGrid stroke={theme.grid} />
          <XAxis
            axisLine={{ stroke: theme.axis }}
            dataKey={xField}
            label={axisLabel(axisTitleForField(xField), theme, "x")}
            tickFormatter={(value: number) => formatChartTick(value, locale)}
            tickLine={false}
            type="number"
          />
          <YAxis
            axisLine={false}
            dataKey={yField}
            label={axisLabel(axisTitleForField(yField), theme, "y")}
            tickFormatter={(value: number) => formatChartTick(value, locale)}
            tickLine={false}
            type="number"
            width={58}
          />
          <Tooltip
            contentStyle={tooltipStyle(theme)}
            cursor={{ stroke: theme.axis }}
            formatter={(value, name) => [
              formatChartValue(value, locale),
              typeof name === "string" ? axisTitleForField(name) : name,
            ]}
          />
          <Scatter
            dataKey={yField}
            fill={theme.series[0]}
            isAnimationActive={false}
            stroke={theme.surface}
            strokeWidth={1}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </ChartFrame>
  );
}

// One cartesian renderer covers bar/stacked_bar/grouped_bar, line/area, and
// combo: they share axes, grid, tooltip, and legend behavior and differ only
// in the mark drawn for each series.
function CartesianChart({
  kind,
  locale,
  result,
  theme,
  visualization,
  xField,
  yField,
}: {
  kind: "bar" | "trend" | "combo";
  locale: ChartLocale;
  result: QueryResultPreview;
  theme: ChartTheme;
  visualization: VisualizationPlanPreview;
  xField: string;
  yField: string;
}): ReactNode {
  const seriesField = visualization.encoding.series?.field ?? null;
  const y2Field = visualization.encoding.y2?.field ?? null;
  const pivoted = seriesField !== null && result.columns.includes(seriesField);
  const measureFields = [
    yField,
    ...(y2Field !== null && result.columns.includes(y2Field) ? [y2Field] : []),
  ];

  const rows = pivoted
    ? chartRows(result, visualization, [xField, yField], seriesField, locale)
    : measureRows(result, visualization, xField, measureFields, locale);
  if (rows.length === 0) {
    return <ChartEmptyState locale={locale} />;
  }
  const seriesKeys = pivoted ? chartSeriesKeys(rows, xField) : measureFields;
  const stacked = visualization.chartType === "stacked_bar";
  const showLegend = seriesKeys.length > 1;

  return (
    <ChartFrame locale={locale} surface={theme.surface} title={visualization.title}>
      <ResponsiveContainer height={CHART_HEIGHT} width="100%">
        <ComposedChart barCategoryGap="28%" data={rows} margin={CHART_MARGIN}>
          <CartesianGrid stroke={theme.grid} vertical={false} />
          <XAxis
            axisLine={{ stroke: theme.axis }}
            dataKey={xField}
            label={axisLabel(axisTitleForField(xField), theme, "x")}
            tickFormatter={(value: unknown) => truncateChartLabel(String(value))}
            tickLine={false}
          />
          <YAxis
            axisLine={false}
            label={axisLabel(axisTitleForField(yField), theme, "y")}
            tickFormatter={(value: number) => formatChartTick(value, locale)}
            tickLine={false}
            width={58}
          />
          <Tooltip
            contentStyle={tooltipStyle(theme)}
            cursor={
              kind === "trend" ? { stroke: theme.axis } : { fill: theme.grid, fillOpacity: 0.4 }
            }
            formatter={(value, name) => [
              formatChartValue(value, locale),
              typeof name === "string" ? axisTitleForField(name) : name,
            ]}
          />
          {showLegend ? (
            <Legend
              formatter={(value: string) => axisTitleForField(value)}
              iconSize={9}
              iconType="circle"
              wrapperStyle={{ fontSize: "0.72rem" }}
            />
          ) : null}
          {seriesKeys.map((seriesKey, index) =>
            renderCartesianSeries({
              chartType: visualization.chartType,
              color: theme.series[index % theme.series.length],
              kind,
              seriesKey,
              stacked,
              surface: theme.surface,
              y2Field,
            }),
          )}
        </ComposedChart>
      </ResponsiveContainer>
    </ChartFrame>
  );
}

function renderCartesianSeries({
  chartType,
  color,
  kind,
  seriesKey,
  stacked,
  surface,
  y2Field,
}: {
  chartType: string;
  color: string;
  kind: "bar" | "trend" | "combo";
  seriesKey: string;
  stacked: boolean;
  surface: string;
  y2Field: string | null;
}): ReactNode {
  if (kind === "trend" && chartType === "area") {
    return (
      <Area
        dataKey={seriesKey}
        dot={{ r: 3, fill: color, stroke: surface, strokeWidth: 2 }}
        activeDot={{ r: 5, stroke: surface, strokeWidth: 2 }}
        fill={color}
        fillOpacity={0.12}
        key={seriesKey}
        stroke={color}
        strokeWidth={2}
        type="monotone"
      />
    );
  }
  const asLine = kind === "trend" || (kind === "combo" && seriesKey === y2Field);
  if (asLine) {
    return (
      <Line
        dataKey={seriesKey}
        dot={{ r: 3, fill: color, stroke: surface, strokeWidth: 2 }}
        activeDot={{ r: 5, stroke: surface, strokeWidth: 2 }}
        key={seriesKey}
        stroke={color}
        strokeWidth={2}
        type="monotone"
      />
    );
  }
  return (
    <Bar
      dataKey={seriesKey}
      fill={color}
      key={seriesKey}
      maxBarSize={MAX_BAR_THICKNESS}
      radius={stacked ? [0, 0, 0, 0] : [4, 4, 0, 0]}
      stackId={stacked ? "stack" : undefined}
      stroke={stacked ? surface : undefined}
      strokeWidth={stacked ? 1 : 0}
    />
  );
}

function axisLabel(
  value: string,
  theme: ChartTheme,
  axis: "x" | "y",
): Record<string, unknown> {
  if (axis === "x") {
    return { value, position: "insideBottom", offset: -8, fill: theme.ink, fontSize: 11 };
  }
  return { value, angle: -90, position: "insideLeft", offset: 12, fill: theme.ink, fontSize: 11 };
}

function tooltipStyle(theme: ChartTheme): Record<string, string | number> {
  return {
    background: theme.surface,
    border: `1px solid ${theme.grid}`,
    borderRadius: 6,
    fontSize: "0.76rem",
  };
}

// Sum a numeric measure into a chart row, adding when the same category (and
// series) legitimately repeats. Summing is deterministic and lossless, which is
// the right rule for both pie slices and pivoted bar/line series: each is a
// parts-of-a-whole view where a repeated category means "combine these".
function addMeasure(existing: string | number | undefined, value: number): number {
  return typeof existing === "number" ? existing + value : value;
}

export function chartRows(
  result: QueryResultPreview,
  visualization: VisualizationPlanPreview,
  fields: [string, string],
  seriesField: string | null = null,
  locale: ChartLocale = "en-US",
): Record<string, string | number>[] {
  const [categoryField, valueField] = fields;
  // Group by the RAW category value, never by its formatted label. Keying by the
  // display string used to collapse rows whose labels merely coincided —
  // timestamps within the same minute, or numeric codes that localize to the
  // same digits — which silently dropped their values from pie and pivoted
  // bar/line charts. Distinct raw values now stay distinct points (they keep
  // their shared label for the axis/legend), while genuine repeats of the same
  // raw category are aggregated by summing (see addMeasure).
  const grouped = new Map<string, Record<string, string | number>>();
  result.rows.forEach((row) => {
    const value = numericValue(row[valueField]);
    if (value === null) {
      return;
    }
    const key = rawCategoryKey(row[categoryField]);
    const existingRow =
      grouped.get(key) ?? { [categoryField]: formatCategoryLabel(row[categoryField], locale) };
    if (seriesField !== null) {
      const seriesKey = formatCategoryLabel(row[seriesField], locale);
      existingRow[seriesKey] = addMeasure(existingRow[seriesKey], value);
    } else {
      existingRow[valueField] = addMeasure(existingRow[valueField], value);
    }
    grouped.set(key, existingRow);
  });
  const mergedRows = Array.from(grouped.values());
  return limitChartRows(sortChartRows(mergedRows, visualization), visualization);
}

// Build rows carrying one or two measure columns (trend and combo charts). Each
// source row is kept as its own point — trend and combo x-values are a sequence,
// not parts of a whole, so a repeated x is preserved rather than merged.
function measureRows(
  result: QueryResultPreview,
  visualization: VisualizationPlanPreview,
  categoryField: string,
  measureFields: string[],
  locale: ChartLocale,
): Record<string, string | number>[] {
  const rows = result.rows.flatMap((row) => {
    const primary = numericValue(row[measureFields[0]]);
    if (primary === null) {
      return [];
    }
    const chartRow: Record<string, string | number> = {
      [categoryField]: formatCategoryLabel(row[categoryField], locale),
      [measureFields[0]]: primary,
    };
    measureFields.slice(1).forEach((field) => {
      const value = numericValue(row[field]);
      if (value !== null) {
        chartRow[field] = value;
      }
    });
    return [chartRow];
  });
  return limitChartRows(sortChartRows(rows, visualization), visualization);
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
    new Set(rows.flatMap((row) => Object.keys(row).filter((key) => key !== categoryField))),
  );
}

export function formatPieSliceCalloutLabel(
  props: PieSliceCalloutLabelProps,
  locale: ChartLocale = "en-US",
): string {
  const label = props.name ?? props.payload?.name ?? "Slice";
  const value = props.value ?? props.payload?.value;
  const percent =
    typeof props.percent === "number" && Number.isFinite(props.percent)
      ? ` · ${Math.round(props.percent * 100)}%`
      : "";
  const labelText = truncateChartLabel(formatCategoryLabel(label, locale));
  return `${labelText}: ${formatChartValue(value, locale)}${percent}`;
}
