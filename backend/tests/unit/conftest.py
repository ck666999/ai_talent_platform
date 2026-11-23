"""pytest 全局配置：把 backend/ 加进 sys.path，保证 `import app.*` 可用。"""
import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

os.environ.setdefault("NO_PROXY", "*")
os.environ.setdefault("no_proxy", "*")
