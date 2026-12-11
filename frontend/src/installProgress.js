/** Install stages shown in the progress bar, and the percent range each one covers. */
export const INSTALL_STAGES = ['Prepare', 'Download', 'Install', 'Start', 'Set up']
export const INSTALL_BOUNDS = [0, 10, 50, 65, 80, 100]

const STEPS = [
  [/^Waiting to start|^Preparing/i, 4],
  [/^Finding release/i, 8],
  [/^Downloading .*source/i, 14],
  [/^Downloading package/i, 12],
  [/^Extracting/i, 52],
  [/^Setting file permissions/i, 58],
  [/^Installing binary|^Preparing .*package manager|^Installing .*dependencies/i, 60],
  [/^Building/i, 62],
  [/^Starting/i, 68],
  [/^Waiting for application/i, 72],
  [/^Reading connection/i, 76],
  [/^Configuring AIO login/i, 82],
  [/^Shared setup/i, 90],
  [/^Waiting for shared setup|^Retrying/i, 86],
]

/** Percent for an install job, from its status and message: a stage estimate that reaches 100 when the job is done. */
export function installProgressFor(job) {
  const status = job?.status || ''
  if (['started', 'already_installed', 'updated'].includes(status)) return 100
  const message = job?.message || ''
  const bytes = message.match(/^Downloading:\s*([\d.]+) MB of ([\d.]+) MB/)
  if (bytes && Number(bytes[2]) > 0) {
    return Math.round(10 + 40 * Math.min(1, Number(bytes[1]) / Number(bytes[2])))
  }
  const hit = STEPS.find(([pattern]) => pattern.test(message))
  return hit ? hit[1] : status === 'configuring' ? 68 : 4
}

/** The UpdateProgress state for a job status. */
export function progressState(status) {
  if (status === 'queued') return 'queued'
  if (['started', 'already_installed', 'updated'].includes(status)) return 'done'
  if (status === 'restart_required') return 'stopped'
  if (['failed', 'rolled_back', 'rollback_failed'].includes(status)) return 'failed'
  return 'running'
}
