"""
本地视觉语言模型客户端 - 调用 Ollama 本地 API 实现图片转 LaTeX

原理:
  通过 Ollama (https://ollama.com) 运行本地视觉语言模型，
  将数学/几何题图片发送给模型，返回标准 LaTeX 格式文本。

  完全本地运行，不需要任何 API Key，不需要联网，不需要外部服务。

使用方法:
  1. 安装 Ollama: https://ollama.com/download
  2. 拉取视觉模型: ollama pull qwen2-vl:2b
  3. 启动 Ollama（后台自动运行）
  4. 本模块自动连接 http://localhost:11434

环境变量（可选配置）:
  LOCAL_VLM_URL     Ollama API 地址，默认 http://localhost:11434
  LOCAL_VLM_MODEL   模型名称，默认 qwen2-vl:2b
"""
import os
import base64
import json
import http.client
import urllib.request
import urllib.error


DEFAULT_BASE_URL = "http://localhost:11434"
DEFAULT_MODEL = "qwen2.5vl:3b"


class LocalVLM:
    """本地视觉语言模型客户端"""

    def __init__(self):
        self.base_url = os.environ.get("LOCAL_VLM_URL", DEFAULT_BASE_URL).rstrip("/")
        self.model = os.environ.get("LOCAL_VLM_MODEL", DEFAULT_MODEL)
        self.available = self._check_available()

    def _check_available(self):
        """检查 Ollama 服务是否可用"""
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags")
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode())
                models = [m["name"] for m in data.get("models", [])]
                # 检查是否有视觉模型可用（匹配模型名前缀）
                for m in models:
                    if m.startswith("qwen2.5vl") or m.startswith("qwen2-vl") or m.startswith("llava") or m.startswith("bakllava"):
                        self.model = m
                        return True
                # 如果没有匹配的视觉模型，但服务可用，使用默认模型名
                # 调用时会检查具体模型是否已拉取
                return True
        except (urllib.error.URLError, urllib.error.HTTPError,
                ConnectionRefusedError, OSError, json.JSONDecodeError):
            return False

    def image_to_latex(self, image_path):
        """将数学题图片转为 LaTeX 格式文本

        Args:
            image_path: 图片文件路径

        Returns:
            (text, error): (成功返回文本, None) 或 (None, 错误信息)
        """
        if not self.available:
            return None, (
                "Ollama 服务未运行。\n\n"
                "请先安装 Ollama:\n"
                "1. 打开 https://ollama.com/download 下载安装\n"
                "2. 启动 Ollama（开始菜单中找到 Ollama 并运行）\n"
                "3. 打开终端执行: ollama pull qwen2-vl:2b\n"
                "4. 重新打开本系统"
            )

        if not image_path or not os.path.exists(image_path):
            return None, f"图片文件不存在: {image_path}"

        try:
            with open(image_path, 'rb') as f:
                img_b64 = base64.b64encode(f.read()).decode('utf-8')

            payload = {
                "model": self.model,
                "prompt": (
                    "你是一个数学OCR助手。请完整识别图片中的数学题目。\n\n"
                    "输出要求:\n"
                    "1. 用自然语言输出题目文字，数学公式用 $$ 包裹\n"
                    "2. 保留所有中文、数字、数学符号\n"
                    "3. 几何题要描述图形关系（如「三角形ABC」「圆O」「AB⊥CD」）\n"
                    "4. 选择题保留所有选项\n"
                    "5. 证明题、计算题保留完整题干\n"
                    "6. 直接输出题目内容，不要额外说明，不要加引号"
                ),
                "images": [img_b64],
                "stream": False,
                "options": {
                    "temperature": 0.1,
                    "num_predict": 4096,
                },
            }

            data = json.dumps(payload).encode('utf-8')
            req = urllib.request.Request(
                f"{self.base_url}/api/generate",
                data=data,
                headers={"Content-Type": "application/json"},
            )

            with urllib.request.urlopen(req, timeout=180) as resp:
                result = json.loads(resp.read().decode())

            text = result.get("response", "").strip()

            if not text:
                return None, "模型返回了空结果，请检查图片是否清晰"

            return text, None

        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, (
                    f"模型 '{self.model}' 未找到，请先拉取模型:\n"
                    f"ollama pull {self.model}"
                )
            return None, f"Ollama HTTP 错误 ({e.code})"
        except urllib.error.URLError as e:
            return None, f"无法连接 Ollama: {e.reason}"
        except json.JSONDecodeError:
            return None, "Ollama 返回了非法的响应数据"
        except Exception as e:
            return None, f"调用失败: {type(e).__name__}: {str(e)}"
