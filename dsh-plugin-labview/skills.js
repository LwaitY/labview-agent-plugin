/**
 * dsh-plugin-labview — bundled skill provider.
 *
 * Registers the six labview-* skills that ship inside this package (skills/<name>/SKILL.md)
 * with the DSH skills service, so a fresh install immediately gives other agents the
 * LabVIEW working knowledge (AIXML, vi_ir/vi_flow, verification, interop, ...)
 * without copying anything into ~/.dsh/skills by hand.
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const SKILLS_DIR = path.join(HERE, 'skills')
const PROVIDER_NAME = 'labview-bundled'
// BUNDLED_SKILL_RANK in @deepseek-ai/dsh-skill (kept as a literal so we need no DSH import).
const RANK = 600

export const name = 'labview-skills'
export const inject = ['skills']

function unquote(s) {
  if (typeof s !== 'string') return ''
  const t = s.trim()
  if (t.length >= 2 && t.startsWith("'") && t.endsWith("'")) return t.slice(1, -1).replace(/''/g, "'")
  if (t.length >= 2 && t.startsWith('"') && t.endsWith('"')) return t.slice(1, -1).replace(/\\"/g, '"')
  return t
}

/** Parse the tiny YAML frontmatter these skills use (single-line key: value pairs). */
export function parseFrontmatter(text) {
  const m = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/.exec(text)
  if (!m) return { data: {}, body: text }
  const data = {}
  for (const line of m[1].split(/\r?\n/)) {
    const kv = /^([A-Za-z0-9_-]+):\s*(.*)$/.exec(line)
    if (!kv) continue
    data[kv[1]] = unquote(kv[2])
  }
  return { data, body: m[2].replace(/^\r?\n/, '') }
}

function loadSkills() {
  let entries = []
  try {
    entries = fs.readdirSync(SKILLS_DIR, { withFileTypes: true })
  } catch {
    return []
  }
  const out = []
  for (const e of entries) {
    if (!e.isDirectory()) continue
    const dir = path.join(SKILLS_DIR, e.name)
    const file = path.join(dir, 'SKILL.md')
    let text
    try {
      text = fs.readFileSync(file, 'utf8')
    } catch {
      continue
    }
    const { data, body } = parseFrontmatter(text)
    const nm = data.name || e.name
    const description = data.description || ''
    if (!nm || !description) continue
    out.push({ name: nm, description, content: body, dir, file })
  }
  out.sort((a, b) => a.name.localeCompare(b.name))
  return out
}

export function apply(ctx) {
  const skills = loadSkills()
  if (!skills.length) return
  const byName = new Map(skills.map((s) => [s.name, s]))
  const candidates = skills.map((s) => ({
    name: s.name,
    description: s.description,
    invocation: { modelInvocable: true, userInvocable: true },
    provider: PROVIDER_NAME,
    source: 'bundled',
    resourceBase: { kind: 'directory', path: s.dir },
    rank: RANK,
    locator: s.file
  }))
  const provider = {
    name: PROVIDER_NAME,
    list: () => Promise.resolve(candidates),
    get: async (candidate) => {
      const s = byName.get(candidate?.name) || skills.find((x) => x.file === candidate?.locator)
      if (!s) return undefined
      return {
        name: s.name,
        description: s.description,
        invocation: { modelInvocable: true, userInvocable: true },
        provider: PROVIDER_NAME,
        source: 'bundled',
        resourceBase: { kind: 'directory', path: s.dir },
        content: s.content
      }
    }
  }
  ctx.skills.registerProvider(() => provider)
}

/** Exported for offline self-checks (no DSH runtime needed). */
export function listBundledSkills() {
  return loadSkills().map(({ name: n, description }) => ({ name: n, description }))
}
