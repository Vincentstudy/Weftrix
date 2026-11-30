"""第三方模型厂商目录：下拉选择厂商后，只需配置该厂商的 API Key。

全部厂商均使用 OpenAI 兼容协议，这里维护展示名、默认 base_url 与常用模型，
前端下拉与默认模型项都由该目录下发。
"""
from __future__ import annotations

from typing import Any

# provider -> 展示名、默认 base_url、常用模型（可按需在界面手填覆盖）
PROVIDERS: dict[str, dict[str, Any]] = {
    "deepseek-official": {
        "label": "深度求索 DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "models": ["deepseek-chat", "deepseek-reasoner"],
    },
    "dashscope": {
        "label": "通义千问（阿里云百炼）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": ["qwen-max", "qwen-plus", "qwen-turbo", "qwen-long"],
    },
    "moonshot": {
        "label": "Kimi（月之暗面）",
        "base_url": "https://api.moonshot.cn/v1",
        "models": ["moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
    },
    "minimax": {
        "label": "MiniMax",
        "base_url": "https://api.minimax.cn/v1",
        "models": ["MiniMax-M3", "MiniMax-Text-01", "abab6.5s-chat"],
    },
    "zhipu": {
        "label": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "models": ["glm-4-plus", "glm-4-air", "glm-4-flash"],
    },
    "siliconflow": {
        "label": "硅基流动 SiliconFlow",
        "base_url": "https://api.siliconflow.cn/v1",
        "models": ["deepseek-ai/DeepSeek-V3", "Qwen/Qwen2.5-72B-Instruct"],
    },
    "doubao": {
        "label": "火山方舟（豆包）",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "models": ["doubao-1.5-pro-32k", "doubao-1.5-lite-32k"],
    },
    "hunyuan": {
        "label": "腾讯混元",
        "base_url": "https://api.hunyuan.cloud.tencent.com/v1",
        "models": ["hunyuan-turbos-latest", "hunyuan-t1-latest"],
    },
    "qianfan": {
        "label": "百度千帆（文心）",
        "base_url": "https://qianfan.baidubce.com/v2",
        "models": ["ernie-4.5-turbo-128k", "ernie-4.0-8k"],
    },
    "spark": {
        "label": "讯飞星火",
        "base_url": "https://spark-api-open.xf-yun.com/v1",
        "models": ["4.0Ultra", "generalv3.5", "lite"],
    },
    "yi": {
        "label": "零一万物 Yi",
        "base_url": "https://api.lingyiwanwu.com/v1",
        "models": ["yi-lightning", "yi-large"],
    },
    "stepfun": {
        "label": "阶跃星辰 StepFun",
        "base_url": "https://api.stepfun.com/v1",
        "models": ["step-2-16k", "step-1-8k"],
    },
    "baichuan": {
        "label": "百川智能",
        "base_url": "https://api.baichuan-ai.com/v1",
        "models": ["Baichuan4", "Baichuan3-Turbo"],
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "models": ["gpt-4o", "gpt-4o-mini", "o3-mini"],
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "models": ["openai/gpt-4o", "anthropic/claude-3.5-sonnet", "deepseek/deepseek-chat"],
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "models": ["llama-3.3-70b-versatile", "mixtral-8x7b-32768"],
    },
    "mistral": {
        "label": "Mistral",
        "base_url": "https://api.mistral.ai/v1",
        "models": ["mistral-large-latest", "mistral-small-latest"],
    },
}


def list_providers() -> list[dict[str, Any]]:
    """返回可供下拉选择的厂商目录（含默认 base_url 与常用模型）。"""
    return [
        {
            "provider": key,
            "label": meta["label"],
            "base_url": meta["base_url"],
            "models": list(meta["models"]),
        }
        for key, meta in PROVIDERS.items()
    ]
