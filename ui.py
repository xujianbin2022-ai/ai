"""
用户界面 - 基于Gradio的Web界面（稳定版）
所有操作同步执行，无异步/无队列，确保稳定不卡死

核心设计:
  - 所有事件处理函数都是同步的 (def, 非 async def)
  - 无 yield 生成器，无 asyncio
  - 不启用 Gradio 队列，避免队列阻塞
  - 每个按钮点击直接执行，实时返回结果
  - 无外部API依赖，无需API Key，全程本地运行
"""
import os
import shutil
import tempfile
from datetime import datetime

import gradio as gr

from local_vlm import LocalVLM
from classifier import MathClassifier
from storage import ProblemStorage
from exporter import LatexExporter

# ========== 全局单例 ==========
_vlm = None
_classifier = None
_storage = None
_exporter = None


def get_vlm():
    global _vlm
    if _vlm is None:
        _vlm = LocalVLM()
    return _vlm


def get_classifier():
    global _classifier
    if _classifier is None:
        _classifier = MathClassifier()
    return _classifier


def get_storage():
    global _storage
    if _storage is None:
        _storage = ProblemStorage()
    return _storage


def get_exporter():
    global _exporter
    if _exporter is None:
        _exporter = LatexExporter()
    return _exporter


# ========== 常量 ==========
TYPE_CHOICES = ["选择题", "填空题", "解答题", "证明题", "计算题"]
DIFFICULTY_CHOICES = [
    ("★☆☆☆☆ 基础题(1)", "1"),
    ("★★☆☆☆☆ 基础题(2)", "2"),
    ("★★★☆☆☆☆ 中档题(3)", "3"),
    ("★★★★☆☆ 中档题(4)", "4"),
    ("★★★★★ 压轴题(5)", "5"),
]
DIFF_LABEL_MAP = {"1": "基础题", "2": "基础题", "3": "中档题", "4": "中档题", "5": "压轴题"}

# 知识点缓存
_ALL_KP_CHOICES = None


def get_all_kp_choices():
    global _ALL_KP_CHOICES
    if _ALL_KP_CHOICES is None:
        _ALL_KP_CHOICES = [(p, p) for p in get_classifier().get_all_knowledge_points()]
    return _ALL_KP_CHOICES


def _save_image_permanent(image_path):
    """将临时图片复制到 uploads/，返回持久化路径"""
    if not image_path:
        return ""
    try:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        ext = os.path.splitext(image_path)[1] or '.png'
        filename = f"problem_{timestamp}{ext}"
        save_path = os.path.join('uploads', filename)
        os.makedirs('uploads', exist_ok=True)
        shutil.copy2(image_path, save_path)
        return save_path
    except Exception as e:
        print(f"[UI] 保存图片失败: {e}")
        return ""


# =======================================================================
#  Tab 1: 题目录入
# =======================================================================

def _recognize_click_handler(image_path):
    """本地视觉模型识别 — 将图片转为LaTeX格式文本"""
    if not image_path:
        return ("请先上传题目图片", "", "选择题", [], "3", None, "")

    saved_path = _save_image_permanent(image_path)
    local_path = saved_path or image_path

    vlm = get_vlm()
    if not vlm.available:
        return ("⚠️ 本地视觉模型未运行\n\n"
                "请先安装 Ollama 并拉取模型:\n"
                "1. 打开 https://ollama.com/download 下载安装\n"
                "2. 运行: ollama pull qwen2-vl:2b\n"
                "3. 启动 Ollama 后重试",
                "", "选择题", [], "3", local_path, saved_path)

    try:
        text, err = vlm.image_to_latex(local_path)
    except Exception as e:
        return (f"❌ 识别异常: {e}", "", "选择题", [], "3", local_path, saved_path)

    if err:
        return (f"❌ 识别失败: {err}", "", "选择题", [], "3", local_path, saved_path)

    if not text or not text.strip():
        return ("❌ 未识别到内容，请检查图片是否清晰", "", "选择题", [], "3", local_path, saved_path)

    try:
        result = get_classifier().classify(text)
    except Exception as e:
        return (f"❌ 自动分类失败: {e}", text, "选择题", [], "3", local_path, saved_path)

    return (f"✅ 识别完成（{len(text)}字符），已自动分类",
            text, result['type'],
            result['knowledge_points'], str(result['difficulty']),
            local_path, saved_path)


_SAVE_LOCK = False


