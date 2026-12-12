/**
 * Whole-tile sizing for Home's scrolling art: no tile is ever cut at the edge of its box at rest.
 * No Vue in here, so node:test can load it.
 */

/**
 * Rows of 2:3 tiles that fill a W x H box exactly: the row count is the one nearest `ideal` px, the row height then
 * takes the rest of H, and the tiles centre across W. Returns null for an empty box.
 */
export function tileGridFit(W, H, { ideal = 150, gap = 8 } = {}) {
  if (!(W > 0) || !(H > 0)) return null
  const rows = Math.max(1, Math.round((H + gap) / (ideal + gap)))
  const rowH = (H - gap * (rows - 1)) / rows
  const tileW = Math.min(W, (rowH * 2) / 3)
  const cols = Math.max(1, Math.floor((W + gap) / (tileW + gap)))
  return { cols, rowH, tileW, rows, gap }
}

/** How many stacked items of `itemH` px (with `gap` between them) fit in `available` px. */
export function stackFit(available, itemH, gap = 0) {
  if (!(itemH > 0) || !(available > 0)) return 0
  return Math.max(0, Math.floor((available + gap) / (itemH + gap)))
}
