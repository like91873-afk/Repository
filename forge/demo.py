"""快速演示 — 使用 Mock 后端展示完整流水线"""

from forge.models import TaskConfig
from forge.orchestrator import ForgeOrchestrator
from forge.llm import MockBackend


# ── 预设 Mock 响应 ──────────────────────────────

MOCK_DESIGN = """# 设计文档

## 整体架构
在现有 Flask 项目中添加 JWT 认证模块，采用装饰器模式保护路由。

## 模块设计
- `auth/jwt_manager.py` — JWT 令牌的生成与验证
- `auth/middleware.py` — 认证中间件（装饰器）
- `auth/routes.py` — 登录/注册/刷新令牌的 API 路径

## 接口定义
- `POST /auth/login` — 登录，返回 access_token + refresh_token
- `POST /auth/register` — 注册
- `POST /auth/refresh` — 刷新令牌
- `@require_auth` — 路由保护装饰器

## 文件清单
- `src/auth/__init__.py`
- `src/auth/jwt_manager.py`
- `src/auth/middleware.py`
- `src/auth/routes.py`

## 实现要点
- 使用 PyJWT 库
- access_token 有效期 15 分钟
- refresh_token 有效期 7 天
- 密码使用 bcrypt 哈希存储
"""

MOCK_CODE = """### FORGE_FILE:src/auth/__init__.py
from .jwt_manager import JWTManager
from .middleware import require_auth
from .routes import auth_bp
### FORGE_END

### FORGE_FILE:src/auth/jwt_manager.py
import jwt
import bcrypt
from datetime import datetime, timedelta
from typing import Optional

class JWTManager:
    def __init__(self, secret_key: str, algorithm: str = "HS256"):
        self.secret_key = secret_key
        self.algorithm = algorithm
        self.access_token_ttl = timedelta(minutes=15)
        self.refresh_token_ttl = timedelta(days=7)

    def generate_tokens(self, user_id: int, role: str = "user") -> dict:
        now = datetime.utcnow()
        access_payload = {
            "sub": user_id, "role": role, "type": "access",
            "exp": now + self.access_token_ttl, "iat": now,
        }
        refresh_payload = {
            "sub": user_id, "type": "refresh",
            "exp": now + self.refresh_token_ttl, "iat": now,
        }
        return {
            "access_token": jwt.encode(access_payload, self.secret_key, self.algorithm),
            "refresh_token": jwt.encode(refresh_payload, self.secret_key, self.algorithm),
        }

    def decode_token(self, token: str) -> Optional[dict]:
        try:
            return jwt.decode(token, self.secret_key, algorithms=[self.algorithm])
        except jwt.ExpiredSignatureError:
            return None
        except jwt.InvalidTokenError:
            return None

    @staticmethod
    def hash_password(password: str) -> str:
        return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    @staticmethod
    def check_password(password: str, hashed: str) -> bool:
        return bcrypt.checkpw(password.encode(), hashed.encode())
### FORGE_END

### FORGE_FILE:src/auth/middleware.py
from functools import wraps
from flask import request, jsonify, g
from .jwt_manager import JWTManager

def require_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get("Authorization", "").replace("Bearer ", "")
        if not token:
            return jsonify({"error": "Missing token"}), 401
        payload = JWTManager(g.jwt_secret).decode_token(token)
        if not payload or payload.get("type") != "access":
            return jsonify({"error": "Invalid or expired token"}), 401
        g.current_user = payload
        return f(*args, **kwargs)
    return decorated
### FORGE_END

### FORGE_FILE:src/auth/routes.py
from flask import Blueprint, request, jsonify, g
from .jwt_manager import JWTManager

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json()
    username = data.get("username")
    password = data.get("password")
    if not username or not password:
        return jsonify({"error": "Username and password required"}), 400
    # TODO: 查询数据库验证用户
    user_id = 1  # placeholder
    tokens = JWTManager(g.jwt_secret).generate_tokens(user_id)
    return jsonify(tokens), 200

@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json()
    # TODO: 存入数据库
    return jsonify({"message": "User registered"}), 201

@auth_bp.route("/refresh", methods=["POST"])
def refresh():
    data = request.get_json()
    token = data.get("refresh_token")
    manager = JWTManager(g.jwt_secret)
    payload = manager.decode_token(token)
    if not payload or payload.get("type") != "refresh":
        return jsonify({"error": "Invalid refresh token"}), 401
    tokens = manager.generate_tokens(payload["sub"])
    return jsonify(tokens), 200
### FORGE_END
"""

MOCK_REVIEW_PASS = """{
  "verdict": "pass",
  "summary": "代码结构清晰，JWT 实现规范，安全措施到位。建议补充数据库查询逻辑。",
  "issues": [
    {
      "file": "src/auth/routes.py",
      "line": 14,
      "severity": "info",
      "category": "logic",
      "description": "登录验证使用硬编码 user_id，缺少数据库查询",
      "suggestion": "添加数据库用户查询逻辑"
    }
  ]
}"""

