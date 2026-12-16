/** One piece of template that can be shown in two places. Put ``Define`` above every ``Reuse``. */
export function reusableTemplate() {
  let render
  const Define = (_, { slots }) => {
    render = slots.default
    return null
  }
  const Reuse = () => render?.()
  return [Define, Reuse]
}
