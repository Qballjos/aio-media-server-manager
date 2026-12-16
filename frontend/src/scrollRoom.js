/** Whether less than one screen is left to scroll, down a list or along a row. */
export function nearEnd(el, row) {
  const [size, at, view] = row
    ? [el.scrollWidth, el.scrollLeft, el.clientWidth]
    : [el.scrollHeight, el.scrollTop, el.clientHeight]
  return size - at - view <= view
}
