/*!
 * dsh-plugin-labview — Host half.
 *
 * Registers tools that let a DSH session drive LabVIEW on this machine:
 *
 *   lv_status    is LabVIEW running / COM attached / version
 *   lv_generate  one Chinese or English sentence -> a real .vi on disk (no LabVIEW needed)
 *   lv_open      load a .vi into the running LabVIEW
 *   lv_run       run a .vi (waits) and read its front panel
 *   lv_read      read every front-panel control of a .vi
 *   lv_set       write one control, then read it back
 *   lv_flow      read / modify / verify an existing VI (vi_flow pipeline)
 *   lv_aixml     lint / generate / export / roundtrip AIXML <-> VI (vendored composer)
 *   lv_plan      one sentence -> plan JSON preview (northstar_orchestrate + plan_validate, offline)
 *   lv_regress   run the repository's own regression suite (needs LabVIEW)
 *
 * Everything is registered inside `apply` through `ctx.effect`, so disabling the
 * bundle in Plugin Manager removes every tool. No harness file is touched: the
 * plugin only spawns the repository's own Python entry points and the COM
 * bridge in `lib/bridge.py`.
 *
 * Tool definitions are written as registry-ready objects (raw JSON Schema in
 * `parameters`) instead of going through `defineTool`, so this package needs no
 * dependency on the harness's internal packages and resolves from any directory.
 */
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const BRIDGE = path.join(HERE, 'lib', 'bridge.py')

export const name = 'labview'
export const inject = ['tools']

const DEFAULTS = {
  repoRoot: 'D:\\labviewAI',
  python: 'python',
  timeoutMs: 300000
}

let _pythonCache = null
let _repoCache = null

function cfgOf(config) {
  return { ...DEFAULTS, ...(config || {}) }
}

/** 仓库根：环境变量优先 → 配置 → 从插件目录往上找 gen/scripts/vibe.py → 默认值。 */
function repoOf(cfg) {
  if (_repoCache) return _repoCache
  const looksRight = (dir) => {
    try {
      return fs.existsSync(path.join(dir, 'gen', 'scripts', 'vibe.py'))
    } catch {
      return false
    }
  }
  const envRepo = process.env.LV_REPO_ROOT
  if (envRepo && looksRight(envRepo)) {
    _repoCache = envRepo
    return _repoCache
  }
  if (cfg.repoRoot && looksRight(cfg.repoRoot)) {
    _repoCache = cfg.repoRoot
    return _repoCache
  }
  let dir = HERE
  for (let i = 0; i < 5; i += 1) {
    if (looksRight(dir)) {
      _repoCache = dir
      return _repoCache
    }
    const up = path.dirname(dir)
    if (up === dir) break
    dir = up
  }
  // 自带 kit（从 dist 安装、不在仓库旁边时用）：<plugin>/kit/gen/scripts/vibe.py
  const kit = path.join(HERE, 'kit')
  if (looksRight(kit)) {
    _repoCache = kit
    return _repoCache
  }
  _repoCache = cfg.repoRoot || DEFAULTS.repoRoot
  return _repoCache
}

/** 找一个真能跑起来的解释器：LV_PY → 配置值 → python → py -3。结果缓存。 */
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

