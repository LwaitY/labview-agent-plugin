#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bd_outline.py —— 把已提取的 LabVIEW VI XML 渲染成可读逻辑大纲（v4）。

v4: 先建全局 uid -> 定义元素 表，zPlaneList / diagramList 里只有 uid 的前向引用也能解析。

用法:
  python bd_outline.py <extract_dir> -o out.txt [--flow] [--brief]
"""
import argparse
import re
import struct
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixtext import decode_lv  # noqa: E402

PRIM_NAMES = {}
HEAP_RE = re.compile(r'Heap TypeID\s+(\d+) = Consolidated TypeID\s+(\d+):\s*([\w ]+?)\s*-->')

# 结构体：内部还有图
STRUCT = {'whileLoop', 'forLoop', 'caseStruct', 'eventStruct', 'flatSequence',
          'sequenceFrame', 'diag', 'mQStructure', 'timedLoop', 'select',
          'loopCaseStruct'}

# 以 term 内 dco 形式存在的独立图节点
DCO_NODES = {'select', 'selTun', 'eltSel', 'fmtDate'}

# 隧道类对象：两端是同一根线
TUNNELS = {'lpTun', 'rTun', 'seqTun', 'tunnel', 'iTun', 'caseTun',
           'frTun', 'chTun'}

# 绝不当作图节点的 class
NOT_NODE = {'label', 'Image', 'textHair', 'partsList', 'numLabel', 'annex',
            'signal', 'fontRun', 'propItem', 'propItemInfo', 'itemLabel',
            'lpTun', 'rTun', 'seqTun', 'iUseDCO', 'bDConstDCO', 'ddo',
            'parm', 'overridableParm', 'iUseParm', 'term', 'caseSel',
            'srDCO', 'lCnt', 'lTst', 'tunnel', 'frameLabel', 'caseLabel'}


def load_prim_names():
    p = Path(r'D:\labviewAI\gen\tmp\primmap.txt')
    if p.exists():
        for line in p.read_text(encoding='utf-8', errors='replace').splitlines():
            if '->' in line:
                k, v = line.split('->', 1)
                PRIM_NAMES[k.strip()] = v.strip()
                if '/' in k:
                    PRIM_NAMES.setdefault(k.strip().split('/')[1], v.strip())


def load_types(main_xml):
    txt = Path(main_xml).read_text(encoding='utf-8', errors='replace')
    return {int(a): c for a, b, c in HEAP_RE.findall(txt)}


def dec_const(hexstr, tn):
    if not hexstr:
        return ''
    try:
        raw = bytes.fromhex(hexstr.strip())
    except ValueError:
        return hexstr
    tn = tn or ''
    try:
        if tn in ('NumFloat64', 'NumDouble') and len(raw) == 8:
            return '%g' % struct.unpack('>d', raw)[0]
        if tn == 'NumFloat32' and len(raw) == 4:
            return '%g' % struct.unpack('>f', raw)[0]
        if tn == 'NumInt32' and len(raw) == 4:
            return str(struct.unpack('>i', raw)[0])
        if tn == 'NumUInt32' and len(raw) == 4:
            return str(struct.unpack('>I', raw)[0])
        if tn == 'NumInt16' and len(raw) == 2:
            return str(struct.unpack('>h', raw)[0])
        if tn == 'NumUInt16' and len(raw) == 2:
            return str(struct.unpack('>H', raw)[0])
        if tn == 'NumInt8' and len(raw) == 1:
            return str(struct.unpack('>b', raw)[0])
        if tn == 'NumUInt8' and len(raw) == 1:
            return str(struct.unpack('>B', raw)[0])
        if tn == 'Boolean':
            return 'T' if raw and raw[-1] else 'F'
        if tn == 'String':
            return repr(decode_lv(raw.decode('utf-8', 'replace')))
    except Exception:
        pass
    return hexstr


def texts(el):
    out = []
    for t in el.iter('text'):
        s = (t.text or '').strip()
        if s.startswith('"') and s.endswith('"'):
            s = s[1:-1]
        if s:
            out.append(decode_lv(s))
    return out


class Model:
    def __init__(self, d):
        self.d = Path(d)
        self.root = ET.parse(self.d / 'main_BDHb.xml').getroot()
        self.types = load_types(self.d / 'main.xml')
        self.defs = {}      # uid -> 定义元素（带 class 的那个）
        self.node = {}      # uid -> el（图节点）
        self.kids = {}
        self.parent = {}
        self.named = {}
        self.frame = {}     # diag uid -> 帧标题
        self._index()
        self._build()
        self._terms()
        self._signals()

    # ---------------- 全局定义表
    def _index(self):
        for el in self.root.iter():
            uid = el.get('uid')
            cls = el.get('class')
            if uid and cls and cls not in ('term', 'signal'):
                self.defs.setdefault(uid, el)

    def _el(self, uid):
        return self.defs.get(uid) or self.node.get(uid)

    # ---------------- 结构树
    def _build(self):
        diag = self.root.find('root')
        self.diag = diag.get('uid')
        self.node[self.diag] = diag
        self.parent[self.diag] = None
        self.defs[self.diag] = diag
        self._walk(diag, self.diag)

        for el in self.root.iter():
            cls = el.get('class')
            if cls in DCO_NODES:
                uid = el.get('uid')
                if uid and uid not in self.node:
                    self.node[uid] = el
                    self.parent[uid] = None
                    self.kids.setdefault(self.diag, []).append(uid)

    def _child_uids(self, el):
        """列表容器 (zPlaneList / diagramList / caseList) 里的 uid"""
        for tag in ('zPlaneList', 'diagramList', 'sequenceList', 'caseList', 'frameList'):
            box = el.find(tag)
            if box is None:
                continue
            out = []
            for a in box:
                if not isinstance(a.tag, str):
                    continue
                u = a.get('uid')
                if u:
                    out.append(u)
            if out:
                return out
        return []

    def _walk(self, el, uid):
        for cuid in self._child_uids(el):
            if cuid in self.node:
                continue
            cel = self.defs.get(cuid)
            if cel is None:
                continue
            cls = cel.get('class')
            if cls is None or cls in NOT_NODE:
                continue
            self.node[cuid] = cel
            self.parent[cuid] = uid
            self.kids.setdefault(uid, []).append(cuid)
            if cls in STRUCT:
                self._walk(cel, cuid)

    # ---------------- term
    def _terms(self):
        self.term = {}
        self.kmap = {}      # term uid -> (常量值, 标签)；含 sRN 里的匿名常量
        skip_cls = {'signal', 'sRN'}

        def dco_of(t):
            dco = t.find('dco')
            if dco is not None and dco.get('class') is None:
                real = self.defs.get(dco.get('uid') or '')
                if real is not None:
                    dco = real
            return dco

        def const_of(dco):
            if dco is None:
                return ''
            cv = dco.findtext('ConstValue')
            if not cv:
                return ''
            td = dco.findtext('typeDesc') or ''
            m = re.search(r'TypeID\((\d+)\)', td)
            tn = self.types.get(int(m.group(1)), '') if m else ''
            return dec_const(cv, tn)

        # 常量表（任何 owner 的内联常量都算，sRN 只贡献常量）
        for el in self.root.iter():
            if el.get('class') == 'signal':
                continue
            tl = el.find('termList')
            if tl is None:
                continue
            for t in tl:
                tuid = t.get('uid')
                v = const_of(dco_of(t))
                if tuid and v:
                    lab = ''
                    dd = dco_of(t)
                    if dd is not None:
                        lab = '|'.join(texts(dd.find('.//ddo')) [:1])
                    self.kmap[tuid] = (v, lab)

        def record(t, ouid):
            tuid = t.get('uid')
            if not tuid or tuid in self.term:
                return
            dco = dco_of(t)
            rec = {'owner': ouid, 'pidx': '0', 'const': '', 'tn': '', 'dir': 'in'}
            if dco is not None:
                pidx = (dco.findtext('paramIdx')
                        or dco.findtext('parmIndex') or '')
                rec['pidx'] = pidx or '0'
                cls_dco = dco.get('class') or ''
                rec['dco'] = cls_dco
                rec['dir'] = 'out' if (pidx == '' or cls_dco.startswith('overridable')) else 'in'
                td = dco.findtext('typeDesc') or ''
                m = re.search(r'TypeID\((\d+)\)', td)
                rec['tn'] = self.types.get(int(m.group(1)), '') if m else ''
            rec['const'] = self.kmap.get(tuid, ('', ''))[0]
            self.term[tuid] = rec

        # 第一遍：被引用的端子（child 无 class），归属引用者
        for el in self.root.iter():
            if el.get('class') in skip_cls or el.tag == 'dco':
                continue
            tl = el.find('termList')
            if tl is None:
                continue
            ouid = el.get('uid')
            if not ouid:
                continue
            for t in tl:
                if t.get('class') is None:
                    record(t, ouid)
        # 第二遍：内联定义
        for el in self.root.iter():
            if el.get('class') in skip_cls or el.tag == 'dco':
                continue
            tl = el.find('termList')
            if tl is None:
                continue
            ouid = el.get('uid')
            if not ouid:
                continue
            for t in tl:
                record(t, ouid)

    # ---------------- 导线（signal + 隧道打通）
    def _uf(self, x):
        self._p.setdefault(x, x)
        while self._p[x] != x:
            self._p[x] = self._p[self._p[x]]
            x = self._p[x]
        return x

    def _un(self, a, b):
        ra, rb = self._uf(a), self._uf(b)
        if ra != rb:
            self._p[rb] = ra

    def _signals(self):
        self.sigs = []
        self._p = {}
        for el in self.root.iter():
            if el.get('class') != 'signal':
                continue
            tl = el.find('termList')
            if tl is None:
                continue
            ids = [t.get('uid') for t in tl if t.get('uid')]
            if len(ids) >= 2:
                self.sigs.append((el.get('uid'), ids))
                for t in ids[1:]:
                    self._un(ids[0], t)
        # 隧道：同一个隧道对象的两端是同一根线
        for el in self.root.iter():
            if el.get('class') not in TUNNELS:
                continue
            tl = el.find('termList')
            if tl is None:
                continue
            ids = [t.get('uid') for t in tl if t.get('uid')]
            if len(ids) >= 2:
                for t in ids[1:]:
                    self._un(ids[0], t)
        # 汇总每根线的成员
        self.wires = {}
        self.wire_of = {}
        pool = list(self.term) + list(self.kmap)
        for tuid in pool:
            r = self._uf(tuid)
            self.wires.setdefault(r, []).append(tuid)
            self.wire_of[tuid] = r
        for sid, ids in self.sigs:
            for t in ids:
                if t in self.wire_of:
                    continue
                r = self._uf(t)
                self.wires.setdefault(r, []).append(t)
                self.wire_of[t] = r

    # ---------------- 描述
    def desc(self, uid):
        if uid in self.named:
            return self.named[uid]
        el = self._el(uid)
        if el is None:
            return '?%s' % uid
        cls = el.get('class') or '?'
        s = cls
        if cls == 'prim':
            rid = (el.findtext('primResID') or '').strip()
            pi = (el.findtext('primIndex') or '').strip()
            key = '%s/%s' % (rid, pi)
            nm = PRIM_NAMES.get(key) or PRIM_NAMES.get(pi) or ''
            s = 'PRIM[%s/%s]%s' % (rid, pi, (' ' + nm) if nm else '')
        elif cls == 'iUse':
            t = texts(el)
            s = 'CALL ' + (t[-1] if t else '?')
        elif cls == 'propNode':
            nn = el.findtext('.//nodeName') or ''
            t = texts(el)
            s = 'VAR(%s)%s' % (nn, ('|' + '|'.join(t[:2])) if t else '')
        elif cls == 'invokeNode':
            s = 'INVOKE %s.%s' % (el.findtext('.//nodeName') or '',
                                  el.findtext('.//methName') or '')
        elif cls in ('selTun', 'select'):
            s = 'CASE' if cls == 'select' else 'SELECT'
        elif cls == 'diag':
            s = 'diag'
        elif cls == 'cpdArith':
            s = 'ARITH'
        elif cls == 'bDConst':
            s = 'CONST'
        elif cls == 'cTL':
            s = 'CONST'
        self.named[uid] = s
        return s

    def short_term(self, tuid, with_const=True, dir_mark=False):
        r = self.term.get(tuid)
        if not r:
            return 't%s?' % tuid
        s = '%s#%s' % (self.desc(r['owner']), r['owner'])
        if r['pidx'] != '0':
            s += '.p' + r['pidx']
        if dir_mark:
            s = ('->' if r.get('dir') == 'out' else '<-') + s
        if with_const and r['const']:
            s += '=' + r['const']
        return s

    def resolve(self, tuid):
        """把导线端点 uid 解析成人可读描述"""
        if tuid in self.kmap:
            v, lab = self.kmap[tuid]
            return '%s%s' % (v, ('|' + lab) if lab else '')
        if tuid in self.term:
            return self.short_term(tuid, dir_mark=True)
        el = self.defs.get(tuid)
        if el is not None:
            return '->%s#%s' % (self.desc(tuid), tuid)
        return 'u%s' % tuid

    def wire_srcs(self, tuid):
        """同一根线上的其它端点（跳过隧道/结构体自身）"""
        r = self._uf(tuid) if tuid in self.wire_of else tuid
        out = []
        for o in self.wires.get(self.wire_of.get(tuid, r), []):
            if o == tuid:
                continue
            rec = self.term.get(o)
            if rec:
                el = self._el(rec['owner'])
                cls = el.get('class') if el is not None else None
                if cls in TUNNELS or cls in ('whileLoop', 'forLoop', 'select',
                                             'caseStruct', 'eventStruct', 'diag',
                                             'flatSequence', 'sequenceFrame',
                                             'sRN'):
                    continue
            s = self.resolve(o)
            out.append(s)
        return out

    def consts(self, uid):
        el = self._el(uid)
        out = []
        if el is None:
            return out
        tl = el.find('termList')
        if tl is None:
            return out
        for t in tl:
            dco = t.find('dco')
            if dco is None:
                continue
            cv = dco.findtext('ConstValue')
            if not cv:
                continue
            td = dco.findtext('typeDesc') or ''
            m = re.search(r'TypeID\((\d+)\)', td)
            tn = self.types.get(int(m.group(1)), '') if m else ''
            out.append(dec_const(cv, tn))
        return out

    def own_text(self, uid):
        el = self._el(uid)
        out = []
        if el is None:
            return out
        for lab in el.findall('label'):
            out += texts(lab)
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dir')
    ap.add_argument('-o', '--out')
    ap.add_argument('--flow', action='store_true')
    ap.add_argument('--brief', action='store_true')
    ap.add_argument('--summary', action='store_true',
                    help='只列结构，每个帧(diag)压成一行：该帧内的功能节点')
    args = ap.parse_args()

    load_prim_names()
    m = Model(args.dir)

    L = []
    L.append('### %s' % m.d.name)
    L.append('节点 %d | signal %d | term %d' % (len(m.node), len(m.sigs), len(m.term)))
    allt = []
    for uid in m.node:
        for t in texts(m.node[uid]):
            if t not in allt:
                allt.append(t)
    L.append('')
    L.append('--- 文本 ---')
    L.append(' | '.join(allt))
    L.append('')
    L.append('--- 树 ---')

    def emit(uid, ind):
        el = m._el(uid)
        pad = '  ' * ind
        head = '%s%s#%s' % (pad, m.desc(uid), uid)
        cs = m.consts(uid)
        if cs:
            head += '  const=' + ','.join(cs)
        b = el.findtext('bounds') if el is not None else None
        if b:
            head += '  b=' + b
        lab = m.own_text(uid)
        if lab:
            head += '  label=' + '|'.join(lab[:4])
        L.append(head)

        if not args.brief and el is not None:
            tl = el.find('termList')
            if tl is not None:
                for t in tl:
                    tuid = t.get('uid')
                    r = m.term.get(tuid, {})
                    pidxs = r.get('pidx', '?')
                    if r.get('dir') == 'out':
                        dst = m.wire_srcs(tuid)
                        if r.get('const'):
                            L.append('%s   OUT.p%s = %s' % (pad, pidxs, r['const']))
                        elif dst:
                            L.append('%s   OUT.p%s -> %s' % (pad, pidxs, ' , '.join(dst)))
                        continue
                    src = m.wire_srcs(tuid)
                    if src:
                        L.append('%s   in.p%s <- %s' % (pad, pidxs, ' , '.join(src)))
        for c in m.kids.get(uid, []):
            emit(c, ind + 1)

    if not args.summary:
        emit(m.diag, 0)

    if args.summary:
        L = L[:3]
        L.append('')
        L.append('--- 帧级摘要 ---')

        def leaf_desc(uid):
            el = m._el(uid)
            s = m.desc(uid)
            lab = m.own_text(uid)
            if lab:
                s += '(' + '|'.join(lab[:2]) + ')'
            cs = m.consts(uid)
            if cs:
                s += '=' + ','.join(cs[:3])
            return s

        def case_vals(sel_uid):
            """select 的 SelectRangeArray32 -> {diagramIdx: start}"""
            el = m._el(sel_uid)
            out = {}
            if el is None:
                return out
            box = el.find('SelectRangeArray32')
            if box is None:
                return out
            for rng in box:
                d = rng.findtext('diagramIdx')
                s = rng.findtext('start')
                if d is not None and s is not None:
                    out[int(d)] = s
            return out

        def walk(uid, ind):
            el = m._el(uid)
            pad = '  ' * ind
            tag = m.desc(uid) + '#' + uid
            kids = m.kids.get(uid, [])
            leaves = [k for k in kids if (m._el(k).get('class') not in STRUCT)]
            subs = [k for k in kids if (m._el(k).get('class') in STRUCT)]
            lab = m.own_text(uid)
            if lab:
                tag += '  label=' + '|'.join(lab[:3])
            cv = case_vals(uid)
            if cv:
                tag += '  cases=' + ','.join('%s:%s' % (k, v) for k, v in sorted(cv.items()))
            L.append(pad + tag)
            if leaves:
                L.append(pad + '   · ' + ' | '.join(leaf_desc(k) for k in leaves))
            for k in subs:
                walk(k, ind + 1)

        walk(m.diag, 0)

    if args.flow:
        L.append('')
        L.append('--- signal ---')
        for sid, ids in m.sigs:
            L.append('  ' + '  <>  '.join(m.short_term(t) for t in ids))

    out = '\n'.join(L)
    if args.out:
        Path(args.out).write_text(out, encoding='utf-8')
        print('wrote', args.out, len(out))
    else:
        sys.stdout.reconfigure(encoding='utf-8')
        print(out)


if __name__ == '__main__':
    main()
