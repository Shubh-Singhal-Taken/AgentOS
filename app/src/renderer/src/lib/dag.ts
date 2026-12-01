/**
 * Layered layout for a plan graph. Column 0 is the Supervisor; a step sits one column right of its deepest
 * dependency, so each column is a wave of steps that can run at the same time.
 */
import type { PlanStep } from '../../../shared/api'

export const NODE_W = 216
export const NODE_H = 64
const COL_GAP = 56
const ROW_GAP = 20
const PAD = 16
export const SUPERVISOR = '__supervisor__'

export interface DagNode {
  key: string
  step: PlanStep | null // null for the Supervisor
  column: number
  x: number
  y: number
}

export interface DagEdge {
  from: DagNode
  to: DagNode
  fromSupervisor: boolean
}

export interface DagLayout {
  nodes: DagNode[]
  edges: DagEdge[]
  width: number
  height: number
  waves: string[][]
}

function depths(steps: PlanStep[]): Map<string, number> {
  const byKey = new Map(steps.map((s) => [s.key, s]))
  const memo = new Map<string, number>()
  const visit = (key: string, trail: Set<string>): number => {
    const known = memo.get(key)
    if (known !== undefined) return known
    const step = byKey.get(key)
    if (!step || trail.has(key)) return 0 // unknown or cyclic dependency: validation prevents both
    const nextTrail = new Set(trail).add(key)
    const deps = step.depends_on.filter((d) => byKey.has(d))
    const depth = deps.length === 0 ? 0 : 1 + Math.max(...deps.map((d) => visit(d, nextTrail)))
    memo.set(key, depth)
    return depth
  }
  for (const step of steps) visit(step.key, new Set())
  return memo
}

export function layoutDag(steps: PlanStep[]): DagLayout {
  const depthOf = depths(steps)
  const waves: string[][] = []
  for (const step of steps) {
    const depth = depthOf.get(step.key) ?? 0
    waves[depth] = [...(waves[depth] ?? []), step.key]
  }
  const filled = Array.from(waves, (wave) => wave ?? [])
  const columns = [[SUPERVISOR], ...filled]
  const tallest = Math.max(1, ...columns.map((c) => c.length))
  const height = PAD * 2 + tallest * NODE_H + (tallest - 1) * ROW_GAP
  const width = PAD * 2 + columns.length * NODE_W + (columns.length - 1) * COL_GAP
  const byKey = new Map(steps.map((s) => [s.key, s]))

  const nodes: DagNode[] = columns.flatMap((column, index) => {
    const blockHeight = column.length * NODE_H + (column.length - 1) * ROW_GAP
    const top = (height - blockHeight) / 2
    return column.map((key, row) => ({
      key,
      step: byKey.get(key) ?? null,
      column: index,
      x: PAD + index * (NODE_W + COL_GAP),
      y: top + row * (NODE_H + ROW_GAP)
    }))
  })
  const nodeOf = new Map(nodes.map((n) => [n.key, n]))
  const supervisor = nodes[0]
  const edges: DagEdge[] = []
  for (const node of nodes) {
    if (!node.step) continue
    const deps = node.step.depends_on.flatMap((d) => {
      const from = nodeOf.get(d)
      return from ? [from] : []
    })
    if (deps.length === 0) edges.push({ from: supervisor, to: node, fromSupervisor: true })
    for (const from of deps) edges.push({ from, to: node, fromSupervisor: false })
  }
  return { nodes, edges, width, height, waves: filled.filter((wave) => wave.length > 0) }
}

export function edgePath(edge: DagEdge): string {
  const x1 = edge.from.x + NODE_W
  const y1 = edge.from.y + NODE_H / 2
  const x2 = edge.to.x - 4
  const y2 = edge.to.y + NODE_H / 2
  const bend = Math.max(24, (x2 - x1) / 2)
  return `M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}`
}
