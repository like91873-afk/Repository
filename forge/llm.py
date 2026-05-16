"""LLM 调用接口 — 可替换后端"""

from abc import ABC, abstractmethod


class LLMBackend(ABC):
    """LLM 调用抽象接口"""

    @abstractmethod
    def chat(self, system_prompt: str, user_prompt: str) -> str:
        """发送消息并返回 LLM 响应"""
        ...


class OpenClawBackend(LLMBackend):
    """通过 OpenClaw sessions_spawn 调用 LLM"""

    def __init__(self, model: str = "default", timeout: int = 300):
        self.model = model
        self.timeout = timeout

    def chat(self, system_prompt: str, user_prompt: str) -> str:
        import subprocess
        import json

        task = f"""{system_prompt}

---

{user_prompt}"""

        result = subprocess.run(
            ["openclaw", "agent", "run",
             "--model", self.model,
             "--timeout", str(self.timeout),
             "--task", task],
            capture_output=True, text=True, timeout=self.timeout + 30,
        )
        if result.returncode != 0:
            raise RuntimeError(f"OpenClaw agent run failed: {result.stderr}")
        return result.stdout.strip()


class DirectAPIBackend(LLMBackend):
    """直接调用 LLM API（兼容 OpenAI 格式）"""

    def __init__(self, api_url: str, api_key: str, model: str, timeout: int = 300):
        self.api_url = api_url
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def chat(self, system_prompt: str, user_prompt: str) -> str:
        try:
            import httpx
        except ImportError:
            raise RuntimeError(
                "DirectAPIBackend 需要 httpx 库，请执行: pip install httpx"
            )

        resp = httpx.post(
            f"{self.api_url}/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.3,
                "max_tokens": 8192,
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


class MockBackend(LLMBackend):
    """模拟后端，用于测试和演示"""

    def __init__(self, responses: dict[str, str] | None = None):
        self.responses = responses or {}
        self.call_count = 0

    def chat(self, system_prompt: str, user_prompt: str) -> str:
        self.call_count += 1
        # 优先用 user_prompt 匹配（更精准），再用 system_prompt
        combined = (user_prompt + " " + system_prompt).lower()
        for key, resp in self.responses.items():
            if key.lower() in combined:
                return resp
        return f"[Mock] 第 {self.call_count} 次调用，未匹配预设响应。"
