"""
题目数据管理器 - 使用JSON文件持久化存储题目

提供完整的CRUD操作和筛选查询功能
优化：写缓存防抖，减少频繁IO导致的卡顿
"""
import json
import os
import uuid
import time
from datetime import datetime


class ProblemStorage:
    """题目数据存储管理（带写缓存防抖）"""

    def __init__(self, data_dir="data"):
        self.data_dir = data_dir
        self.data_file = os.path.join(data_dir, "problems.json")
        self._problems = []
        self._ensure_data_dir()
        self._load()

        # === 写缓存配置 ===
        self._dirty = False           # 是否有未保存的修改
        self._last_save_time = 0.0    # 上次保存时间戳
        self._debounce_interval = 2.0  # 防抖间隔（秒）

    def _ensure_data_dir(self):
        """确保数据目录存在"""
        os.makedirs(self.data_dir, exist_ok=True)

    def _load(self):
        """从JSON文件加载数据"""
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, 'r', encoding='utf-8') as f:
                    self._problems = json.load(f)
                print(f"[存储] 已加载 {len(self._problems)} 道题目")
            except (json.JSONDecodeError, IOError) as e:
                print(f"[存储] 读取数据文件出错: {e}")
                self._problems = []
        else:
            self._problems = []
            self._save_immediate()

    def _save_immediate(self):
        """强制立即写入磁盘（不防抖）"""
        try:
            with open(self.data_file, 'w', encoding='utf-8') as f:
                json.dump(self._problems, f, ensure_ascii=False, indent=2)
            self._last_save_time = time.time()
            self._dirty = False
            return True
        except IOError as e:
            print(f"[存储] 保存数据出错: {e}")
            return False

    def _try_save(self):
        """防抖保存：仅在距离上次保存超过防抖间隔时写入"""
        if not self._dirty:
            return True
        now = time.time()
        if now - self._last_save_time >= self._debounce_interval:
            return self._save_immediate()
        return True  # 防抖生效，稍后自动写入

    def flush(self):
        """强制刷新所有缓存到磁盘（退出前调用）"""
        if self._dirty:
            return self._save_immediate()
        return True

    # ========== CRUD ==========

    def add(self, problem_data):
        """添加一道题目"""
        if not isinstance(problem_data, dict):
            return None

        problem = {
            'id': str(uuid.uuid4())[:8],
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'updated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            **problem_data
        }

        problem.setdefault('problem_text', '')
        problem.setdefault('raw_text', '')
        problem.setdefault('answer', '')
        problem.setdefault('solution', '')
        problem.setdefault('type', '未知')
        problem.setdefault('difficulty', 3)
        problem.setdefault('difficulty_label', '中档题')
        problem.setdefault('knowledge_points', [])
        problem.setdefault('image_path', '')
        problem.setdefault('source', '')
        problem.setdefault('notes', '')

        self._problems.append(problem)
        self._dirty = True
        self._try_save()
        return problem['id']

    def update(self, problem_id, data):
        """更新题目"""
        for i, p in enumerate(self._problems):
            if p['id'] == problem_id:
                self._problems[i].update(data)
                self._problems[i]['updated_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                self._dirty = True
                self._try_save()
                return True
        return False

    def delete(self, problem_id):
        """删除题目"""
        for i, p in enumerate(self._problems):
            if p['id'] == problem_id:
                image_path = p.get('image_path', '')
                if image_path and os.path.exists(image_path):
                    try:
                        os.remove(image_path)
                    except OSError:
                        pass
                self._problems.pop(i)
                self._dirty = True
                self._try_save()
                return True
        return False

    def get(self, problem_id):
        """获取单道题目"""
        for p in self._problems:
            if p['id'] == problem_id:
                return p.copy()
        return None

    def list(self, filters=None):
        """按条件筛选题目"""
        if not filters:
            return list(self._problems)

        result = list(self._problems)
        filters = {k: v for k, v in filters.items() if v is not None and v != ''}

        if 'type' in filters and filters['type'] != '全部':
            result = [p for p in result if p.get('type') == filters['type']]

        if 'difficulty' in filters:
            diff = int(filters['difficulty'])
            result = [p for p in result if p.get('difficulty') == diff]
        if 'difficulty_min' in filters:
            dmin = int(filters['difficulty_min'])
            result = [p for p in result if p.get('difficulty', 0) >= dmin]
        if 'difficulty_max' in filters:
            dmax = int(filters['difficulty_max'])
            result = [p for p in result if p.get('difficulty', 0) <= dmax]

        if 'difficulty_label' in filters and filters['difficulty_label'] != '全部':
            result = [p for p in result if p.get('difficulty_label') == filters['difficulty_label']]

        if 'knowledge_point' in filters and filters['knowledge_point'] != '全部':
            kp = filters['knowledge_point']
            result = [p for p in result if kp in p.get('knowledge_points', [])]

        if 'keyword' in filters and filters['keyword'].strip():
            kw = filters['keyword'].strip().lower()
            result = [
                p for p in result
                if kw in p.get('problem_text', '').lower()
                or kw in p.get('answer', '').lower()
                or kw in p.get('solution', '').lower()
            ]

        return result

    def search(self, keyword):
        return self.list({'keyword': keyword})

    def get_statistics(self):
        """获取统计信息"""
        total = len(self._problems)
        if total == 0:
            return {'total': 0, 'by_type': {}, 'by_difficulty': {}, 'by_knowledge': {}}

        by_type = {}
        by_difficulty = {}
        by_knowledge = {}

        for p in self._problems:
            t = p.get('type', '未知')
            by_type[t] = by_type.get(t, 0) + 1

            d = p.get('difficulty_label', '未知')
            by_difficulty[d] = by_difficulty.get(d, 0) + 1

            for kp in p.get('knowledge_points', []):
                by_knowledge[kp] = by_knowledge.get(kp, 0) + 1

        by_knowledge = dict(sorted(by_knowledge.items(), key=lambda x: -x[1])[:15])

        return {
            'total': total,
            'by_type': by_type,
            'by_difficulty': by_difficulty,
            'by_knowledge': by_knowledge,
        }

    def get_all_types(self):
        types = set()
        for p in self._problems:
            if p.get('type'):
                types.add(p['type'])
        return sorted(types)

    def get_all_knowledge_points(self):
        kps = set()
        for p in self._problems:
            for kp in p.get('knowledge_points', []):
                kps.add(kp)
        return sorted(kps)
