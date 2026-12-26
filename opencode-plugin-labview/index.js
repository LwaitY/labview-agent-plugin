/**
 * opencode-plugin-labview — OpenCode (V2 plugin API) 适配器。
 *
 * 不复制任何工具逻辑：直接复用同级 dsh-plugin-labview 包导出的
 * buildToolDefinitions（11 个 lv_* + 7 个 lvc_*，都是 JSON Schema + execute）和
 * skills/ 下的 6 个 labview-* 技能，通过 OpenCode 的 tool/skill transform 注册。
 *
 * 默认导出是一个普通对象 { id, setup }，与 ponytail 一样同时兼容 OpenCode V2
 * 插件加载器，不需要在插件目录里安装 @opencode/plugin 依赖。
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { buildToolDefinitions } from '../dsh-plugin-labview/index.js'
import { buildToolDefinitions as buildCoreToolDefinitions } from '../dsh-plugin-labview/core/index.js'
import { parseFrontmatter } from '../dsh-plugin-labview/skills.js'

export const id = 'labview'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const DEFAULT_SKILLS_DIR = path.resolve(HERE, '..', 'dsh-plugin-labview', 'skills')

/** 读 skills/<name>/SKILL.md，输出 OpenCode ctx.skill.transform 需要的 Skill.Info。 */
export function readSkills(dir = DEFAULT_SKILLS_DIR) {
  let entries = []
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true })
  } catch {
    return []
  }
  const out = []
  for (const entry of entries) {
    if (!entry.isDirectory()) continue
    const file = path.join(dir, entry.name, 'SKILL.md')
    let text
    try {
      text = fs.readFileSync(file, 'utf8')
    } catch {
      continue
    }
    const { data, body } = parseFrontmatter(text)
    if (!data.description) continue
    out.push({
      id: entry.name,
      name: data.name || entry.name,
      description: data.description,
      path: file,
      content: body
    })
  }
  out.sort((a, b) => a.id.localeCompare(b.id))
  return out
}

export default {
  id,
  async setup(ctx) {
    const options = ctx.options || {}
    const tools = [...buildToolDefinitions(options), ...buildCoreToolDefinitions(options)]

    await ctx.tool.transform((editor) => {
      for (const def of tools) {
        editor.add({
          name: def.name,
          description: def.description,
          input: def.parameters,
          execute: async (input) => {
            const value = await def.execute(input || {}, {})
            return { content: JSON.stringify(value) }
          }
        })
      }
    })

    const skills = readSkills()
    if (skills.length) {
      await ctx.skill.transform((editor) => {
        for (const skill of skills) editor.add(skill)
      })
    }
  }
}