def _save_click_handler(problem_text, answer, solution, prob_type,
                        difficulty, knowledge_points, source, notes,
                        image_path, geometry_image):
    """保存题目到题库"""
    global _SAVE_LOCK
    if _SAVE_LOCK:
        return "⏳ 正在保存中，请勿重复点击..."
    if not problem_text or not problem_text.strip():
        return "❌ 请填写题目内容"

    # 确定配图路径：优先用识别已保存的，否则用几何图上传
    final_image = image_path or ""
    if not final_image and geometry_image:
        final_image = _save_image_permanent(geometry_image)

    _SAVE_LOCK = True
    try:
        storage = get_storage()
        diff_int = int(difficulty)
        diff_label = DIFF_LABEL_MAP.get(difficulty, "中档题")

        if isinstance(knowledge_points, str):
            kps = [knowledge_points] if knowledge_points else []
        elif isinstance(knowledge_points, (list, tuple)):
            kps = list(knowledge_points)
        else:
            kps = []

        problem = {
            'problem_text': problem_text.strip(),
            'raw_text': problem_text.strip(),
            'answer': answer.strip() if answer else '',
            'solution': solution.strip() if solution else '',
            'type': prob_type,
            'difficulty': diff_int,
            'difficulty_label': diff_label,
            'knowledge_points': kps,
            'image_path': final_image,
            'source': source.strip() if source else '',
            'notes': notes.strip() if notes else '',
        }

        pid = storage.add(problem)
        if pid:
            return f"✅ 保存成功！题目ID: {pid}"
        return "❌ 保存失败，请重试"
    finally:
        _SAVE_LOCK = False


# =======================================================================
#  Tab 2: 题目管理
# =======================================================================

def _problems_to_table(problems):
    if not problems:
        return [["（无匹配结果）", "", "", "", ""]]
    rows = []
    for p in problems:
        text_preview = p.get('problem_text', '')[:50]
        if len(p.get('problem_text', '')) > 50:
            text_preview += '…'
        kp_list = p.get('knowledge_points', [])
        kp_short = '；'.join(kp_list[:2])
        if len(kp_list) > 2:
            kp_short += '…'
        rows.append([
            p.get('id', ''),
            p.get('type', ''),
            p.get('difficulty_label', '') + f"({p.get('difficulty', 3)}级)",
            text_preview,
            kp_short,
        ])
    return rows


def _filter_click_handler(prob_type, diff_label, kp, keyword):
    try:
        storage = get_storage()
        filters = {}
        if prob_type and prob_type != '全部':
            filters['type'] = prob_type
        if diff_label and diff_label != '全部':
            filters['difficulty_label'] = diff_label
        if kp and kp != '全部':
            filters['knowledge_point'] = kp
        if keyword and keyword.strip():
            filters['keyword'] = keyword.strip()

        problems = storage.list(filters) if filters else storage.list()
        return gr.Dataframe(
            value=_problems_to_table(problems),
            headers=["ID", "题型", "难度", "题目", "知识点"],
        )
    except Exception as e:
        print(f"[UI] 筛选出错: {e}")
        return gr.Dataframe(
            value=[["加载失败", "", "", "", ""]],
            headers=["ID", "题型", "难度", "题目", "知识点"],
        )


def _load_problem_click_handler(problem_id):
    if not problem_id:
        return ("", "", "", "", "3", [], "", "", None, "请输入题目ID")
    try:
        p = get_storage().get(problem_id)
        if not p:
            return ("", "", "", "", "3", [], "", "", None,
                    f"❌ 未找到ID为 {problem_id} 的题目")
        diff_val = str(p.get('difficulty', 3))
        img_path = p.get('image_path', '')
        display_img = img_path if (img_path and os.path.exists(img_path)) else None
        return (p.get('problem_text', ''), p.get('answer', ''),
                p.get('solution', ''), p.get('type', ''),
                diff_val, p.get('knowledge_points', []),
                p.get('source', ''), p.get('notes', ''),
                display_img,
                f"✅ 已加载: {problem_id}")
    except Exception as e:
        print(f"[UI] 加载出错: {e}")
        return ("", "", "", "", "3", [], "", "", None,
                f"❌ 加载出错: {str(e)}")


