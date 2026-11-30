"""测试基础设施：在独立数据目录上启动真实 uvicorn 服务（线程内），
全部测试经 httpx 走 HTTP，保证是端到端验证而非进程内短路。
"""
from __future__ import annotations

import os
import tempfile
import threading
import time
from pathlib import Path

import pytest

# 必须在导入 app 之前设置环境变量（config 在 import 时读取）
_TMP = Path(tempfile.mkdtemp(prefix="aiops-test-"))
os.environ["AIOPS_DATA_DIR"] = str(_TMP)
os.environ["AIOPS_DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["AIOPS_DSH_HOME"] = str(_TMP / "dsh_home")
os.environ["AIOPS_WORKSPACE"] = str(_TMP / "workspace")
os.environ["AIOPS_DSH_RUNTIME_MODE"] = "local"
# 测试期关闭后台调度与自动诊断，避免时序不确定；相关能力用显式接口验证
os.environ["AIOPS_SCHEDULED_TASKS_ENABLED"] = "false"
os.environ["AIOPS_ALERT_AUTO_DIAGNOSE"] = "false"
os.environ["AIOPS_SUPERAGENT_ENABLED"] = "false"
# 测试环境不连真实 Weaviate：向量检索降级路径可被确定性地验证
os.environ["AIOPS_WEAVIATE_URL"] = ""

TEST_PORT = 18000
BASE_URL = f"http://127.0.0.1:{TEST_PORT}"


@pytest.fixture(scope="session")
def base_url():
    """启动被测服务（会话级），就绪后返回 base URL。"""
    import uvicorn

    from app.main import app

    config = uvicorn.Config(app, host="127.0.0.1", port=TEST_PORT, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # 等待服务就绪
    import httpx

    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            resp = httpx.get(f"{BASE_URL}/api/health", timeout=2)
            if resp.status_code == 200:
                break
        except Exception:
            time.sleep(0.3)
    else:
        raise RuntimeError("被测服务启动超时")

    yield BASE_URL

    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="session")
def client(base_url):
    import httpx

    with httpx.Client(base_url=base_url, timeout=30) as c:
        # 平台已启用登录：全部测试在认证态下执行
        resp = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert resp.status_code == 200, resp.text
        c.headers["Authorization"] = f"Bearer {resp.json()['token']}"
        yield c
