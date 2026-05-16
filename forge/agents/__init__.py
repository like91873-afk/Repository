"""Agent 实现"""

from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Any
from forge.agents.base import BaseAgent
from forge.models import (
    TaskConfig, ReviewResult, ReviewIssue, ReviewVerdict,
    Severity,
)


# ──────────────────────────────────────────────
# 🏗️ Architect — 架构设计师
# ──────────────────────────────────────────────

class ArchitectAgent(BaseAgent):
    def __init__(self, task: TaskConfig):
        super().__init__("Architect", "🏗️ 架构设计师", task)

    def get_system_prompt(self) -> str:
        return """你是一名资深软件架构师。你的职责是：
1. 分析现有项目的代码结构、依赖关系和技术栈
2. 根据用户需求，设计合理的实现方案
3. 输出清晰的设计文档，包含：文件结构、模块划分、接口定义、数据流、技术选型

输出格式要求：
- 使用 Markdown
- 包含"整体架构"、"模块设计"、"接口定义"、"文件清单"、"实现要点"五个章节
- 文件清单中列出每个需要新建或修改的文件及其职责"""

    def build_task_prompt(self, **kwargs) -> str:
        requirement = self.task.requirement
        project_tree = kwargs.get("project_tree", "")
        extra = self.task.extra_context

        return f"""## 项目需求
{requirement}

## 现有项目结构
```
{project_tree}
```

## 额外上下文
{extra if extra else "无"}

请输出完整的设计文档。"""

    def parse_output(self, raw: str) -> str:
        self.save_artifact("design.md", raw)
        self.log("设计文档已生成 → design.md")
        return raw

    def get_context_files(self) -> list[str]:
        # 扫描项目目录
        return []


# ──────────────────────────────────────────────
# 💻 Coder — 编码者
# ──────────────────────────────────────────────

class CoderAgent(BaseAgent):
    def __init__(self, task: TaskConfig):
        super().__init__("Coder", "💻 编码者", task)

    def get_system_prompt(self) -> str:
        return f"""你是一名高级 {self.task.language} 开发者。你的职责是：
1. 严格按照设计文档编写代码
2. 遵循项目的现有代码风格和命名规范
3. 每个文件用明确的标记分隔输出

输出格式要求：
- 每个文件用以下格式（必须严格遵守）：
### FORGE_FILE:path/to/file.ext
（文件内容，原样输出，不要包裹在代码块中）
### FORGE_END
- 路径相对于项目根目录
- 确保代码可直接运行，不要省略任何内容
- 不要输出文件标记之外的多余解释"""

    def build_task_prompt(self, **kwargs) -> str:
        design_doc = kwargs.get("design_doc", "")
        review_feedback = kwargs.get("review_feedback", "")
        project_tree = kwargs.get("project_tree", "")

        prompt = f"""## 设计文档
{design_doc}

## 现有项目结构
```
{project_tree}
```
"""
        if review_feedback:
            prompt += f"""
## Review 反馈（请据此修改代码）
{review_feedback}
"""
        prompt += "\n请输出所有需要的源代码文件。"
        return prompt

    def parse_output(self, raw: str) -> list[tuple[str, str]]:
        """解析出 (文件路径, 文件内容) 列表"""
        files = []
        pattern = r"### FORGE_FILE:(.+?)\n(.*?)### FORGE_END"
        for match in re.finditer(pattern, raw, re.DOTALL):
            filepath = match.group(1).strip()
            content = match.group(2).rstrip("\n")
            self.save_artifact(filepath, content)
            files.append((filepath, content))
            self.log(f"已生成 → {filepath}")
        if not files:
            self.save_artifact("output.md", raw)
            self.log("未检测到文件标记，原始输出已保存")
        return files


# ──────────────────────────────────────────────
# 🔍 Reviewer — 代码审查员
# ──────────────────────────────────────────────