def _update_click_handler(problem_id, problem_text, answer, solution,
                          prob_type, difficulty, knowledge_points,
                          source, notes):
    if not problem_id:
        return "❌ 请先加载题目", gr.Dataframe(value=[], headers=[])
    try:
        storage = get_storage()
        diff_int = int(difficulty)
        diff_label = DIFF_LABEL_MAP.get(difficulty, "中档题")
        if isinstance(knowledge_points, str):
            kps = [knowledge_points] if knowledge_points else []
        elif isinstance(knowledge_points, (list, tuple)):
            kps = list(knowledge_points)
        else:
            kps = []

        data = {
            'problem_text': problem_text.strip(),
            'answer': answer.strip(),
            'solution': solution.strip(),
            'type': prob_type,
            'difficulty': diff_int,
            'difficulty_label': diff_label,
            'knowledge_points': kps,
            'source': source.strip(),
            'notes': notes.strip(),
        }
        ok = storage.update(problem_id, data)
        all_problems = storage.list()
        if ok:
            return (f"✅ 更新成功: {problem_id}",
                    gr.Dataframe(value=_problems_to_table(all_problems),
                                headers=["ID", "题型", "难度", "题目", "知识点"]))
        return (f"❌ 更新失败",
                gr.Dataframe(value=_problems_to_table(storage.list()),
                            headers=["ID", "题型", "难度", "题目", "知识点"]))
    except Exception as e:
        print(f"[UI] 更新出错: {e}")
        return f"❌ 更新出错: {str(e)}", gr.Dataframe(value=[])


def _delete_click_handler(problem_id):
    if not problem_id:
        return ("❌ 请先加载题目",
                gr.Dataframe(value=[], headers=[]),
                "", "", "", "", "3", [], "", "", None)
    try:
        storage = get_storage()
        ok = storage.delete(problem_id)
        if ok:
            all_problems = storage.list()
            return (f"✅ 已删除: {problem_id}",
                    gr.Dataframe(value=_problems_to_table(all_problems),
                                headers=["ID", "题型", "难度", "题目", "知识点"]),
                    "", "", "", "选择题", "3", [], "", "", None)
        return (f"❌ 删除失败",
                gr.Dataframe(value=[], headers=[]),
                "", "", "", "选择题", "3", [], "", "", None)
    except Exception as e:
        print(f"[UI] 删除出错: {e}")
        return (f"❌ 删除出错: {str(e)}",
                gr.Dataframe(value=[], headers=[]),
                "", "", "", "选择题", "3", [], "", "", None)


# =======================================================================
#  Tab 3: LaTeX导出
# =======================================================================

def _export_click_handler(prob_type, diff_label, kp, keyword,
                          group_by, title, author):
    try:
        storage = get_storage()
        filters = {}
        if prob_type and prob_type != '全部':
            filters['type'] = prob_type
        if diff_label and diff_label != '全部':
            filters['difficulty_label'] = diff_label
        if kp and kp != '全部':
            filters['knowledge_point'] = kp
        if keyword and keyword.strip():
            filters['keyword'] = keyword.strip()

        problems = storage.list(filters) if filters else storage.list()
        if not problems:
            return "（无匹配题目，请调整筛选条件）"

        group_map = {
            "按题型": "type", "按难度": "difficulty",
            "按知识点": "knowledge_point", "不分组": "none",
        }
        gb = group_map.get(group_by, "type")

        latex = get_exporter().export(problems,
                                      title or "数学题库练习",
                                      author or "", gb)
        return latex
    except Exception as e:
        print(f"[UI] 导出出错: {e}")
        return f"❌ 导出出错: {str(e)}"


def _save_tex_click_handler(latex_content):
    if not latex_content or latex_content.startswith(("（无", "❌")):
        return None
    try:
        tmp = tempfile.NamedTemporaryFile(mode='w', suffix='.tex',
                                          encoding='utf-8', delete=False)
        tmp.write(latex_content)
        tmp.close()
        return tmp.name
    except Exception as e:
        print(f"[UI] 保存TeX文件出错: {e}")
        return None


# =======================================================================
#  Tab 4: 统计分析
# =======================================================================

def _refresh_stats_handler():
    try:
        stats = get_storage().get_statistics()
        total = stats['total']
        if total == 0:
            return "## 📊 统计分析\n\n题库为空，请先录入题目。"

        lines = [f"## 📊 统计分析\n", f"**题目总数**: {total}\n"]

        lines.append("\n### 按题型分布\n| 题型 | 数量 |\n|------|------|\n")
        for t, n in sorted(stats['by_type'].items()):
            bar = "█" * min(n, 30)
            lines.append(f"| {t} | {n} {bar} |\n")

        lines.append("\n### 按难度分布\n| 难度 | 数量 |\n|------|------|\n")
        for d in ["基础题", "中档题", "压轴题"]:
            n = stats['by_difficulty'].get(d, 0)
            if n > 0:
                bar = "█" * min(n, 30)
                lines.append(f"| {d} | {n} {bar} |\n")

        if stats['by_knowledge']:
            lines.append("\n### 热门知识点 (TOP 10)\n| 知识点 | 数量 |\n|--------|------|\n")
            for kp, n in list(stats['by_knowledge'].items())[:10]:
                display = ' > '.join(kp.split('-'))
                bar = "█" * min(n, 30)
                lines.append(f"| {display} | {n} {bar} |\n")

        return "".join(lines)
    except Exception as e:
        print(f"[UI] 统计出错: {e}")
        return f"❌ 统计加载失败: {str(e)}"


