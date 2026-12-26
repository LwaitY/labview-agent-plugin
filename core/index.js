/**
 * dsh-plugin-labview-core — 可迁移的 LabVIEW 真机插件（自包含）
 *
 * 只做「上机就能验」的事：状态、打开、运行、读写、加载门禁、弹窗清理。
 * 依赖全在包内：lib/lvcore.py（32 位 cscript 驱动）+ lib/lv_dialogs.py。
 * 不依赖任何外部仓库、不依赖 lv_ir、不启动 LabVIEW（只挂已有实例）。
 *
 * 可选增强：把环境变量 LV_VI_IR_DIR 指向某个含 vi_ir.py 的目录，
 * lvc_read 就能在只给 VI 路径时自动列出控件清单/连接器/框图。
 *
 * 产物位置：插件的临时 VBS、结果文件、运行锁都落在 <工作区>/.labview/，
 * 不写工作区根目录。要用别的目录就设配置项 `home` 或环境变量 LVCORE_HOME。
 */
import fs from 'node:fs'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const CORE = path.join(HERE, 'lib', 'lvcore.py')

export const name = 'labview-core'
export const inject = ['tools']

const DEFAULTS = {
  python: 'python',
  timeoutMs: 300000,
  home: ''
}

let _pythonCache = null

function cfgOf(config) {
  return { ...DEFAULTS, ...(config || {}) }
}

/** 插件产物目录：配置 home → 环境变量 LVCORE_HOME → <工作区>/.labview。 */
function homeOf(cfg) {
  const chosen = cfg.home || process.env.LVCORE_HOME || path.join(process.cwd(), '.labview')
  return path.resolve(chosen)
}

/** 找个能跑的解释器：LV_PY → 配置 → python → py -3。只当壳，真正的 COM 是 32 位 cscript。 */
function pythonOf(cfg) {
  if (_pythonCache) return _pythonCache
  const candidates = [[process.env.LV_PY, []], [cfg.python, []], ['python', []], ['py', ['-3']]]
  for (const [exe, prefix] of candidates) {
    if (!exe) continue
    const done = spawnSync(exe, [...prefix, '-c', 'import sys;print(sys.version_info[0])'], {
      encoding: 'utf8',
      timeout: 30000,
      windowsHide: true
    })
    if (!done.error && done.status === 0 && (done.stdout || '').trim().startsWith('3')) {
      _pythonCache = { exe, prefix, version: (done.stdout || '').trim() }
      return _pythonCache
    }
  }
  _pythonCache = { exe: cfg.python || 'python', prefix: [], version: null }
  return _pythonCache
}

/** 跑一条核心命令，永不 throw：模型需要的是失败文本，不是堆栈。 */
function runCore(cfg, args, extra = {}) {
  const py = pythonOf(cfg)
  const done = spawnSync(py.exe, [...py.prefix, '-X', 'utf8', CORE, ...args], {
    cwd: extra.cwd || HERE,
    encoding: 'utf8',
    timeout: extra.timeoutMs || cfg.timeoutMs,
    env: {
      ...process.env,
      LVCORE_HOME: extra.home || homeOf(cfg),
      PYTHONUTF8: '1',
      PYTHONIOENCODING: 'utf-8'
    },
    windowsHide: true
  })
  return {
    ok: !done.error && done.status === 0,
    code: done.status,
    stdout: (done.stdout || '').trim(),
    stderr: (done.stderr || '').trim(),
    spawnError: done.error ? String(done.error.message || done.error) : null
  }
}

/** --json 的解析：只认 stdout 里最后一段能解析的 JSON 对象。 */
function asJson(done) {
  const text = done.stdout || ''
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] !== '{') continue
    try {
      return JSON.parse(text.slice(i))
    } catch {
      // 继续往后找下一个 '{'
    }
  }
  return null
}

function call(cfg, args, extra = {}) {
  const done = runCore(cfg, [...args, '--json'], extra)
  const payload = asJson(done)
  if (payload) return payload
  return {
    ok: false,
    exit_code: done.code,
    stdout_tail: tail(done.stdout),
    stderr_tail: tail(done.stderr, 2000),
    spawnError: done.spawnError
  }
}

function tail(text, n = 4000) {
  if (!text) return ''
  return text.length > n ? '…' + text.slice(-n) : text
}

function viAbs(vi) {
  return path.isAbsolute(vi) ? vi : path.resolve(process.cwd(), vi)
}

function tool(spec) {
  const properties = {}
  const required = []
  for (const [key, param] of Object.entries(spec.params || {})) {
    const { required: isRequired, ...rest } = param
    properties[key] = rest
    if (isRequired) required.push(key)
  }
  const parameters = { type: 'object', properties }
  if (required.length) parameters.required = required
  return {
    name: spec.name,
    description: spec.description,
    parameters,
    output: {
      schema: { type: 'object', additionalProperties: true },
      // 紧凑 JSON：只去掉缩进/换行空白，字段与值原样保留（省 ~10–20% 回传体积）。
      render: (args, value) => [{ type: 'text', text: JSON.stringify(value) }]
    },
    execute: async (args, exec) => spec.execute(args || {}, exec)
  }
}

