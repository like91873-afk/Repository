#!/usr/bin/env python3
"""Forge CLI — 多智能体自主编程系统"""

import argparse
import sys
from pathlib import Path

from forge.models import TaskConfig
from forge.orchestrator import ForgeOrchestrator
from forge.llm import DirectAPIBackend, OpenClawBackend, MockBackend


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="forge",
        description="Forge — 多智能体自主编程系统",
    )
    p.add_argument("requirement", help="功能需求描述")
    p.add_argument("-d", "--project-dir", default=".", help="目标项目目录 (默认当前目录)")
    p.add_argument("-o", "--output", default="./forge-output", help="产出目录 (默认 ./forge-output)")
    p.add_argument("-l", "--language", default="python", help="目标语言 (默认 python)")
    p.add_argument("--max-fix", type=int, default=3, help="最大审查修复轮次 (默认 3)")
    p.add_argument("--no-checkpoint", action="store_true", help="跳过人类检查点，全自动运行")
    p.add_argument("--model", default="default", help="使用的模型")

    # LLM 后端选择
    backend = p.add_argument_group("LLM 后端")
    backend.add_argument("--backend", choices=["openclaw", "api", "mock"], default="openclaw",
                         help="LLM 后端 (默认 openclaw)")
    backend.add_argument("--api-url", help="API 地址 (backend=api 时必填)")
    backend.add_argument("--api-key", help="API Key (backend=api 时必填)")
    backend.add_argument("--timeout", type=int, default=300, help="单次 LLM 调用超时秒数 (默认 300)")

    return p


def create_llm(args) -> "LLMBackend":
    if args.backend == "openclaw":
        return OpenClawBackend(model=args.model, timeout=args.timeout)
    elif args.backend == "api":
        if not args.api_url or not args.api_key:
            print("错误: --backend api 需要同时指定 --api-url 和 --api-key")
            sys.exit(1)
        return DirectAPIBackend(
            api_url=args.api_url, api_key=args.api_key,
            model=args.model, timeout=args.timeout,
        )
    elif args.backend == "mock":
        return MockBackend()
    else:
        print(f"未知后端: {args.backend}")
        sys.exit(1)


def main():
    parser = build_parser()
    args = parser.parse_args()

    task = TaskConfig(
        requirement=args.requirement,
        project_dir=args.project_dir,
        output_dir=args.output,
        language=args.language,
        max_fix_rounds=args.max_fix,
        human_checkpoint=not args.no_checkpoint,
        model=args.model,
    )

    llm = create_llm(args)
    orchestrator = ForgeOrchestrator(task, llm)

    try:
        report = orchestrator.run()
        sys.exit(0 if report.overall_score >= 60 else 1)
    except KeyboardInterrupt:
        print("\n\n⚠️ 用户中断")
        sys.exit(130)


if __name__ == "__main__":
    main()
