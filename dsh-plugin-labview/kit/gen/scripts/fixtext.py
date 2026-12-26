#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文本编码修复工具（pylabview mac_roman 中转的中文还原）

LabVIEW 中文版字符串为 GBK 编码；pylabview 按 mac_roman 解码后写出 utf-8 XML，
导致中文变乱码。本工具提供双向转换：
  decode_lv(s): 乱码 utf-8 字符串 -> 正确中文
  encode_lv(s): 正确中文 -> 可写入 XML 的乱码形式（供生成器写中文标签）

用法:
  python fixtext.py decode "乱码"       # 还原中文
  python fixtext.py encode "中文"       # 转成 XML 文本形式
  python fixtext.py dump <BDHb.xml>     # 列出文件中所有 <text> 内容（行号+还原）
  python fixtext.py find <BDHb.xml> <关键词>   # 搜索还原后的文本
"""
import re
import sys
from pathlib import Path


def decode_lv(s):
    return s.encode("mac_roman", errors="replace").decode("gbk", errors="replace")


def encode_lv(s):
    return s.encode("gbk", errors="replace").decode("mac_roman", errors="replace")


def dump(path):
    t = Path(path).read_text(encoding="utf-8", errors="replace")
    for m in re.finditer(r"<text>(.*?)</text>", t, re.S):
        raw = m.group(1)
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1]
        line_no = t[:m.start()].count("\n") + 1
        print("%6d  %s" % (line_no, decode_lv(raw)[:120]))


def find(path, kw):
    t = Path(path).read_text(encoding="utf-8", errors="replace")
    for m in re.finditer(r"<text>(.*?)</text>", t, re.S):
        raw = m.group(1)
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1]
        fixed = decode_lv(raw)
        if kw in fixed:
            line_no = t[:m.start()].count("\n") + 1
            print("%6d  %s" % (line_no, fixed[:140]))


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    cmd = sys.argv[1]
    if cmd == "decode":
        print(decode_lv(sys.argv[2]))
    elif cmd == "encode":
        print(encode_lv(sys.argv[2]))
    elif cmd == "dump":
        dump(sys.argv[2])
    elif cmd == "find":
        find(sys.argv[2], sys.argv[3])
    else:
        print("未知命令: %s" % cmd)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
