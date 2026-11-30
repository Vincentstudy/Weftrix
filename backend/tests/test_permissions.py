"""权限预设测试：只读拦截写/执行工具，工作区模式拦截高危工具，完全访问放行。"""
from __future__ import annotations

from types import SimpleNamespace

from app.core.local_runtime import LocalHarnessRuntime


def _runtime(mode: str) -> LocalHarnessRuntime:
    runtime = LocalHarnessRuntime.__new__(LocalHarnessRuntime)
    runtime.context = SimpleNamespace(access_mode=mode)
    return runtime


def test_readonly_blocks_write_and_exec_tools():
    runtime = _runtime("readonly")
    assert runtime._deny_reason("plugin__file-tools__write_file")
    assert runtime._deny_reason("mcp__shell__run_command")
    assert "只读" in runtime._deny_reason("plugin__file-tools__write_file")


def test_readonly_allows_query_tools():
    runtime = _runtime("readonly")
    assert runtime._deny_reason("mcp__prometheus-mcp__build_info") is None
    assert runtime._deny_reason("plugin__platform-health__platform") is None


def test_workspace_only_blocks_dangerous_tools():
    runtime = _runtime("workspace")
    assert runtime._deny_reason("mcp__shell__run_command")
    assert runtime._deny_reason("plugin__k8s__delete_pod")
    # 常规更新类工具在工作区模式下允许
    assert runtime._deny_reason("plugin__cmdb__update_asset") is None


def test_full_mode_allows_everything():
    runtime = _runtime("full")
    assert runtime._deny_reason("mcp__shell__run_command") is None
    assert runtime._deny_reason("plugin__k8s__delete_pod") is None


def test_sdk_maps_access_mode_to_dsh_sandbox(monkeypatch):
    """SDK 自带 read/write/edit 等原生工具，权限预设必须下发为 dsh 沙箱模式。"""
    from app.core import dsh_runtime as dr

    monkeypatch.setattr(dr, "_write_patch", lambda kind, body, stable=False: f"<{kind}>")
    monkeypatch.setattr(dr, "bridge_patch", lambda context, session_id: {"insert": []})

    def _ctx(mode: str):
        return SimpleNamespace(
            model_params=dr.ModelParams(),
            system_prompt="",
            plugin_prompt="",
            patches=(),
            mcp_server_names=(),
            plugin_tools=(),
            mode="agent",
            access_mode=mode,
            workspace_dir=None,
        )

    assert dr._sdk_patches(_ctx("readonly"), "s1")[1]["DSH_PERMISSION_MODE"] == "read-only"
    assert dr._sdk_patches(_ctx("workspace"), "s1")[1]["DSH_PERMISSION_MODE"] == "workspace-write"
    assert dr._sdk_patches(_ctx("full"), "s1")[1]["DSH_PERMISSION_MODE"] == "danger-full-access"

    # 子进程环境变量只在启动时读取：切换权限预设必须重建 harness
    assert dr._sdk_fingerprint(_ctx("readonly"), "s1") != dr._sdk_fingerprint(_ctx("full"), "s1")


def test_custom_provider_default_output_budget(monkeypatch):
    """自定义端点未配置 max_tokens 时不能沿用 DSH 的 128000 输出兜底。

    否则可用输入只剩 134144 token，长上下文会话会被端点直接拒绝。
    """
    from app.core import dsh_runtime as dr

    captured: dict[str, str] = {}

    def fake_write(kind: str, body: str, stable: bool = False) -> str:
        captured[kind] = body
        return f"<{kind}>"

    monkeypatch.setattr(dr, "_write_patch", fake_write)
    monkeypatch.setattr(dr, "bridge_patch", lambda context, session_id: {"insert": []})

    def _ctx(max_tokens: int | None):
        return SimpleNamespace(
            model_params=dr.ModelParams(
                provider="custom",
                model="qwen3.8-27b",
                base_url="http://127.0.0.1:8000/v1",
                api_key="k",
                max_tokens=max_tokens,
            ),
            system_prompt="",
            plugin_prompt="",
            patches=(),
            mcp_server_names=(),
            plugin_tools=(),
            mode="agent",
            access_mode="workspace",
            workspace_dir=None,
        )

    dr._sdk_patches(_ctx(None), "s1")
    assert "maxTokens: 8192" in captured["provider-custom"]

    # 模型配置里显式设置时以配置为准
    dr._sdk_patches(_ctx(32768), "s1")
    assert "maxTokens: 32768" in captured["provider-custom"]
