"""数据模型定义"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
from datetime import datetime
from pathlib import Path


class Severity(Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class ReviewVerdict(Enum):
    PASS = "pass"
    FIX_AND_REPASS = "fix_and_repass"
    REJECT = "reject"


@dataclass
class ReviewIssue:
    file: str
    line: Optional[int]
    severity: Severity
    category: str       # security / performance / style / logic
    description: str
    suggestion: str


@dataclass
class ReviewResult:
    verdict: ReviewVerdict
    issues: list[ReviewIssue] = field(default_factory=list)
    summary: str = ""

    @property
    def critical_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == Severity.CRITICAL)

    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == Severity.WARNING)


@dataclass
class TestResult:
    total: int = 0
    passed: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)
    coverage_pct: float = 0.0
    raw_output: str = ""


@dataclass
class QualityReport:
    security_score: int = 0       # 0-100
    performance_score: int = 0
    style_score: int = 0
    test_coverage: float = 0.0
    complexity: str = "low"       # low / medium / high
    summary: str = ""
    recommendations: list[str] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    @property
    def overall_score(self) -> int:
        weights = {"security": 0.3, "performance": 0.25, "style": 0.2, "coverage": 0.25}
        coverage_score = min(100, self.test_coverage * 100)
        return int(
            self.security_score * weights["security"]
            + self.performance_score * weights["performance"]
            + self.style_score * weights["style"]
            + coverage_score * weights["coverage"]
        )


@dataclass
class TaskConfig:
    """一次 Forge 任务的完整配置"""
    requirement: str                      # 用户需求描述
    project_dir: str = "."                # 目标项目目录
    output_dir: str = "./forge-output"    # 产出目录
    language: str = "python"              # 目标语言
    max_fix_rounds: int = 3               # 最大自动修复轮次
    human_checkpoint: bool = True         # 是否在关键节点暂停等人确认
    model: str = "default"                # 使用的模型
    extra_context: str = ""               # 额外上下文信息
