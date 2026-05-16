# ⚒️ Forge — 多智能体自主编程系统

你提需求，AI 自动完成 **设计 → 编码 → 审查 → 测试 → 文档** 全流程。

## 快速开始

```bash
# 运行演示（Mock 后端，无需 API）
cd /root/.openclaw/workspace
python -m forge.demo

# 使用 OpenClaw 后端
python -m forge.cli "给当前项目添加用户认证模块" --project-dir ./my-project

# 使用自定义 API
python -m forge.cli "添加 REST API" --backend api --api-url https://api.example.com --api-key sk-xxx
```

## 架构

```
用户需求 → Architect → Coder → Reviewer ⇄ Coder (最多3轮) → Tester → Writer → 质量报告
```

## 项目结构

```
forge/
├── __init__.py          # 包入口
├── models.py            # 数据模型
├── llm.py               # LLM 后端接口
├── orchestrator.py      # 核心编排器
├── cli.py               # CLI 入口
├── demo.py              # 演示脚本
└── agents/
    ├── __init__.py      # Agent 实现
    └── base.py          # Agent 基类
```

## LLM 后端

| 后端 | 说明 | 用法 |
|------|------|------|
| `openclaw` | 通过 OpenClaw 调用 | 默认，无需配置 |
| `api` | 兼容 OpenAI 的 API | 需指定 `--api-url` `--api-key` |
| `mock` | 模拟响应 | 用于测试和演示 |
