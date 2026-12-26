/**
 * 离线自检：不需要 OpenCode/LabVIEW，只模拟 ctx.tool.transform / ctx.skill.transform。
 * 运行：node opencode-plugin-labview/check.mjs
 */
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import plugin, { id, readSkills } from './index.js'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const pluginPkg = JSON.parse(fs.readFileSync(path.join(HERE, '..', 'dsh-plugin-labview', 'package.json'), 'utf8'))

assert.equal(id, 'labview')
assert.equal(plugin.id, 'labview')

const tools = new Map()
const skills = new Map()
const ctx = {
  options: {},
  tool: {
    transform: async (cb) => {
      cb({
        add: (tool) => tools.set(tool.name, tool)
      })
    }
  },
  skill: {
    transform: async (cb) => {
      cb({
        add: (skill) => skills.set(skill.id, skill)
      })
    }
  }
}

await plugin.setup(ctx)

const expectedTools = [
  'lv_status', 'lv_generate', 'lv_open', 'lv_run', 'lv_read', 'lv_set',
  'lv_flow', 'lv_aixml', 'lv_plan', 'lv_regress', 'lv_doctor',
  'lvc_status', 'lvc_open', 'lvc_run', 'lvc_read', 'lvc_set', 'lvc_gate', 'lvc_dialogs'
]
// 精确相等：同级插件新增/删除工具时这里会失败，提醒同步适配器与文档
assert.deepEqual([...tools.keys()].sort(), [...expectedTools].sort(), '工具清单与 dsh-plugin-labview 不一致')
for (const name of expectedTools) {
  const tool = tools.get(name)
  assert.ok(tool, `缺少工具 ${name}`)
  assert.equal(tool.input?.type, 'object', `${name} 的 input 必须是 JSON Schema object`)
  assert.equal(typeof tool.description, 'string')
  assert.ok(tool.description.length > 0)
  assert.equal(typeof tool.execute, 'function')
}

const expectedSkills = [
  'labview-interop', 'labview-nl-orchestrate', 'labview-template-extract',
  'labview-verify', 'labview-vi-heap', 'labview-vi-read-modify'
]
assert.deepEqual([...skills.keys()].sort(), expectedSkills)
for (const skill of skills.values()) {
  assert.equal(skill.name, skill.id)
  assert.ok(skill.description.length > 0)
  assert.ok(skill.content.length > 0)
  assert.ok(skill.path.endsWith('SKILL.md'))
}
assert.equal(readSkills().length, 6)

// 真调一个离线工具，确认 execute 返回 OpenCode 需要的 { content: string }
const result = await tools.get('lv_doctor').execute({}, {})
assert.equal(typeof result.content, 'string')
const doctor = JSON.parse(result.content)
assert.equal(typeof doctor.ok, 'boolean')
assert.ok(Array.isArray(doctor.problems))

console.log(
  `OPENCODE_PLUGIN_CHECK=PASS tools=${tools.size} skills=${skills.size} doctor.ok=${doctor.ok} problems=${doctor.problems.length} dshPlugin=${pluginPkg.version}`
)
