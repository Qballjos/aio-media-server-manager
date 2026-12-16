/** What the Cinema status strip shows, from the data Home already has. */
export function cinemaStatus({ playing = [], storage = [], downloads = [], apps = [] }) {
  const full = storage[0]
  return {
    playing: playing[0] || null,
    more: Math.max(0, playing.length - 1),
    downloads: downloads.length,
    free: full ? { bytes: full.free, percent: full.percent } : null,
    up: apps.filter((app) => app.state === 'running').length,
    total: apps.length,
  }
}
