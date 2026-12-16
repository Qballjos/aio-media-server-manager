/** Pure helpers: the Cinema header takes the greeting and search over from the Home grid. */
export function withoutIds(layout, ids) {
  return layout.filter((item) => !ids.includes(item.id))
}

const overlaps = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h

/** What the grid changed, with the skipped widgets back at their saved places. */
export function restoreIds(changed, original, ids) {
  const kept = original.filter((item) => ids.includes(item.id))
  let next = withoutIds(changed, ids)
  for (;;) {
    let from = Infinity
    let by = 0
    for (const item of next)
      for (const fixed of kept)
        if (overlaps(item, fixed)) {
          from = Math.min(from, item.y)
          by = Math.max(by, fixed.y + fixed.h - item.y)
        }
    if (!by) return [...kept, ...next]
    next = next.map((item) => (item.y >= from ? { ...item, y: item.y + by } : item))
  }
}
