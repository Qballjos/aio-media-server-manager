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

/**
 * Top 10 rail: the largest rank-and-poster pair that fits the height H, and how many whole pairs fit the width W.
 * `pad` is the rail's left inset and `gap` the space after each pair. `clip` is the rail's visible width: the left
 * inset plus whole pairs including their gaps. The rail's right edge is that clip, so the next pair starts exactly
 * at the edge and nothing of it shows.
 */
export function topPairFit(W, H, { pad = 16, gap = 5.6, maxNum = 144 } = {}) {
  if (!(W > 0) || !(H > 0)) return null
  const hMax = H - 16
  const avail = W - pad * 2 + gap
  const numOf = (h) => Math.min(0.46 * h, maxNum)
  const itemW = (h) => 0.62 * numOf(h) + (h * 2) / 3 + gap
  const widest = (n) => {
    let lo = 0
    let hi = 1000
    for (let i = 0; i < 40; i += 1) {
      const mid = (lo + hi) / 2
      if (n * itemW(mid) <= avail) lo = mid
      else hi = mid
    }
    return lo
  }
  for (let n = 2; n <= 30; n += 1) {
    const h = widest(n)
    if (h <= hMax) return { h, num: numOf(h), pairs: n, clip: pad + n * itemW(h) }
  }
  return null
}
