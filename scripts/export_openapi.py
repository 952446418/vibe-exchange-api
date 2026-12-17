"""导出 OpenAPI 到仓库根目录，供前端生成类型。

用法：
    python scripts/export_openapi.py          # 写 openapi.json
    python scripts/export_openapi.py --stdout # 只打印

前端也可以直接拉运行中的服务：curl http://127.0.0.1:4317/openapi.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.main import create_app  # noqa: E402


def build_spec() -> dict:
    return create_app().openapi()


def main() -> None:
    spec = build_spec()
    text = json.dumps(spec, ensure_ascii=False, indent=2) + "\n"
    if "--stdout" in sys.argv:
        sys.stdout.write(text)
        return
    target = ROOT / "openapi.json"
    target.write_text(text, encoding="utf-8")
    operations = sum(
        1
        for item in spec["paths"].values()
        for key in item
        if key in {"get", "post", "put", "patch", "delete"}
    )
    print(f"wrote {target.relative_to(ROOT)} · {len(spec['paths'])} paths · {operations} operations")


if __name__ == "__main__":
    main()
