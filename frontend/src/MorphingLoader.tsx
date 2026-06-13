import { useEffect, useRef } from "react";
import type { ReactNode } from "react";

type MorphShape = "db" | "spark" | "dot";

type MorphFrame = {
  shape: MorphShape;
  scale: number;
  rotation: number;
  // Theme token resolved at runtime so the loader follows the active palette
  // and dark/light mode; `fallback` is used if the token cannot be read.
  colorVar: string;
  fallback: string;
};

// Database -> spark -> mini spark -> dot, then loops.
const MORPH_FRAMES: MorphFrame[] = [
  { shape: "db", scale: 1.0, rotation: 0, colorVar: "--accent", fallback: "#e85d3a" },
  { shape: "spark", scale: 0.72, rotation: 0, colorVar: "--violet", fallback: "#5b4bb7" },
  { shape: "spark", scale: 0.46, rotation: 45, colorVar: "--cyan", fallback: "#2563eb" },
  { shape: "dot", scale: 0.22, rotation: 0, colorVar: "--success", fallback: "#16845b" },
];
const MORPH_DURATIONS_MS = [780, 640, 600, 880];
const MORPH_TOTAL_MS = MORPH_DURATIONS_MS.reduce((total, value) => total + value, 0);

function easeInOutCubic(t: number): number {
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

function lerp(from: number, to: number, t: number): number {
  return from + (to - from) * t;
}

function hexToRgb(hex: string): [number, number, number] {
  return [
    parseInt(hex.slice(1, 3), 16),
    parseInt(hex.slice(3, 5), 16),
    parseInt(hex.slice(5, 7), 16),
  ];
}

function mixColor(from: string, to: string, t: number): string {
  const a = hexToRgb(from);
  const b = hexToRgb(to);
  return `rgb(${Math.round(lerp(a[0], b[0], t))},${Math.round(
    lerp(a[1], b[1], t),
  )},${Math.round(lerp(a[2], b[2], t))})`;
}

function resolveThemeColor(element: Element, variableName: string, fallback: string): string {
  const value = getComputedStyle(element).getPropertyValue(variableName).trim();
  return /^#[0-9a-f]{6}$/i.test(value) ? value : fallback;
}

export function MorphingLoader({
  animate = true,
  size = 22,
}: {
  animate?: boolean;
  size?: number;
}): ReactNode {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const dbRef = useRef<SVGGElement | null>(null);
  const sparkRef = useRef<SVGGElement | null>(null);
  const dotRef = useRef<SVGGElement | null>(null);

  useEffect(() => {
    const svg = svgRef.current;
    if (!animate || svg === null) {
      return;
    }

    const readColors = (): string[] =>
      MORPH_FRAMES.map((frame) => resolveThemeColor(svg, frame.colorVar, frame.fallback));
    let colors = readColors();
    const themeObserver = new MutationObserver(() => {
      colors = readColors();
    });
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });

    let animationFrame = 0;
    let lastTimestamp: number | null = null;
    let elapsed = 0;

    const shapeRefs: Record<MorphShape, () => SVGGElement | null> = {
      db: () => dbRef.current,
      spark: () => sparkRef.current,
      dot: () => dotRef.current,
    };

    function applyFrame(
      scale: number,
      rotation: number,
      color: string,
      opacity: Record<MorphShape, number>,
    ): void {
      const transform = `scale(${scale.toFixed(4)}) rotate(${rotation.toFixed(2)})`;
      svg?.style.setProperty("--morph-color", color);
      (Object.keys(shapeRefs) as MorphShape[]).forEach((shape) => {
        const element = shapeRefs[shape]();
        if (element === null) {
          return;
        }
        element.setAttribute("transform", transform);
        element.style.opacity = String(opacity[shape]);
      });
    }

    function render(): void {
      const position = elapsed % MORPH_TOTAL_MS;
      let index = 0;
      let accumulated = 0;
      while (
        index < MORPH_DURATIONS_MS.length - 1 &&
        position > accumulated + MORPH_DURATIONS_MS[index]
      ) {
        accumulated += MORPH_DURATIONS_MS[index];
        index += 1;
      }
      const progress = (position - accumulated) / MORPH_DURATIONS_MS[index];
      const from = MORPH_FRAMES[index];
      const to = MORPH_FRAMES[(index + 1) % MORPH_FRAMES.length];
      const eased = easeInOutCubic(progress);

      const opacity: Record<MorphShape, number> = { db: 0, spark: 0, dot: 0 };
      if (from.shape === to.shape) {
        opacity[from.shape] = 1;
      } else {
        opacity[from.shape] = 1 - eased;
        opacity[to.shape] = eased;
      }
      applyFrame(
        lerp(from.scale, to.scale, eased),
        lerp(from.rotation, to.rotation, eased),
        mixColor(colors[index], colors[(index + 1) % MORPH_FRAMES.length], progress),
        opacity,
      );
    }

    function tick(now: number): void {
      if (lastTimestamp === null) {
        lastTimestamp = now;
      }
      elapsed += now - lastTimestamp;
      lastTimestamp = now;
      render();
      animationFrame = requestAnimationFrame(tick);
    }

    render();
    animationFrame = requestAnimationFrame(tick);
    return () => {
      themeObserver.disconnect();
      cancelAnimationFrame(animationFrame);
    };
  }, [animate]);

  return (
    <svg
      aria-hidden
      className="chat-morph-loader"
      height={size}
      ref={svgRef}
      viewBox="-60 -60 120 120"
      width={size}
    >
      <g className="chat-morph-shape" ref={dbRef} style={{ opacity: 1 }}>
        <path
          className="chat-morph-fill"
          d="M-22,-22 A22,8 0 0 1 22,-22 L22,22 A22,8 0 0 1 -22,22 Z"
        />
        <ellipse className="chat-morph-fill" cx="0" cy="-22" rx="22" ry="8" />
        <path className="chat-morph-line" d="M-22,-6 A22,8 0 0 0 22,-6" />
        <path className="chat-morph-line" d="M-22,8 A22,8 0 0 0 22,8" />
      </g>
      <g className="chat-morph-shape" ref={sparkRef} style={{ opacity: 0 }}>
        <path
          className="chat-morph-fill"
          d="M0,-26 Q0,0 26,0 Q0,0 0,26 Q0,0 -26,0 Q0,0 0,-26 Z"
        />
      </g>
      <g className="chat-morph-shape" ref={dotRef} style={{ opacity: 0 }}>
        <circle className="chat-morph-fill" r="15" />
      </g>
    </svg>
  );
}
