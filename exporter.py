"""
LaTeX导出器 - 将题目按教案格式导出为LaTeX文档

支持按知识点、题型、难度分组输出，生成可直接编译的.tex文件
"""
import os
import re
from datetime import datetime


# LaTeX文档模板
LATEX_TEMPLATE = r"""\documentclass[12pt,a4paper]{article}
\usepackage[UTF8]{ctex}
\usepackage{amsmath,amssymb,amsthm}
\usepackage{geometry}
\usepackage{enumitem}
\usepackage{graphicx}
\usepackage{titlesec}
\usepackage{fancyhdr}
\usepackage{hyperref}

\geometry{left=2.5cm,right=2.5cm,top=2.5cm,bottom=2.5cm}
\pagestyle{fancy}
\lhead{数学题库}
\cfoot{\thepage}

\title{{\Huge \bfseries {TITLE}}}
\author{AUTHOR}
\date{DATE}

\renewcommand{\solutionname}{解析}

\begin{document}

\maketitle
\thispagestyle{fancy}

CONTENT

\end{document}
"""

# 章节模板
SECTION_TEMPLATE = r"""
\section{{{title}}}
\begin{enumerate}[label=\arabic*., itemsep=10pt]

ITEM_LIST

\end{enumerate}
"""

# 单题模板
PROBLEM_TEMPLATE = r"""
\item {problem_text}

{image_latex}
\textbf{{答案}}: {answer}

\textbf{{解析}}: {solution}

"""

# 选择题模板（带选项）
CHOICE_TEMPLATE = r"""
\item {problem_text}

{image_latex}
\begin{{enumerate}}[label=\Alph*., itemsep=3pt]
{options}
\end{{enumerate}}

\textbf{{答案}}: {answer}

\textbf{{解析}}: {solution}

"""


class LatexExporter:
    """LaTeX文档导出器"""

    def __init__(self):
        self._problem_counter = 0

    def export(self, problems, title="数学题库练习", author="", group_by="type"):
        """将题目导出为LaTeX格式

        Args:
            problems: 题目列表
            title: 文档标题
            author: 作者
            group_by: 分组方式 - 'type'|'knowledge_point'|'difficulty'|'none'

        Returns:
            str: LaTeX文档源码
        """
        if not problems:
            return ""

        self._problem_counter = 0

        if group_by == 'none':
            content = self._render_problem_list(problems)
        else:
            content = self._group_and_render(problems, group_by)

        # 替换模板变量
        doc = LATEX_TEMPLATE
        doc = doc.replace('TITLE', self._escape_latex(title))
        doc = doc.replace('AUTHOR', self._escape_latex(author))
        doc = doc.replace('DATE', datetime.now().strftime('%Y年%m月%d日'))
        doc = doc.replace('CONTENT', content)

        return doc

    def export_to_file(self, problems, filepath, title="数学题库练习", author="", group_by="type"):
        """导出到文件

        Returns:
            bool: 是否成功
        """
        latex = self.export(problems, title, author, group_by)
        if not latex:
            return False

        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(latex)
            return True
        except IOError as e:
            print(f"[导出] 写入文件失败: {e}")
            return False

    def _group_and_render(self, problems, group_by):
        """按指定方式分组并渲染"""
        groups = {}

        for prob in problems:
            if group_by == 'type':
                key = prob.get('type', '其他')
            elif group_by == 'difficulty':
                key = prob.get('difficulty_label', '其他')
            elif group_by == 'knowledge_point':
                kps = prob.get('knowledge_points', [])
                key = kps[0] if kps else '未分类'
            else:
                key = '题目'

            if key not in groups:
                groups[key] = []
            groups[key].append(prob)

        sections = []
        type_order = ['选择题', '填空题', '计算题', '证明题', '解答题', '其他']
        diff_order = ['基础题', '中档题', '压轴题', '其他']

        # 确定排序
        if group_by == 'type':
            order = type_order
        elif group_by == 'difficulty':
            order = diff_order
        else:
            order = sorted(groups.keys())

        for key in order:
            if key in groups:
                section_content = self._render_problem_list(groups[key])
                sections.append(
                    SECTION_TEMPLATE.replace('{title}', key)
                    .replace('ITEM_LIST', section_content)
                )

        # 处理未在order中的key
        for key in groups:
            if key not in order:
                section_content = self._render_problem_list(groups[key])
                sections.append(
                    SECTION_TEMPLATE.replace('{title}', key)
                    .replace('ITEM_LIST', section_content)
                )

        return '\n'.join(sections)

    def _render_problem_list(self, problems):
        """渲染一组题目"""
        items = []
        for prob in problems:
            items.append(self._format_problem(prob))
        return '\n'.join(items)

    def _format_problem(self, problem):
        """格式化单道题"""
        self._problem_counter += 1
        text = self._escape_latex(problem.get('problem_text', ''))
        answer = self._escape_latex(problem.get('answer', '略'))
        solution = self._escape_latex(problem.get('solution', '略'))

        # 处理几何配图
        img_path = problem.get('image_path', '')
        image_latex = ''
        if img_path and os.path.exists(img_path):
            # 使用相对路径，确保LaTeX可找到文件
            img_latex_path = img_path.replace('\\', '/')
            image_latex = (
                r'\begin{center}' + '\n'
                r'\includegraphics[width=0.6\textwidth]{' + img_latex_path + '}\n'
                r'\end{center}' + '\n'
            )

        # 检测是否有选项（选择题）
        if problem.get('type') == '选择题':
            options_html = []
            lines = problem.get('problem_text', '').split('\n')
            option_lines = []
            for line in lines:
                line = line.strip()
                if re.match(r'^[A-D][.、\)]', line):
                    option_lines.append(line)

            if option_lines:
                for ol in option_lines:
                    opt_text = re.sub(r'^[A-D][.、\)]\s*', '', ol)
                    letter = ol[0]
                    options_html.append(
                        f"\\item {self._escape_latex(opt_text)}"
                    )
                return CHOICE_TEMPLATE.format(
                    problem_text=self._escape_latex(lines[0] if lines else text),
                    image_latex=image_latex,
                    options='\n'.join(options_html),
                    answer=answer,
                    solution=solution,
                )

        return PROBLEM_TEMPLATE.format(
            problem_text=text,
            image_latex=image_latex,
            answer=answer,
            solution=solution,
        )

    def _escape_latex(self, text):
        """转义LaTeX特殊字符"""
        if not text:
            return ""

        # 这些字符需要转义
        replacements = {
            '\\': '\\textbackslash{}',
            '&': '\\&',
            '%': '\\%',
            '$': '\\$',
            '#': '\\#',
            '_': '\\_',
            '{': '\\{',
            '}': '\\}',
            '~': '\\textasciitilde{}',
            '^': '\\^{}',
        }

        for char, escaped in replacements.items():
            text = text.replace(char, escaped)

        # 处理数学公式标记（恢复$和_在公式中的用法需要特殊处理）
        # 简单处理：如果文本中有 \frac \sqrt 等，认为是公式
        if re.search(r'\\frac|\\sqrt|\\alpha|\\beta|\\theta|\\sum|\\int|\\leq|\\geq|\\neq|\\times|\\div|\\pi', text):
            text = f'${text}$'

        return text
