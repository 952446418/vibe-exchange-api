"""导出 OpenAPI 到 contracts/openapi.json，供 web/ 生成类型。

用法（在 api/ 下）：
    python scripts/export_openapi.py
    python scripts/export_openapi.py --stdout

web/ 的 `npm run contract` 读的就是这个文件，不再跨仓库找 TS 源码。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = API_ROOT.parent
sys.path.insert(0, str(API_ROOT))

from app.main import create_app  # noqa: E402


def build_spec() -> dict:
    return create_app().openapi()


def main() -> None:
    spec = build_spec()
    text = json.dumps(spec, ensure_ascii=False, indent=2) + "\n"
    if "--stdout" in sys.argv:
        sys.stdout.write(text)
        return
    target = REPO_ROOT / "contracts" / "openapi.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    operations = sum(
        1
        for item in spec["paths"].values()
        for key in item
        if key in {"get", "post", "put", "patch", "delete"}
    )
    print(
        f"wrote {target.relative_to(REPO_ROOT)} · {len(spec['paths'])} paths · {operations} operations"
    )


if __name__ == "__main__":
    main()
