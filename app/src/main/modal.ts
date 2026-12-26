/**
 * Tracks whether a native dialog (an approval confirmation) is open. The overlay hides itself when it loses focus,
 * but a native dialog takes focus too; hiding then would pull the dialog's parent away mid-decision.
 */
let depth = 0

export async function duringModal<T>(show: () => Promise<T>): Promise<T> {
  depth += 1
  try {
    return await show()
  } finally {
    depth -= 1
  }
}

export function modalOpen(): boolean {
  return depth > 0
}
