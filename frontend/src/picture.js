/** The one thing Cinema takes from a picture, its hue, and when the header may roll. */

const BINS = 24

function linear(channel) {
  const value = channel / 255
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
}

/** Hue (OKLCH degrees) of the most colourful part of RGBA pixels, or null for a picture without colour. */
export function hueFromPixels(rgba) {
  const bins = new Array(BINS).fill(0)
  for (let i = 0; i < rgba.length; i += 4) {
    const [r, g, b] = [linear(rgba[i]), linear(rgba[i + 1]), linear(rgba[i + 2])]
    const l = Math.cbrt(0.4122 * r + 0.5363 * g + 0.0514 * b)
    const m = Math.cbrt(0.2119 * r + 0.6807 * g + 0.1074 * b)
    const s = Math.cbrt(0.0883 * r + 0.2817 * g + 0.63 * b)
    const x = 1.978 * l - 2.4286 * m + 0.4506 * s
    const y = 0.0259 * l + 0.7828 * m - 0.8087 * s
    const hue = ((Math.atan2(y, x) * 180) / Math.PI + 360) % 360
    bins[Math.floor(hue / (360 / BINS)) % BINS] += x * x + y * y
  }
  const best = Math.max(...bins)
  // Chroma squared per pixel: under this the picture is grey and any hue would be noise.
  if (best / (rgba.length / 4) < 0.0004) return null
  return (bins.indexOf(best) + 0.5) * (360 / BINS)
}

/** The value for ``to`` closest to ``from``, so a transition never goes the long way round. */
export function shortestHue(from, to) {
  return from + ((((to - from) % 360) + 540) % 360) - 180
}

export function shouldRoll({ count, reducedMotion, hidden, held }) {
  return count > 1 && !reducedMotion && !hidden && !held
}

/** The hue of a picture on this appliance, or null when it cannot be read. */
export async function hueOfImage(url) {
  try {
    const image = new Image()
    image.src = url
    await image.decode()
    const canvas = document.createElement('canvas')
    canvas.width = 64
    canvas.height = 36
    const context = canvas.getContext('2d', { willReadFrequently: true })
    context.drawImage(image, 0, 0, 64, 36)
    return hueFromPixels(context.getImageData(0, 0, 64, 36).data)
  } catch (_) {
    return null
  }
}