class ReviewerAgent(BaseAgent):
    def __init__(self, task: TaskConfig):
        super().__init__("Reviewer", "🔍 代码审查员", task)

    def get_system_prompt(self) -> str:
        return """你是一名严格的代码审查专家。你从三个维度审查代码：

1. 🔒 Security — 安全漏洞、注入风险、硬编码密钥、权限问题
2. ⚡ Performance — 性能问题、N+1 查询、内存泄漏、不必要的循环
3. 🧹 Code Style — 命名规范、重复代码、函数过长、缺少注释

输出要求为 JSON 格式（不要包裹在 markdown 代码块中）：
{
  "verdict": "pass" | "fix_and_repass" | "reject",
  "summary": "总体评价",
  "issues": [
    {
      "file": "文件路径",
      "line": 行号或null,
      "severity": "info" | "warning" | "critical",
      "category": "security" | "performance" | "style" | "logic",
      "description": "问题描述",
      "suggestion": "修改建议"
    }
  ]
}

判定规则：
- 存在 critical 级别问题 → verdict 为 "reject"
- 仅存在 warning 级别问题 → verdict 为 "fix_and_repass"
- 无问题或仅有 info → verdict 为 "pass"
"""

    def build_task_prompt(self, **kwargs) -> str:
        code_files = kwargs.get("code_files", [])
        design_doc = kwargs.get("design_doc", "")

        prompt = f"""## 设计文档
{design_doc}

## 待审查代码
"""
        for filepath, content in code_files:
            prompt += f"\n### {filepath}\n```\n{content}\n```\n"

        prompt += "\n请输出审查结果 JSON。"
        return prompt

    def parse_output(self, raw: str) -> ReviewResult:
        # 尝试提取 JSON
        try:
            # 先尝试直接解析
            data = json.loads(raw.strip())
        except json.JSONDecodeError:
            # 尝试从 markdown 代码块中提取
            match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", raw, re.DOTALL)
            if match:
                data = json.loads(match.group(1))
            else:
                self.log("⚠️ 无法解析审查结果，判定为需要修复")
                return ReviewResult(
                    verdict=ReviewVerdict.FIX_AND_REPASS,
                    summary="审查输出解析失败，安全起见判定为需要修复",
                )

        issues = []
        for item in data.get("issues", []):
            issues.append(ReviewIssue(
                file=item.get("file", ""),
                line=item.get("line"),
                severity=Severity(item.get("severity", "info")),
                category=item.get("category", "logic"),
                description=item.get("description", ""),
                suggestion=item.get("suggestion", ""),
            ))

        verdict = ReviewVerdict(data.get("verdict", "pass"))
        result = ReviewResult(verdict=verdict, issues=issues, summary=data.get("summary", ""))

        # 保存报告
        report_lines = [f"# Review Report\n", f"**Verdict:** {verdict.value}\n", f"**Summary:** {result.summary}\n"]
        if issues:
            report_lines.append("## Issues\n")
            for i in issues:
                report_lines.append(
                    f"- [{i.severity.value.upper()}] `{i.file}` line {i.line or '?'} — "
                    f"**{i.category}**: {i.description}\n  → {i.suggestion}"
                )
        self.save_artifact("review-report.md", "\n".join(report_lines))
        self.log(f"审查完成: {verdict.value} | {result.critical_count} critical, {result.warning_count} warning")
        return result


# ──────────────────────────────────────────────
# 🧪 Tester — 测试工程师
# ──────────────────────────────────────────────

class TesterAgent(BaseAgent):
    def __init__(self, task: TaskConfig):
        super().__init__("Tester", "🧪 测试工程师", task)

    def get_system_prompt(self) -> str:
        return f"""你是一名专业的测试工程师，使用 {self.task.language} 编写测试。你的职责是：
1. 为给定代码编写全面的测试用例
2. 覆盖正常路径、边界条件和异常情况
3. 输出可直接运行的测试代码

输出格式：
- 测试文件用 ### FORGE_FILE:tests/xxx.test.ext 格式开始
- 用 ### FORGE_END 结束每个文件
- 确保测试可以直接运行
- 覆盖尽可能多的边界用例"""

    def build_task_prompt(self, **kwargs) -> str:
        code_files = kwargs.get("code_files", [])
        design_doc = kwargs.get("design_doc", "")

        prompt = f"""## 设计文档
{design_doc}

## 待测代码
"""
        for filepath, content in code_files:
            prompt += f"\n### {filepath}\n```\n{content}\n```\n"

        prompt += "\n请输出测试代码。"
        return prompt

    def parse_output(self, raw: str) -> list[tuple[str, str]]:
        files = []
        pattern = r"### FORGE_FILE:(.+?)\n(.*?)### FORGE_END"
        for match in re.finditer(pattern, raw, re.DOTALL):
            filepath = match.group(1).strip()
            content = match.group(2).rstrip("\n")
            self.save_artifact(filepath, content)
            files.append((filepath, content))
            self.log(f"测试文件 → {filepath}")
        if not files:
            self.save_artifact("tests-output.md", raw)
        return files


# ──────────────────────────────────────────────
# 📖 Writer — 文档工程师
# ──────────────────────────────────────────────

class WriterAgent(BaseAgent):
    def __init__(self, task: TaskConfig):
        super().__init__("Writer", "📖 文档工程师", task)

    def get_system_prompt(self) -> str:
        return """你是一名技术文档工程师。你的职责是：
1. 为代码模块生成清晰的 README 章节
2. 编写 API 文档（函数签名、参数说明、返回值）
3. 生成 CHANGELOG 条目
4. 补充必要的代码注释建议

输出格式：
- 用 ### FORGE_FILE:xxx.md 格式开始每个文档文件
- 用 ### FORGE_END 结束每个文件
- 语言简洁专业
- 包含使用示例"""

    def build_task_prompt(self, **kwargs) -> str:
        code_files = kwargs.get("code_files", [])
        design_doc = kwargs.get("design_doc", "")
        requirement = self.task.requirement

        prompt = f"""## 项目需求
{requirement}

## 设计文档
{design_doc}

## 代码文件
"""
        for filepath, content in code_files:
            prompt += f"\n### {filepath}\n```\n{content}\n```\n"

        prompt += "\n请输出文档文件。"
        return prompt

    def parse_output(self, raw: str) -> list[tuple[str, str]]:
        files = []
        pattern = r"### FORGE_FILE:(.+?)\n(.*?)### FORGE_END"
        for match in re.finditer(pattern, raw, re.DOTALL):
            filepath = match.group(1).strip()
            content = match.group(2).rstrip("\n")
            self.save_artifact(filepath, content)
            files.append((filepath, content))
            self.log(f"文档 → {filepath}")
        if not files:
            self.save_artifact("docs-output.md", raw)
        return files
