/**
 * Turns PDF.js's text content into positions as fractions of the page, top left first. Pure: the
 * matrix maths is done here, so no PDF.js import is needed and the test runner can load it.
 */
import type { TextItem } from "./highlight";

/** What PDF.js gives per run of text (the fields used here). */
export interface RawItem {
  str?: string;
  /** [a, b, c, d, e, f]: the text's own matrix, in PDF units. */
  transform?: number[];
  width?: number;
}

export interface Viewport {
  width: number;
  height: number;
  /** PDF units to viewport units, including the page's rotation and crop. */
  transform: number[];
}

const multiply = (m: number[], n: number[]) => [
  m[0] * n[0] + m[2] * n[1],
  m[1] * n[0] + m[3] * n[1],
  m[0] * n[2] + m[2] * n[3],
  m[1] * n[2] + m[3] * n[3],
  m[0] * n[4] + m[2] * n[5] + m[4],
  m[1] * n[4] + m[3] * n[5] + m[5],
];

/** `viewport` must be the page's at scale 1. Sideways text (arXiv's margin stamp) is left out. */
export function textItems(raw: RawItem[], viewport: Viewport): TextItem[] {
  return raw.flatMap((item) => {
    if (!item.str?.trim() || !item.transform) return [];
    const [a, b, c, d, x, y] = multiply(viewport.transform, item.transform);
    if (Math.abs(b) > Math.abs(a) * 0.1) return [];
    const size = Math.hypot(c, d);
    return [
      {
        str: item.str,
        x0: x / viewport.width,
        x1: (x + (item.width ?? 0)) / viewport.width,
        // `y` is the baseline: most of a line is above it, descenders below.
        y0: (y - size * 0.85) / viewport.height,
        y1: (y + size * 0.25) / viewport.height,
      },
    ];
  });
}
