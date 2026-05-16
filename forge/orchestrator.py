"""Forge 核心编排器 — 管理多 Agent 流水线"""

from __future__ import annotations
import os
import subprocess
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional

from forge.models import (
    TaskConfig, ReviewResult, ReviewVerdict,
    TestResult, QualityReport, Severity,
)
from forge.agents import (
    ArchitectAgent, CoderAgent, ReviewerAgent,
    TesterAgent, WriterAgent,
)
from forge.agents.base import BaseAgent
from forge.llm import LLMBackend


@dataclass
class PipelineState:
    """流水线运行状态"""
    stage: str = "init"
    fix_round: int = 0
    design_doc: str = ""
    code_files: list[tuple[str, str]] = field(default_factory=list)
    test_files: list[tuple[str, str]] = field(default_factory=list)
    review_result: Optional[ReviewResult] = None
    test_result: Optional[TestResult] = None
    quality_report: Optional[QualityReport] = None
    aborted: bool = False
    abort_reason: str = ""


class ForgeOrchestrator:
    """Forge 主编排器"""

    STAGES = ["architect", "coder", "reviewer", "tester", "writer", "report"]

    def __init__(self, task: TaskConfig, llm: LLMBackend):
        self.task = task
        self.llm = llm
        self.state = PipelineState()
        self.workspace = Path(task.output_dir)
        self.workspace.mkdir(parents=True, exist_ok=True)

        # 初始化所有 Agent
        self.architect = ArchitectAgent(task)
        self.coder = CoderAgent(task)
        self.reviewer = ReviewerAgent(task)
        self.tester = TesterAgent(task)
        self.writer = WriterAgent(task)

    # ── 主入口 ──────────────────────────────────

    def run(self) -> QualityReport:
        """执行完整流水线"""
        self._banner()

        # 1. 架构设计
        self._run_architect()
        if self.state.aborted:
            return self._abort_report()

        # 2. 编码
        self._run_coder()
        if self.state.aborted:
            return self._abort_report()

        # 3. 审查 (可能循环)
        self._run_review_loop()
        if self.state.aborted:
            return self._abort_report()

        # 4. 测试
        self._run_tester()
        if self.state.aborted:
            return self._abort_report()

        # 5. 文档
        self._run_writer()

        # 6. 质量报告
        report = self._generate_report()
        self._print_report(report)
        return report

    # ── 各阶段执行 ────────────────────────────────

    def _run_architect(self):
        self.state.stage = "architect"
        self._step_header("Architect", "架构设计")

        project_tree = self._scan_project()
        prompt = self.architect.build_task_prompt(project_tree=project_tree)

        self.architect.log("正在分析项目结构并设计方案...")
        raw = self.llm.chat(self.architect.get_system_prompt(), prompt)
        self.state.design_doc = self.architect.parse_output(raw)

        if self.task.human_checkpoint:
            self._checkpoint("架构设计完成", "design.md")

    def _run_coder(self, review_feedback: str = ""):
        self.state.stage = "coder"
        self._step_header("Coder", "编码实现")

        project_tree = self._scan_project()
        prompt = self.coder.build_task_prompt(
            design_doc=self.state.design_doc,
            review_feedback=review_feedback,
            project_tree=project_tree,
        )

        self.coder.log("正在编写代码...")
        raw = self.llm.chat(self.coder.get_system_prompt(), prompt)
        self.state.code_files = self.coder.parse_output(raw)
        self.coder.log(f"共生成 {len(self.state.code_files)} 个文件")

    def _run_reviewer(self) -> ReviewResult:
        self.state.stage = "reviewer"
        self._step_header("Reviewer", "代码审查")

        prompt = self.reviewer.build_task_prompt(
            code_files=self.state.code_files,
            design_doc=self.state.design_doc,
        )

        self.reviewer.log("正在审查代码...")
        raw = self.llm.chat(self.reviewer.get_system_prompt(), prompt)
        result = self.reviewer.parse_output(raw)
        self.state.review_result = result
        return result

    def _run_review_loop(self):
        """审查-修复循环"""
        while self.state.fix_round <= self.task.max_fix_rounds:
            result = self._run_reviewer()

            if result.verdict == ReviewVerdict.PASS:
                self.reviewer.log("✅ 审查通过")
                break

            elif result.verdict == ReviewVerdict.FIX_AND_REPASS:
                self.state.fix_round += 1
                if self.state.fix_round > self.task.max_fix_rounds:
                    self.reviewer.log(f"⚠️ 已达最大修复轮次 ({self.task.max_fix_rounds})，强制通过")
                    break

                self.reviewer.log(f"🔄 存在 warning，进入第 {self.state.fix_round} 轮修复...")
                feedback = self._format_review_feedback(result)
                self._run_coder(review_feedback=feedback)

            elif result.verdict == ReviewVerdict.REJECT:
                if self.state.fix_round >= self.task.max_fix_rounds:
                    self.reviewer.log("❌ 审查拒绝且已达最大修复轮次，终止流程")
                    self.state.aborted = True
                    self.state.abort_reason = f"审查拒绝: {result.summary}"
                    break

                self.state.fix_round += 1
                self.reviewer.log(f"❌ 审查拒绝，进入第 {self.state.fix_round} 轮重写...")
                feedback = self._format_review_feedback(result)
                self._run_coder(review_feedback=feedback)

    def _run_tester(self):
        self.state.stage = "tester"
        self._step_header("Tester", "测试")

        prompt = self.tester.build_task_prompt(
            code_files=self.state.code_files,
            design_doc=self.state.design_doc,
        )

        self.tester.log("正在编写测试用例...")
        raw = self.llm.chat(self.tester.get_system_prompt(), prompt)
        self.state.test_files = self.tester.parse_output(raw)
        self.tester.log(f"共生成 {len(self.state.test_files)} 个测试文件")

    def _run_writer(self):
        self.state.stage = "writer"
        self._step_header("Writer", "文档生成")

        prompt = self.writer.build_task_prompt(
            code_files=self.state.code_files,
            design_doc=self.state.design_doc,
        )

        self.writer.log("正在生成文档...")
        raw = self.llm.chat(self.writer.get_system_prompt(), prompt)
        self.writer.parse_output(raw)

    # ── 质量报告 ────────────────────────────────

    def _generate_report(self) -> QualityReport:
        self.state.stage = "report"
        review = self.state.review_result

        # 基于审查结果计算各项评分
        if review:
            critical = review.critical_count
            warning = review.warning_count

            # 安全评分：critical 问题每个扣 20，warning 每个扣 5
            security_issues = [i for i in review.issues if i.category == "security"]
            sec_deductions = sum(20 if i.severity == Severity.CRITICAL else 5 for i in security_issues)
            security_score = max(0, 100 - sec_deductions)

            # 性能评分
            perf_issues = [i for i in review.issues if i.category == "performance"]
            perf_deductions = sum(15 if i.severity == Severity.CRITICAL else 5 for i in perf_issues)
            performance_score = max(0, 100 - perf_deductions)

            # 风格评分
            style_issues = [i for i in review.issues if i.category in ("style", "logic")]
            style_deductions = sum(10 if i.severity == Severity.CRITICAL else 3 for i in style_issues)
            style_score = max(0, 100 - style_deductions)

            # 复杂度
            if critical > 3:
                complexity = "high"
            elif critical > 0 or warning > 5:
                complexity = "medium"
            else:
                complexity = "low"

            summary = review.summary
            recommendations = [i.suggestion for i in review.issues if i.severity == Severity.CRITICAL][:5]
        else:
            security_score = performance_score = style_score = 80
            complexity = "unknown"
            summary = "未执行审查"
            recommendations = []

        report = QualityReport(
            security_score=security_score,
            performance_score=performance_score,
            style_score=style_score,
            test_coverage=0.0,  # 实际覆盖率需要运行测试工具获取
            complexity=complexity,
            summary=summary,
            recommendations=recommendations,
        )

        self._save_report(report)
        return report

    def _save_report(self, report: QualityReport):
        lines = [
            "# Forge 质量报告\n",
            f"**时间:** {report.timestamp}",
            f"**需求:** {self.task.requirement[:100]}",
            f"**总评分:** {report.overall_score}/100\n",
            "## 评分详情\n",
            f"| 维度 | 分数 |",
            f"|------|------|",
            f"| 🔒 安全 | {report.security_score}/100 |",
            f"| ⚡ 性能 | {report.performance_score}/100 |",
            f"| 🧹 风格 | {report.style_score}/100 |",
            f"| 🧪 覆盖率 | {report.test_coverage:.0%} |",
            f"| 📊 复杂度 | {report.complexity} |",
        ]
        if report.recommendations:
            lines.append("\n## 改进建议\n")
            for r in report.recommendations:
                lines.append(f"- {r}")

        self.workspace.joinpath("quality-report.md").write_text(
            "\n".join(lines), encoding="utf-8"
        )

    # ── 工具方法 ─────────────────────────────────

    def _scan_project(self) -> str:
        """扫描项目目录结构"""
        project = Path(self.task.project_dir)
        if not project.exists():
            return "(空项目)"

        lines = []
        skip = {".git", "node_modules", "__pycache__", ".venv", "venv", ".tox", "dist", "build", "forge-output", "forge-demo-output"}

        for root, dirs, files in os.walk(project):
            dirs[:] = [d for d in dirs if d not in skip]
            depth = Path(root).relative_to(project).parts
            indent = "  " * len(depth)
            if depth:
                lines.append(f"{indent}{depth[-1]}/")
            for f in sorted(files):
                lines.append(f"{indent}  {f}")
            if len(lines) > 200:
                lines.append("  ... (截断)")
                break

        return "\n".join(lines)

    def _format_review_feedback(self, result: ReviewResult) -> str:
        """将审查结果格式化为给 Coder 的反馈"""
        lines = ["以下是审查发现的问题，请逐一修复：\n"]
        for i, issue in enumerate(result.issues, 1):
            lines.append(
                f"{i}. [{issue.severity.value.upper()}] `{issue.file}`"
                f"{f' line {issue.line}' if issue.line else ''}\n"
                f"   问题: {issue.description}\n"
                f"   建议: {issue.suggestion}\n"
            )
        return "\n".join(lines)

    def _checkpoint(self, title: str, artifact: str):
        """人类检查点"""
        path = self.workspace / artifact
        print(f"\n{'='*50}")
        print(f"⏸️  检查点: {title}")
        print(f"   产出: {path}")
        if path.exists():
            content = path.read_text(errors="replace")
            preview = content[:500] + ("..." if len(content) > 500 else "")
            print(f"   预览:\n{preview}")
        print(f"{'='*50}")

        try:
            choice = input("   继续? [Y/n] ").strip().lower()
            if choice == "n":
                self.state.aborted = True
                self.state.abort_reason = "用户在检查点中止"
                print("   ❌ 已中止")
            else:
                print("   ✅ 继续执行...")
        except EOFError:
            pass  # 非交互模式自动继续

    def _banner(self):
        print("""
╔══════════════════════════════════════════╗
║           ⚒️  Forge v0.1.0               ║
║     多智能体自主编程系统                  ║
╚══════════════════════════════════════════╝
""")
        print(f"  📋 需求: {self.task.requirement[:80]}")
        print(f"  📁 项目: {self.task.project_dir}")
        print(f"  📂 产出: {self.task.output_dir}")
        print(f"  🔤 语言: {self.task.language}")
        print(f"  🔄 最大修复轮次: {self.task.max_fix_rounds}")
        print()

    def _step_header(self, agent_name: str, title: str):
        print(f"\n{'─'*50}")
        print(f"  ▶ [{agent_name}] {title}")
        print(f"{'─'*50}")

    def _print_report(self, report: QualityReport):
        def bar(score: int) -> str:
            blocks = max(1, score // 25) if score > 0 else 0
            return "████" * blocks + "░░░░" * (4 - blocks)

        print(f"""
╔══════════════════════════════════════════╗
║           📊 Forge 质量报告              ║
╠══════════════════════════════════════════╣
║  🔒 Security     {report.security_score:>3}/100  {bar(report.security_score):<20} ║
║  ⚡ Performance   {report.performance_score:>3}/100  {bar(report.performance_score):<20} ║
║  🧹 Style        {report.style_score:>3}/100  {bar(report.style_score):<20} ║
║  🧪 Coverage     {report.test_coverage:>3.0%}       {bar(int(report.test_coverage * 100)):<20} ║
║  📊 Complexity   {report.complexity:<10}                     ║
╠══════════════════════════════════════════╣
║  总评分: {report.overall_score}/100                              ║
╚══════════════════════════════════════════╝
""")
        if report.recommendations:
            print("  改进建议:")
            for r in report.recommendations:
                print(f"    • {r}")

    def _abort_report(self) -> QualityReport:
        report = QualityReport(
            security_score=0, performance_score=0, style_score=0,
            summary=f"流程中止: {self.state.abort_reason}",
        )
        self._save_report(report)
        print(f"\n❌ Forge 流程中止: {self.state.abort_reason}")
        return report
