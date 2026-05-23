"""
数学题库管理系统 - 启动入口

功能:
  1. 上传题目图片，本地AI模型自动识别为LaTeX格式文字
  2. 自动分类打标签（题型、难度、知识点）
  3. 所有题目保存到本地JSON文件
  4. 按知识点/题型/难度多条件筛选
  5. 导出为LaTeX教案格式

使用方法:
  1. 安装 Ollama: https://ollama.com/download
  2. 拉取模型: ollama pull qwen2.5vl:3b
  3. pip install -r requirements.txt
  4. python main.py

依赖说明:
  - Ollama + qwen2.5vl:3b 视觉模型 (本地AI识别，无需API Key)
  - Gradio (Web界面)
  - 无需 PaddleOCR，无需 GPU，全程本地运行
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ui import create_ui


def main():
    """启动Gradio Web界面"""
    print("=" * 50)
    print("  数学题库管理系统")
    print("=" * 50)
    print("  启动中... 请稍候")
    print()
    port = int(os.environ.get("GRADIO_SERVER_PORT", "7860"))
    print(f"  浏览器打开后即可使用")
    print(f"  如果浏览器未自动打开，请访问 http://127.0.0.1:{port}")
    print("=" * 50)

    import gradio as gr
    app = create_ui()
    app.launch(
        inbrowser=True,
        share=False,
        server_name="127.0.0.1",
        server_port=port,
        theme=gr.themes.Soft(),
    )


if __name__ == "__main__":
    main()
