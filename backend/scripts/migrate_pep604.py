"""一次性迁移：PEP 604 `X | None` → `Optional[X]`，使代码兼容 Python 3.9（Gitee Go 构建环境上限）。

规则：
- `\b(T) | None` → `Optional[T]`，T 允许点路径与一层方括号泛型（已确认无嵌套泛型）
- Optional[dict | list] 手工改为 Optional[Union[dict, list]]（pydantic 运行期求值）
- 变更文件若无 typing 导入则自动补 `from typing import Optional`
- 幂等：重复运行无副作用
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "app"
# T = 点路径标识符，后接可选的一层方括号泛型（内容不含方括号）
PAT = re.compile(r"\b([A-Za-z_][\w.]*(?:\[[^\[\]]+\])?)\s*\|\s*None\b")
LINE_TYPING = re.compile(r"^from typing import (.+)$", re.M)


def fix_imports(src: str) -> str:
    if "Optional" in PAT.sub("", ""):  # 占位，避免误判
        pass
    # 已有 Optional（含 Optional[Union[...]] 行）则不补
    if re.search(r"\bOptional\b", src):
        # 但要确认是 typing 导入的 Optional 而非局部名
        m = LINE_TYPING.search(src)
        if m and "Optional" in m.group(1):
            return src
        if m is None:
            # 无 typing 导入行但出现 Optional（比如迁移后自身插入）——统一补行
            pass
        else:
            return src
    m = LINE_TYPING.search(src)
    if m:
        names = [n.strip() for n in m.group(1).split(",")]
        if "Optional" not in names:
            names.append("Optional")
            names.sort()
            return src[:m.start()] + f"from typing import {', '.join(names)}" + src[m.end():]
        return src
    # 找不到 typing 导入行：插到最后一个顶层 import 之后
    lines = src.splitlines(keepends=True)
    last_import = 0
    for i, l in enumerate(lines):
        if l.startswith(("import ", "from ")):
            last_import = i + 1
    lines.insert(last_import, "from typing import Optional\n")
    return "".join(lines)


changed = []
for py in sorted(ROOT.rglob("*.py")):
    src = py.read_text(encoding="utf-8")
    new = PAT.sub(r"Optional[\1]", src)
    if new == src:
        continue
    new = fix_imports(new)
    py.write_text(new, encoding="utf-8")
    n = len(PAT.findall(src))
    changed.append((py.relative_to(ROOT.parent), n))

total = sum(n for _, n in changed)
print(f"共修改 {len(changed)} 个文件、{total} 处 `X | None` → `Optional[X]`")
for f, n in changed:
    print(f"  {f}: {n}")