MOCK_REVIEW_FIX = """{
  "verdict": "fix_and_repass",
  "summary": "存在安全和风格问题需要修复",
  "issues": [
    {
      "file": "src/auth/jwt_manager.py",
      "line": 8,
      "severity": "warning",
      "category": "security",
      "description": "secret_key 应从环境变量读取，不应作为构造函数参数直接传入",
      "suggestion": "使用 os.environ.get('JWT_SECRET') 获取密钥"
    },
    {
      "file": "src/auth/routes.py",
      "line": 14,
      "severity": "warning",
      "category": "logic",
      "description": "登录验证缺少数据库查询，硬编码 user_id",
      "suggestion": "接入 SQLAlchemy 或其他 ORM 查询用户"
    }
  ]
}"""

MOCK_TEST = """### FORGE_FILE:tests/test_jwt_manager.py
import pytest
from src.auth.jwt_manager import JWTManager

class TestJWTManager:
    def setup_method(self):
        self.manager = JWTManager("test-secret-key")

    def test_generate_tokens_returns_both(self):
        tokens = self.manager.generate_tokens(user_id=1)
        assert "access_token" in tokens
        assert "refresh_token" in tokens

    def test_decode_valid_token(self):
        tokens = self.manager.generate_tokens(user_id=42)
        payload = self.manager.decode_token(tokens["access_token"])
        assert payload["sub"] == 42
        assert payload["type"] == "access"

    def test_decode_invalid_token(self):
        result = self.manager.decode_token("invalid.token.here")
        assert result is None

    def test_hash_and_check_password(self):
        hashed = JWTManager.hash_password("mypassword")
        assert JWTManager.check_password("mypassword", hashed) is True
        assert JWTManager.check_password("wrong", hashed) is False

    def test_refresh_token_type(self):
        tokens = self.manager.generate_tokens(user_id=7)
        payload = self.manager.decode_token(tokens["refresh_token"])
        assert payload["type"] == "refresh"
### FORGE_END

### FORGE_FILE:tests/test_routes.py
import pytest
from flask import Flask
from src.auth.routes import auth_bp

@pytest.fixture
def client():
    app = Flask(__name__)
    app.config["JWT_SECRET"] = "test-secret"
    app.register_blueprint(auth_bp)
    with app.test_client() as client:
        yield client

class TestAuthRoutes:
    def test_login_missing_fields(self, client):
        resp = client.post("/auth/login", json={})
        assert resp.status_code == 400

    def test_register(self, client):
        resp = client.post("/auth/register", json={"username": "test", "password": "123"})
        assert resp.status_code == 201
### FORGE_END
"""

MOCK_WRITER = """### FORGE_FILE:docs/AUTH.md
# 认证模块

## 概述
基于 JWT 的用户认证系统，支持登录、注册和令牌刷新。

## API

### POST /auth/login
登录获取令牌。

**请求体:**
{"username": "string", "password": "string"}

**响应:**
{"access_token": "string", "refresh_token": "string"}

### POST /auth/register
注册新用户。

### POST /auth/refresh
使用 refresh_token 获取新的 access_token。

## 使用方式
```python
from src.auth import require_auth

@app.route("/protected")
@require_auth
def protected():
    user = g.current_user
    return jsonify({"user_id": user["sub"]})
```
### FORGE_END

### FORGE_FILE:CHANGELOG.md
# Changelog

## [0.1.0] - 2026-05-16
### Added
- JWT 认证模块 (src/auth/)
- 登录、注册、刷新令牌 API
- @require_auth 路由保护装饰器
- JWT 工具类（令牌生成/验证、密码哈希）
- 单元测试覆盖核心逻辑
### FORGE_END
"""


def main():
    print("🚀 Forge 演示 (Mock 后端)\n")

    mock = MockBackend(responses={
        "设计方案": MOCK_DESIGN,
        "源代码文件": MOCK_CODE,
        "审查结果": MOCK_REVIEW_PASS,
        "测试代码": MOCK_TEST,
        "文档文件": MOCK_WRITER,
    })

    task = TaskConfig(
        requirement="给 Flask 项目添加 JWT 用户认证模块，支持登录、注册和令牌刷新",
        project_dir=".",
        output_dir="./forge-demo-output",
        language="python",
        max_fix_rounds=2,
        human_checkpoint=False,
    )

    orchestrator = ForgeOrchestrator(task, mock)
    report = orchestrator.run()

    print(f"\n📁 所有产出已保存到: {task.output_dir}/")
    print(f"   查看文件: ls -la {task.output_dir}/")


if __name__ == "__main__":
    main()