/** Run a command and never throw: the model needs the failure text, not a stack. */
function run(cfg, command, args, extra = {}) {
  const py = pythonOf(cfg)
  let exe = command
  let argv = args
  if (command === '__python__') {
    exe = py.exe
    argv = [...py.prefix, ...args]
  }
  const done = spawnSync(exe, argv, {
    cwd: extra.cwd || repoOf(cfg),
    encoding: 'utf8',
    timeout: extra.timeoutMs || cfg.timeoutMs,
    env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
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

/** The bridge prints one JSON object; a broken bridge still has to say why. */
function bridge(cfg, args, extra = {}) {
  const done = run(cfg, '__python__', ['-X', 'utf8', BRIDGE, ...args], extra)
  const line = done.stdout.split(/\r?\n/).filter(Boolean).pop() || ''
  let payload = null
  try {
    payload = JSON.parse(line)
  } catch {
    payload = null
  }
  if (!payload) {
    return {
      ok: false,
      error: {
        message: 'COM 桥没有返回 JSON',
        exit_code: done.code,
        stdout: done.stdout.slice(0, 2000),
        stderr: done.stderr.slice(0, 2000),
        spawnError: done.spawnError
      }
    }
  }
  return payload
}

function tail(text, n = 4000) {
  if (!text) return ''
  return text.length > n ? '…' + text.slice(-n) : text
}

function viAbs(cfg, vi) {
  return path.isAbsolute(vi) ? vi : path.resolve(repoOf(cfg), vi)
}

/** Registry-ready tool: raw JSON Schema in `parameters`, plain text render. */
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
      name: 'lv_status',
      description:
        'Report whether LabVIEW is running on this machine, whether COM/ActiveX is reachable, its version and how many VIs are in memory. ' +
        'Call this first: open/run fail with a COM error when LabVIEW is closed or ActiveX is disabled.',
      execute: async () => bridge(cfg, ['status'])
    }),
    tool({
      name: 'lv_generate',
      description:
        'Generate a LabVIEW VI from one natural-language sentence using the project in repoRoot (routes to an expression/loop/array/case/subVI/file generator) and write a real .vi under gen/out. ' +
        'Without offline it also loads and runs the VI, which needs LabVIEW open; with offline it only builds the file and reports the verdict.',
      params: {
        req: { type: 'string', description: '自然语言需求，例如「算一下 (7+3)*(7-3)」或「把 1 到 10 求和」', required: true },
        name: { type: 'string', description: '可选：产物名（ASCII，不含扩展名）。省略则自动命名' },
        offline: { type: 'boolean', description: 'true = 只生成文件、不加载不运行（不需要 LabVIEW，秒级返回）' }
      },
      execute: async (args) => {
        const req = String(args.req || '').trim()
        if (!req) return { ok: false, error: { message: '缺少 req' } }
        const argv = ['-X', 'utf8', path.join(repoOf(cfg), 'gen', 'scripts', 'vibe.py'), 'run', '--req', req]
        if (args.name) argv.push('--name', String(args.name))
        if (args.offline) argv.push('--offline')
        const done = run(cfg, '__python__', argv)
        const text = done.stdout + '\n' + done.stderr
        const pick = (key) => {
          const hit = text.match(new RegExp(key + '=([^\\s]+)'))
          return hit ? hit[1] : null
        }
        const verdict = pick('VIBE_VERDICT')
        return {
          ok: verdict === 'PASS' || Boolean(args.offline && done.code === 0),
          verdict,
          route: pick('ROUTE'),
          vi: pick('VI'),
          offline: Boolean(args.offline),
          exit_code: done.code,
          output_tail: tail(done.stdout),
          stderr_tail: tail(done.stderr)
        }
      }
    }),
    tool({
      name: 'lv_open',
      description: 'Load a .vi into the running LabVIEW and report its name and front-panel control count. Does not run it.',
      params: { vi: { type: 'string', description: 'VI 路径（绝对路径，或相对 repoRoot）', required: true } },
      execute: async (args) => {
        if (!args.vi) return { ok: false, error: { message: '缺少 vi' } }
        return bridge(cfg, ['open', '--vi', viAbs(cfg, args.vi)])
      }
    }),
    tool({
      name: 'lv_run',
      description:
        'Load and run a .vi in LabVIEW, wait for it to finish, then read every front-panel control value. ' +
        'A broken VI returns ok:false with the COM error text instead of values.',
      params: { vi: { type: 'string', description: 'VI 路径（绝对路径，或相对 repoRoot）', required: true } },
      execute: async (args) => {
        if (!args.vi) return { ok: false, error: { message: '缺少 vi' } }
        return bridge(cfg, ['run', '--vi', viAbs(cfg, args.vi)])
      }
    }),
    tool({
      name: 'lv_read',
      description: 'Read every front-panel control label and value of a .vi currently loaded in LabVIEW (loads it if needed).',
      params: { vi: { type: 'string', description: 'VI 路径（绝对路径，或相对 repoRoot）', required: true } },
      execute: async (args) => {
        if (!args.vi) return { ok: false, error: { message: '缺少 vi' } }
        return bridge(cfg, ['read', '--vi', viAbs(cfg, args.vi)])
      }
    }),
    tool({
      name: 'lv_set',
      description:
        'Write one front-panel control of a .vi, then read it back. The label must match the panel text exactly (Chinese labels included). ' +
        'Use it before lv_run to feed a test value.',
      params: {
        vi: { type: 'string', description: 'VI 路径（绝对路径，或相对 repoRoot）', required: true },
        label: { type: 'string', description: '控件标签，与前面板显示逐字一致', required: true },
        value: { type: 'string', description: '要写入的值；数字/布尔/数组按 JSON 写，例如 3.5、true、[1,2,3]', required: true }
      },
      execute: async (args) => {
        if (!args.vi || !args.label) return { ok: false, error: { message: '需要 vi 与 label' } }
        return bridge(cfg, ['set', '--vi', viAbs(cfg, args.vi), '--name', String(args.label), '--value', String(args.value)])
      }
    }),
    tool({
      name: 'lv_flow',
      description:
        'Read or modify an existing .vi through the repository vi_flow pipeline (offline IR / block-diagram topology / constants / wires / verify). ' +
        'action: prims (primitive catalog: key / semantic name / syntax / verified; no vi needed, optional search), ' +
        'read (offline, reports controls/indicators/constants/diagram), wire, unwire, rewire, add-prim, remove-prim (delete a prim node and its wires), move, set-const, run (LabVIEW needed), ' +
        'apply (batch plan JSON with optional run assertions). Edit actions always write a NEW out file and never overwrite vi; ' +
        'pass verify:true for the LOAD_OK gate. Endpoints accept descriptions like "输入A", "prim#219.in1", or semantic names like "Add.in1" / "Multiply.in2" / "Add.out"; ' +
        'add-prim key accepts a primitive key like "1050_103" or a semantic name like "Add" / "Multiply" (catalog via prims). ' +
        'run accepts set/expect like "输入A=3". ' +
        'Every call returns the JSON record printed by vi_flow (plus ok / exit_code).',
      params: {
        action: { type: 'string', description: 'prims / read / wire / unwire / rewire / add-prim / remove-prim / move / set-const / run / apply', required: true },
        vi: { type: 'string', description: 'VI 路径（绝对路径，或相对 repoRoot）；action=prims 时可省略' },
        search: { type: 'string', description: 'prims：按语义名子串过滤（如 add）' },
        node: { type: 'integer', description: 'remove-prim：要删的原语节点 uid（read --diagram 里的 prim#UID）' },
        out: { type: 'string', description: '改写输出路径（编辑动作必填；不等于 vi）' },
        verify: { type: 'boolean', description: '改完跑 LOAD_OK 门禁（需要 LabVIEW）' },
        dry_run: { type: 'boolean', description: 'wire / rewire：只解析端点不写文件' },
        from: { type: 'string', description: 'wire 起点描述；rewire：新源端点' },
        to: { type: 'string', description: 'wire 终点描述' },
        from_uid: { type: 'integer', description: 'wire 起点端子 uid（与 from 二选一）' },
        to_uid: { type: 'integer', description: 'wire 终点端子 uid（与 to 二选一）' },
        at: { type: 'string', description: 'rewire：要改接的端子' },
        signal: { type: 'integer', description: 'unwire：要删的信号 uid' },
        const_uid: { type: 'integer', description: 'set-const：常量 dco uid（read 的 constants[] 里看）' },
        value: { type: 'string', description: 'set-const：新值' },
        key: { type: 'string', description: 'add-prim：原语 key（如 1050_103）或语义名（Add / Multiply，目录见 prims）' },
        in1: { type: 'integer', description: 'add-prim：输入 1 端子 uid' },
        in2: { type: 'integer', description: 'add-prim：输入 2 端子 uid' },
        out1: { type: 'integer', description: 'add-prim：输出端子 uid' },
        position: { type: 'string', description: 'add-prim：放置坐标 x,y' },
        remove_signal: { type: 'integer', description: 'wire / add-prim：先删掉的旧信号 uid' },
        sig_uid: { type: 'integer', description: 'wire：给新线指定 signal uid' },
        plan: { type: 'string', description: 'apply：计划 JSON 路径（绝对路径或相对 repoRoot）' },
        set: { type: 'array', items: { type: 'string' }, description: 'run：设输入控件，名称=值（可多次）' },
        get: { type: 'array', items: { type: 'string' }, description: 'run：要读的输出名' },
        expect: { type: 'array', items: { type: 'string' }, description: 'run：断言 名称=期望值' },
        tol: { type: 'number', description: 'run：数值容差（默认 1e-6）' }
      },
      execute: async (args) => {
        const action = String(args.action || '').trim()
        if (!action) return { ok: false, error: { message: '缺少 action' } }
        const SPECS = {
          prims: ['search'],
          read: ['vi'],
          wire: ['vi', 'out', 'from', 'to', 'from_uid', 'to_uid', 'remove_signal', 'sig_uid', 'verify', 'dry_run'],
          unwire: ['vi', 'out', 'signal', 'verify'],
          rewire: ['vi', 'out', 'at', 'from', 'verify', 'dry_run'],
          'add-prim': ['vi', 'out', 'key', 'in1', 'in2', 'out1', 'position', 'remove_signal', 'verify'],
          'remove-prim': ['vi', 'out', 'node', 'verify'],
          move: ['vi', 'out', 'verify'],
          'set-const': ['vi', 'out', 'const_uid', 'value', 'verify'],
          run: ['vi', 'set', 'get', 'expect', 'tol'],
          apply: ['vi', 'out', 'plan', 'verify']
        }
        const allowed = SPECS[action]
        if (!allowed) return { ok: false, error: { message: '未知 action：' + action + '（可用：' + Object.keys(SPECS).join(' / ') + '）' } }
        if (action !== 'prims' && !args.vi) return { ok: false, error: { message: '缺少 vi' } }
        const flow = path.join(repoOf(cfg), 'tools', 'vi_flow.py')
        const argv = ['-X', 'utf8', flow, action]
        if (action !== 'prims') argv.push('--vi', viAbs(cfg, String(args.vi)))
        for (const key of allowed) {
          if (key === 'vi') continue
          const val = args[key]
          if (val === undefined || val === null || val === '') continue
          if (key === 'verify' || key === 'dry_run') {
            if (val) argv.push(key === 'verify' ? '--verify' : '--dry-run')
            continue
          }
          const flag = '--' + key.replace(/_/g, '-')
          if (key === 'out' || key === 'plan') {
            argv.push(flag, viAbs(cfg, String(val)))
          } else if (Array.isArray(val)) {
            for (const item of val) argv.push(flag, String(item))
          } else {
            argv.push(flag, String(val))
          }
        }
        argv.push('--json')
        const done = run(cfg, '__python__', argv, {
          timeoutMs: Math.max(cfg.timeoutMs, action === 'apply' ? 900000 : 0)
        })
        let payload = null
        try {
          payload = JSON.parse(done.stdout)
        } catch {
          payload = null
        }
        if (payload && typeof payload === 'object' && !Array.isArray(payload)) {
          return { ok: done.code === 0, exit_code: done.code, ...payload }
        }
        return {
          ok: done.code === 0,
          exit_code: done.code,
          result: payload,
          stdout_tail: tail(done.stdout, 4000),
          stderr_tail: tail(done.stderr, 2000),
          spawnError: done.spawnError
        }
      }
    }),
    tool({
      name: 'lv_aixml',
      description:
        'AIXML pipeline for LabVIEW (vendored Zuehlke/labview-mcp composer): action lint (static check an AIXML file, offline), ' +
        'generate (AIXML -> .vi offline; optional verify:true runs the LOAD_OK gate), export (.vi -> AIXML offline), ' +
        'roundtrip (.vi -> AIXML -> .vi into out), selftest (offline lint/generate/export smoke). ' +
        'verify needs LabVIEW open and an out-of-repo Python (the plugin resolves one). Returns the tool JSON plus ok / exit_code.',
      params: {
        action: { type: 'string', description: 'lint / generate / export / roundtrip / selftest', required: true },
        xml: { type: 'string', description: 'lint / generate：AIXML 文件路径（绝对路径，或相对 repoRoot）' },
        vi: { type: 'string', description: 'export / roundtrip：源 .vi 路径（绝对路径，或相对 repoRoot）' },
        out: { type: 'string', description: 'generate / export / roundtrip：输出路径' },
        verify: { type: 'boolean', description: 'generate / roundtrip：生成后在 LabVIEW 里跑 LOAD_OK 门禁' },
        new_vi: { type: 'boolean', description: 'lint：按新建 VI 检查（--new-vi）' },
        min_severity: { type: 'string', description: 'lint：--min-severity（error / warning / info）' },
        lv_version: { type: 'integer', description: 'generate / roundtrip：目标 LabVIEW 版本，默认 25' },
        default_pane: { type: 'integer', description: 'generate / roundtrip：连接器 pane pattern 覆盖' },
        validate: { type: 'boolean', description: 'generate / roundtrip：composer --validate' }
      },
      execute: async (args) => {
        const action = String(args.action || '').trim()
        const allowed = ['lint', 'generate', 'export', 'roundtrip', 'selftest']
        if (!allowed.includes(action)) return { ok: false, error: { message: '未知 action：' + action + '（可用：' + allowed.join(' / ') + '）' } }
        if ((action === 'lint' || action === 'generate') && !args.xml) return { ok: false, error: { message: '需要 xml' } }
        if ((action === 'export' || action === 'roundtrip') && !args.vi) return { ok: false, error: { message: '需要 vi' } }
        if (action === 'roundtrip' && !args.out) return { ok: false, error: { message: '需要 out' } }
        const script = path.join(repoOf(cfg), 'tools', 'aixml.py')
        const argv = ['-X', 'utf8', script, action]
        if (action === 'lint') {
          argv.push(viAbs(cfg, String(args.xml)), '--json')
          if (args.new_vi) argv.push('--new-vi')
          if (args.min_severity) argv.push('--min-severity', String(args.min_severity))
        } else if (action === 'generate') {
          argv.push('--xml', viAbs(cfg, String(args.xml)))
          if (args.out) argv.push('--out', viAbs(cfg, String(args.out)))
          if (args.verify) argv.push('--verify')
          if (args.lv_version !== undefined && args.lv_version !== null && args.lv_version !== '') argv.push('--lv-version', String(args.lv_version))
          if (args.default_pane !== undefined && args.default_pane !== null && args.default_pane !== '') argv.push('--default-pane', String(args.default_pane))
          if (args.validate) argv.push('--validate')
          argv.push('--json')
        } else if (action === 'export') {
          argv.push('--vi', viAbs(cfg, String(args.vi)))
          if (args.out) argv.push('--out', viAbs(cfg, String(args.out)))
        } else if (action === 'roundtrip') {
          argv.push('--vi', viAbs(cfg, String(args.vi)), '--out', viAbs(cfg, String(args.out)))
          if (args.verify) argv.push('--verify')
          if (args.lv_version !== undefined && args.lv_version !== null && args.lv_version !== '') argv.push('--lv-version', String(args.lv_version))
          if (args.default_pane !== undefined && args.default_pane !== null && args.default_pane !== '') argv.push('--default-pane', String(args.default_pane))
          if (args.validate) argv.push('--validate')
          argv.push('--json')
        }
        const done = run(cfg, '__python__', argv, { timeoutMs: Math.max(cfg.timeoutMs, 600000) })
        let payload = null
        try {
          payload = JSON.parse(done.stdout)
        } catch {
          payload = null
        }
        if (payload && typeof payload === 'object' && !Array.isArray(payload)) {
          return { ok: done.code === 0, exit_code: done.code, ...payload }
        }
        if (action === 'export' && done.code === 0 && done.stdout) {
          return { ok: true, exit_code: 0, aixml: done.stdout }
        }
        return {
          ok: done.code === 0,
          exit_code: done.code,
          stdout_tail: tail(done.stdout, 4000),
          stderr_tail: tail(done.stderr, 2000),
          spawnError: done.spawnError
        }
      }
    }),
    tool({
      name: 'lv_plan',
      description:
        'Preview a labview-plan/v1 plan JSON from one Chinese/English requirement sentence (offline: no LabVIEW, no COM, no LLM). ' +
        'Runs tools/northstar_orchestrate.py (deterministic intent mapping + plan assembly) and then plan_validate.py on its output. ' +
        'ok=true only means a plan preview was produced; whether it can run is in verdict/gates (blocked or pass) — the planner never claims PASS. ' +
        'validation.state is PASS/FAIL/UNAVAILABLE from the validator; exit_code mirrors the script (1 blocked, 4 validation failure).',
      params: {
        req: { type: 'string', description: '一句中文/英文需求，例如 "读 10 次电压求平均并保存成 CSV"', required: true },
        expect_csv: { type: 'string', description: '可选：期望/观测 CSV 路径（northstar compare 契约用）' },
        validate: { type: 'boolean', description: '可选：默认 true；false 时跳过 plan_validate（仅调试）' },
        plan_out: { type: 'string', description: '可选：把规范计划 JSON 写到该文件（相对仓库根）' }
      },
      execute: async (args) => {
        const script = path.join(repoOf(cfg), 'tools', 'northstar_orchestrate.py')
        const argv = ['-X', 'utf8', script, '--req', String(args.req ?? ''), '--json']
        if (args.expect_csv) argv.push('--expect-csv', String(args.expect_csv))
        if (args.validate === false) argv.push('--no-validate')
        if (args.plan_out) argv.push('--plan-out', viAbs(cfg, String(args.plan_out)))
        const done = run(cfg, '__python__', argv, { timeoutMs: Math.max(cfg.timeoutMs, 120000) })
        const lines = String(done.stdout || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
        let plan = null
        for (let i = lines.length - 1; i >= 0; i--) {
          try {
            const parsed = JSON.parse(lines[i])
            if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) { plan = parsed; break }
          } catch { /* keep looking upward */ }
        }
        if (plan) {
          const m = String(done.stderr || '').match(/VALIDATE=(PASS|FAIL|UNAVAILABLE)\s+rc=(-?\d+)/)
          return {
            ok: true,
            produced: true,
            exit_code: done.code,
            verdict: plan.verdict ?? null,
            gates: plan.gates ?? null,
            validation: m ? { state: m[1], exit_code: Number(m[2]) } : null,
            plan_out: args.plan_out ? viAbs(cfg, String(args.plan_out)) : null,
            plan,
            stderr_tail: tail(done.stderr, 1200)
          }
        }
        return {
          ok: false,
          exit_code: done.code,
          error: 'northstar_orchestrate.py 没有输出可解析的计划 JSON',
          stdout_tail: tail(done.stdout, 2000),
          stderr_tail: tail(done.stderr, 2000),
          spawnError: done.spawnError
        }
      }
    }),
    tool({
      name: 'lv_regress',
      description:
        'Run the repository regression suite (gen/scripts/batch_run.py) and report total/pass plus the failing cases. Needs LabVIEW open; ' +
        'pass only to run a single case name.',
      params: { only: { type: 'string', description: '可选：只跑这一条用例（例如 prim_add）' } },
      execute: async (args) => {
        const argv = ['-X', 'utf8', path.join(repoOf(cfg), 'gen', 'scripts', 'batch_run.py'), 'run']
        if (args.only) argv.push('--only', String(args.only))
        const done = run(cfg, '__python__', argv, { timeoutMs: Math.max(cfg.timeoutMs, 1800000) })
        const text = done.stdout + '\n' + done.stderr
        const num = (key) => {
          const hit = text.match(new RegExp(key + '=([0-9]+)'))
          return hit ? Number(hit[1]) : null
        }
        return {
          ok: done.code === 0,
          total: num('total'),
          pass: num('pass'),
          exit_code: done.code,
          output_tail: tail(done.stdout, 3000),
          stderr_tail: tail(done.stderr, 2000)
        }
      }
    }),
    tool({
      name: 'lv_doctor',
      description:
        'One call that tells you what is broken: repository found, Python usable, COM bridge present, how many generation routes the repo exposes, ' +
        'and whether LabVIEW/ActiveX is reachable. Use it right after installing, or when any lv_* tool fails in a way you do not understand.',
      execute: async () => {
        const repo = repoOf(cfg)
        const py = pythonOf(cfg)
        const vibe = path.join(repo, 'gen', 'scripts', 'vibe.py')
        const repoOk = fs.existsSync(vibe)
        let routes = null
        let routesError = null
        if (repoOk) {
          const done = run(cfg, '__python__', ['-X', 'utf8', vibe, 'list'], { timeoutMs: 120000 })
          if (done.ok) {
            routes = done.stdout.split(/\r?\n/).filter((l) => l.trim()).length
          } else {
            routesError = {
              code: done.code,
              spawnError: done.spawnError,
              tail: tail(done.stderr || done.stdout, 800)
            }
          }
        }
        const com = fs.existsSync(BRIDGE) ? bridge(cfg, ['status'], { timeoutMs: 120000 }) : null
        const problems = []
        if (!repoOk) problems.push(`repoRoot 找不到 gen/scripts/vibe.py：${repo}`)
        if (!py.version) problems.push(`没有可用的 Python 3（配置值 ${cfg.python}）`)
        if (!fs.existsSync(BRIDGE)) problems.push(`COM 桥缺失：${BRIDGE}`)
        if (routesError) problems.push('vibe.py list 跑不通，见 routes_error')
        if (com && com.ok === false) problems.push('LabVIEW COM 连不上（开着 LabVIEW 且启用 ActiveX 吗）')
        return {
          ok: problems.length === 0,
          problems,
          repo,
          python: { exe: py.exe, prefix: py.prefix, major: py.version },
          bridge: { path: BRIDGE, exists: fs.existsSync(BRIDGE) },
          routes,
          routes_error: routesError,
          labview: com
        }
      }
    })
  ]
}

/** Exported for self-checks: the same definitions `apply` registers. */
export function buildToolDefinitions(config) {
  return buildTools(cfgOf(config))
}

export function apply(ctx, config) {
  const cfg = cfgOf(config)
  if (!fs.existsSync(BRIDGE)) {
    ctx.logger?.warn?.(`[labview] 找不到 COM 桥：${BRIDGE}`)
    return
  }
  const tools = ctx.get('tools')
  if (!tools || typeof tools.register !== 'function') {
    ctx.logger?.warn?.('[labview] 没有 tools 服务，插件未注册')
    return
  }
  for (const definition of buildTools(cfg)) {
    ctx.effect(() => tools.register(definition), `labview: tool ${definition.name}`)
  }
}
