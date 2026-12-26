// 直接调用插件里的工具定义（不经过宿主），验证 doctor / generate 的端到端行为
import { buildToolDefinitions } from '../index.js'

const tools = Object.fromEntries(buildToolDefinitions({}).map((t) => [t.name, t]))

const doctor = await tools.lv_doctor.execute({}, {})
console.log('DOCTOR_OK=' + doctor.ok)
console.log('  repo=' + doctor.repo)
console.log('  python=' + doctor.python.exe + ' ' + (doctor.python.major || '?'))
console.log('  routes=' + doctor.routes)
console.log('  problems=' + JSON.stringify(doctor.problems))
console.log('  labview.attached=' + String(doctor.labview?.attached))

const gen = await tools.lv_generate.execute({ req: '算一下 (7+3)*(7-3)', offline: true, name: 'plugin_smoke' }, {})
console.log('GENERATE_OK=' + gen.ok + ' verdict=' + gen.verdict + ' route=' + gen.route)
console.log('  vi=' + gen.vi)

const flowVi = gen.vi && gen.vi !== 'None' ? gen.vi : 'gen/out/batch_flow_const.vi'
const flow = await tools.lv_flow.execute({ action: 'read', vi: flowVi }, {})
console.log('FLOW_READ_OK=' + flow.ok + ' controls=' + (flow.controls?.length ?? 0) + ' constants=' + (flow.constants?.length ?? 0))

const aix = await tools.lv_aixml.execute({ action: 'selftest' }, {})
console.log('AIXML_SELFTEST_OK=' + aix.ok + ' ' + (aix.stdout_tail || '').split(/\r?\n/).pop())
