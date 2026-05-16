"""Agent 基类"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Optional
from forge.models import TaskConfig


class BaseAgent(ABC):
    """所有 Agent 的基类"""

    def __init__(self, name: str, role: str, task: TaskConfig):
        self.name = name
        self.role = role
        self.task = task
        self.workspace = Path(task.output_dir)
        self.workspace.mkdir(parents=True, exist_ok=True)

    @abstractmethod
    def get_system_prompt(self) -> str:
        """返回 Agent 的系统提示词"""
        ...

    @abstractmethod
    def build_task_prompt(self, **kwargs) -> str:
        """构建具体任务提示词"""
        ...

    @abstractmethod
    def parse_output(self, raw: str) -> Any:
        """解析 Agent 的输出结果"""
        ...

    def get_context_files(self) -> list[str]:
        """读取需要的上下文文件路径，子类可覆盖"""
        return []

    def read_context(self) -> str:
        """读取上下文文件内容拼接为字符串"""
        parts = []
        for f in self.get_context_files():
            p = Path(f)
            if p.exists():
                parts.append(f"--- {p.name} ---\n{p.read_text(errors='replace')}")
        return "\n\n".join(parts)

    def save_artifact(self, filename: str, content: str) -> Path:
        """保存产出文件"""
        path = self.workspace / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def log(self, msg: str):
        print(f"  [{self.name}] {msg}")