function buildTools(cfg) {
  return [
    tool({
      name: 'lvc_status',
      description:
        'Check the LabVIEW side of this machine: is the process running, is the 32-bit COM bridge alive, what version. ' +
        'Call this first — everything else fails at the COM layer when LabVIEW is closed.',
      execute: async () => call(cfg, ['probe'])
    }),
    tool({
      name: 'lvc_open',
      description: 'Load a .vi into the running LabVIEW and report its path and name. Does not run it. Fails with the exact LabVIEW error code when the VI is broken.',
      params: { vi: { type: 'string', description: '绝对路径（也接受相对当前目录）', required: true } },
      execute: async (args) => {
        if (!args.vi) return { ok: false, error: { message: '缺少 vi' } }
        return call(cfg, ['load', '--vi', viAbs(args.vi)])
      }
    }),
    tool({
      name: 'lvc_run',
      description: 'Set front-panel inputs, run the VI once, then read outputs. Returns the values it read plus the LabVIEW error code on failure.',
      params: {
        vi: { type: 'string', description: 'VI 路径', required: true },
        set: { type: 'object', description: '输入控件标签 → 值，例如 {"输入A": 3, "输入B": 5}' },
        get: { type: 'array', items: { type: 'string' }, description: '运行后要读的标签，例如 ["结果"]' }
      },
      execute: async (args) => {
        if (!args.vi) return { ok: false, error: { message: '缺少 vi' } }
        const argv = ['run', '--vi', viAbs(args.vi)]
        for (const [k, v] of Object.entries(args.set || {})) {
          argv.push('--set', `${k}=${JSON.stringify(v)}`)
        }
        for (const g of args.get || []) argv.push('--get', String(g))
        return call(cfg, argv)
      }
    }),
    tool({
      name: 'lvc_read',
      description:
        'Read front-panel values without running the VI. Pass labels (["输入A","结果"]) — that path needs nothing but the 32-bit bridge. ' +
        'Without labels it tries an offline IR reader (LV_VI_IR_DIR) to enumerate controls, connector pane and block diagram.',
      params: {
        vi: { type: 'string', description: 'VI 路径', required: true },
        labels: { type: 'array', items: { type: 'string' }, description: '控件标签；不给就尝试离线 IR' },
        diagram: { type: 'boolean', description: 'true = 附带框图拓扑（需要离线 IR）' }
      },
      execute: async (args) => {
        if (!args.vi) return { ok: false, error: { message: '缺少 vi' } }
        const argv = ['panel', '--vi', viAbs(args.vi)]
        if (args.labels && args.labels.length) argv.push('--labels', args.labels.join(','))
        if (args.diagram) argv.push('--diagram')
        return call(cfg, argv)
      }
    }),
    tool({
      name: 'lvc_set',
      description: 'Write one front-panel control, then read it back to prove it took.',
      params: {
        vi: { type: 'string', description: 'VI 路径', required: true },
        label: { type: 'string', description: '控件标签', required: true },
        value: { description: '值（数字/布尔/字符串/数组）', required: true }
      },
      execute: async (args) => {
        if (!args.vi || !args.label) return { ok: false, error: { message: '缺少 vi 或 label' } }
        return call(cfg, [
          'run',
          '--vi',
          viAbs(args.vi),
          '--set',
          `${args.label}=${JSON.stringify(args.value)}`,
          '--get',
          String(args.label)
        ])
      }
    }),
    tool({
      name: 'lvc_gate',
      description:
        'Load gate: try to load one VI or every .vi in a directory and report LOAD_OK / LOAD_FAIL code=N per file. ' +
        'This is the cheapest real-machine check that a file is not garbage.',
      params: {
        vi: { type: 'string', description: '单个 VI 路径' },
        dir: { type: 'string', description: '目录（取其中的 *.vi）' }
      },
      execute: async (args) => {
        if (!args.vi && !args.dir) return { ok: false, error: { message: '给 vi 或 dir' } }
        const argv = ['gate']
        if (args.vi) argv.push('--vi', viAbs(args.vi))
        if (args.dir) argv.push('--dir', viAbs(args.dir))
        return call(cfg, argv, { timeoutMs: 600000 })
      }
    }),
    tool({
      name: 'lvc_dialogs',
      description:
        'List the modal dialogs LabVIEW is showing right now (that is where "error 8 creating temporary LVSB resource file" shows up). ' +
        'Read-only: this tool does not click them away.',
      execute: async () => call(cfg, ['dialogs'])
    })
  ]
}

export function buildToolDefinitions(config) {
  return buildTools(cfgOf(config))
}

export function apply(ctx, config) {
  const cfg = cfgOf(config)
  for (const def of buildTools(cfg)) {
    ctx.tools.register(def)
  }
}

export { CORE, pythonOf }