# =======================================================================
#  构建界面
# =======================================================================

def create_ui():
    """创建Gradio应用 — 纯同步，无异步/队列"""
    kp_choices = get_all_kp_choices()
    filter_kp_all = [("全部知识点", "全部")] + kp_choices

    with gr.Blocks(title="数学题库管理系统") as app:
        gr.Markdown(
            "# 📐 数学题库管理系统\n"
            "上传图片 → 本地AI识别 → 智能分类 → 筛选导出LaTeX教案"
        )

        # ===== Tab 1: 题目录入 =====
        with gr.Tab("📝 题目录入"):
            recognize_status = gr.Textbox(
                label="状态", interactive=False,
                value="上传图片后点击「AI识别」，需要本地 Ollama 服务",
            )

            with gr.Row(equal_height=False):
                with gr.Column(scale=1):
                    image_input = gr.Image(
                        label="上传题目图片", type="filepath", height=300,
                    )
                    recognize_btn = gr.Button("🤖 AI识别（本地模型）", variant="primary")

                with gr.Column(scale=1):
                    problem_text = gr.Textbox(
                        label="题目内容", lines=6,
                        placeholder="识别结果将显示在这里，可手动修改...",
                    )
                    with gr.Row():
                        answer_text = gr.Textbox(label="答案", lines=2)
                        solution_text = gr.Textbox(label="解析过程", lines=2)

            gr.Markdown("---\n### 手动填写 / 修改")
            with gr.Row():
                type_dropdown = gr.Dropdown(
                    label="题型", choices=TYPE_CHOICES, value="选择题",
                )
                diff_dropdown = gr.Dropdown(
                    label="难度", choices=DIFFICULTY_CHOICES, value="3",
                )

            kp_dropdown = gr.Dropdown(
                label="知识点（可多选）", choices=kp_choices,
                multiselect=True, allow_custom_value=True,
            )

            with gr.Row():
                source_text = gr.Textbox(label="来源", placeholder="可选")
                notes_text = gr.Textbox(label="备注", placeholder="可选")

            gr.Markdown("---\n**几何题配图**（仅几何题需要上传图形，其他题型留空）")
            geometry_image = gr.Image(
                label="几何图形图片", type="filepath", height=200,
            )

            hidden_image_path = gr.Textbox(visible=False, value="")

            with gr.Row():
                save_btn = gr.Button("💾 保存题目", variant="primary", size="lg")
                save_status = gr.Textbox(label="保存结果", interactive=False)

            # ---- 事件绑定 ----
            recognize_btn.click(
                fn=_recognize_click_handler,
                inputs=[image_input],
                outputs=[recognize_status, problem_text, type_dropdown,
                         kp_dropdown, diff_dropdown, image_input,
                         hidden_image_path],
            )

            save_btn.click(
                fn=_save_click_handler,
                inputs=[problem_text, answer_text, solution_text,
                        type_dropdown, diff_dropdown, kp_dropdown,
                        source_text, notes_text,
                        hidden_image_path, geometry_image],
                outputs=[save_status],
            )

        # ===== Tab 2: 题目管理 =====
        with gr.Tab("📚 题目管理"):
            with gr.Row():
                filter_type = gr.Dropdown(
                    label="题型", choices=["全部"] + TYPE_CHOICES, value="全部",
                )
                filter_diff = gr.Dropdown(
                    label="难度",
                    choices=["全部", "基础题", "中档题", "压轴题"],
                    value="全部",
                )
                filter_kp = gr.Dropdown(
                    label="知识点", choices=filter_kp_all, value="全部",
                )
                filter_keyword = gr.Textbox(
                    label="关键词", placeholder="搜索题目/答案/解析...",
                )
                filter_btn = gr.Button("🔍 筛选", variant="primary", scale=0)

            problem_table = gr.Dataframe(
                label="题目列表",
                headers=["ID", "题型", "难度", "题目", "知识点"],
                column_widths=["8%", "8%", "10%", "44%", "30%"],
                row_count=10,
            )

            gr.Markdown("---\n### ✏️ 编辑题目")
            with gr.Row():
                edit_id = gr.Textbox(label="题目ID（输入后点击加载）", scale=3)
                load_btn = gr.Button("📂 加载", variant="secondary", scale=1)
                edit_status = gr.Textbox(label="状态", scale=3, interactive=False)

            edit_text = gr.Textbox(label="题目内容", lines=4)
            with gr.Row():
                edit_answer = gr.Textbox(label="答案", lines=2)
                edit_solution = gr.Textbox(label="解析", lines=2)
            with gr.Row():
                edit_type = gr.Dropdown(label="题型", choices=TYPE_CHOICES)
                edit_diff = gr.Dropdown(
                    label="难度", choices=DIFFICULTY_CHOICES, value="3",
                )

            edit_kp = gr.Dropdown(
                label="知识点（可多选）", choices=kp_choices,
                multiselect=True, allow_custom_value=True,
            )
            with gr.Row():
                edit_source = gr.Textbox(label="来源")
                edit_notes = gr.Textbox(label="备注")

            edit_image_display = gr.Image(label="配图预览", height=200)

            with gr.Row():
                update_btn = gr.Button("💾 更新", variant="primary")
                delete_btn = gr.Button("🗑️ 删除", variant="stop")

            # ---- 事件绑定 ----
            filter_btn.click(
                fn=_filter_click_handler,
                inputs=[filter_type, filter_diff, filter_kp, filter_keyword],
                outputs=[problem_table],
            )

            load_btn.click(
                fn=_load_problem_click_handler,
                inputs=[edit_id],
                outputs=[edit_text, edit_answer, edit_solution,
                         edit_type, edit_diff, edit_kp,
                         edit_source, edit_notes,
                         edit_image_display, edit_status],
            )

            update_btn.click(
                fn=_update_click_handler,
                inputs=[edit_id, edit_text, edit_answer, edit_solution,
                        edit_type, edit_diff, edit_kp,
                        edit_source, edit_notes],
                outputs=[edit_status, problem_table],
            )

            delete_btn.click(
                fn=_delete_click_handler,
                inputs=[edit_id],
                outputs=[edit_status, problem_table,
                         edit_text, edit_answer, edit_solution,
                         edit_type, edit_diff, edit_kp,
                         edit_source, edit_notes,
                         edit_image_display],
            )

        # ===== Tab 3: LaTeX导出 =====
        with gr.Tab("📤 导出LaTeX教案"):
            gr.Markdown("### 筛选要导出的题目")
            with gr.Row():
                export_type = gr.Dropdown(
                    label="题型筛选", choices=["全部"] + TYPE_CHOICES, value="全部",
                )
                export_diff = gr.Dropdown(
                    label="难度筛选",
                    choices=["全部", "基础题", "中档题", "压轴题"],
                    value="全部",
                )
                export_kp = gr.Dropdown(
                    label="知识点筛选", choices=filter_kp_all, value="全部",
                )
                export_keyword = gr.Textbox(label="关键词", placeholder="可选")

            with gr.Row():
                export_group = gr.Dropdown(
                    label="分组方式",
                    choices=["按题型", "按难度", "按知识点", "不分组"],
                    value="按题型",
                )
                export_title = gr.Textbox(
                    label="文档标题", value="数学题库练习", scale=2,
                )
                export_author = gr.Textbox(label="作者", value="", scale=1)

            export_btn = gr.Button("📄 生成LaTeX", variant="primary")

            latex_output = gr.Textbox(label="LaTeX源码预览", lines=20)

            with gr.Row():
                save_tex_btn = gr.Button("💾 下载 .tex 文件")
                tex_download = gr.File(label="点击下载")

            # ---- 事件绑定 ----
            export_btn.click(
                fn=_export_click_handler,
                inputs=[export_type, export_diff, export_kp, export_keyword,
                        export_group, export_title, export_author],
                outputs=[latex_output],
            )

            save_tex_btn.click(
                fn=_save_tex_click_handler,
                inputs=[latex_output],
                outputs=[tex_download],
            )

        # ===== Tab 4: 统计分析 =====
        with gr.Tab("📊 统计分析"):
            stats_display = gr.Markdown("点击下方按钮刷新统计数据")
            refresh_stats_btn = gr.Button("🔄 刷新统计", variant="primary")

            # ---- 事件绑定 ----
            refresh_stats_btn.click(
                fn=_refresh_stats_handler,
                inputs=[],
                outputs=[stats_display],
            )

    return app
