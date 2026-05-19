"""
跨系统需求-测试用例-代码变更一致性校验 Agent（多 Agent 长链推理）
- Agent 1: 需求解析器（Jira）
- Agent 2: 代码影响分析（AST + LLM 语义）
- Agent 3: 测试缺口检测
- 长链推理: 影响对齐 + 一致性评分
"""

import ast
import re
from dataclasses import dataclass, field
from typing import List, Dict, Set, Tuple
from enum import Enum

# ========== 模拟外部依赖（替换成真实 API 即可） ==========
class MockJira:
    """模拟 Jira API"""
    @staticmethod
    def get_requirement(req_id: str) -> dict:
        # 模拟数据：真实场景改为 requests.get(f"https://your-jira/rest/api/2/issue/{req_id}")
        mock_db = {
            "REQ-101": {
                "title": "订单金额计算支持折扣叠加",
                "acceptance_criteria": ["支持满减+折扣码叠加", "折扣后金额不低于0", "外币场景按实时汇率"],
                "test_cases": ["test_discount_stack", "test_min_amount_zero", "test_foreign_currency"]
            },
            "REQ-102": {
                "title": "用户登录增加验证码",
                "acceptance_criteria": ["验证码6位数字", "有效期5分钟", "失败3次锁定"],
                "test_cases": ["test_captcha_generate", "test_captcha_expire", "test_lock_after_3_fails"]
            }
        }
        return mock_db.get(req_id, {})

class MockLLM:
    """模拟 LLM 语义分析（真实场景换成 OpenAI/Claude）"""
    @staticmethod
    def analyze_impact(changed_code: str, function_name: str) -> List[str]:
        # 这里是模拟，真实场景调用 llm.chat()
        if "price" in changed_code.lower() or "discount" in changed_code.lower():
            return ["订单金额计算", "折扣叠加边界", "价格舍入逻辑"]
        if "login" in changed_code.lower() or "captcha" in changed_code.lower():
            return ["登录流程", "验证码校验", "失败计数器"]
        return ["未识别出明确影响范围"]

# ========== 数据结构 ==========
class ConsistencyGrade(Enum):
    EXCELLENT = "✅ 完全一致"
    WARNING = "⚠️ 存在偏差"
    CRITICAL = "❌ 严重不一致"

@dataclass
class RequirementInfo:
    req_id: str
    title: str
    acceptance_criteria: List[str]
    test_cases: List[str]

@dataclass
class CodeImpact:
    changed_files: List[str]
    affected_business_rules: Set[str]
    changed_functions: List[str]

@dataclass
class TestGap:
    missing_scenarios: List[str]
    uncovered_impacts: List[str]

@dataclass
class ConsistencyReport:
    grade: ConsistencyGrade
    score: int  # 0-100
    alignment_diff: Dict[str, List[str]]  # "should_have" vs "actual_have"
    test_gap: TestGap
    suggestion: str

# ========== Agent 1: 需求解析器 ==========
class RequirementParserAgent:
    @staticmethod
    def extract_req_id_from_pr(pr_text: str) -> str:
        """从 PR 描述中提取需求 ID（支持 REQ-数字 / JIRA-数字）"""
        match = re.search(r"(REQ-\d+|JIRA-\d+)", pr_text, re.IGNORECASE)
        if not match:
            raise ValueError("PR 中未找到需求 ID，请确保描述包含如 REQ-101 格式")
        return match.group(1).upper()

    @staticmethod
    def fetch_requirement(req_id: str) -> RequirementInfo:
        data = MockJira.get_requirement(req_id)
        if not data:
            raise ValueError(f"需求 {req_id} 不存在")
        return RequirementInfo(
            req_id=req_id,
            title=data["title"],
            acceptance_criteria=data["acceptance_criteria"],
            test_cases=data["test_cases"]
        )

# ========== Agent 2: 代码影响分析（AST + LLM 增强）==========
class CodeImpactAgent:
    @staticmethod
    def _extract_changed_functions(file_path: str, changed_lines: List[int]) -> Set[str]:
        """
        通过 AST 找到变更行所属的函数名（真实场景需结合 git diff 解析行号）
        这里简化：模拟从文件内容中提取函数名
        """
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read())
        except (FileNotFoundError, SyntaxError):
            return set()

        functions = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                # 真实场景还需判断 node.lineno 是否在 changed_lines 范围内
                functions.add(node.name)
        return functions

    @staticmethod
    def _semantic_impact(changed_code: str, functions: Set[str]) -> Set[str]:
        """使用 LLM 分析业务语义影响"""
        all_impacts = set()
        for func in functions:
            impacts = MockLLM.analyze_impact(changed_code, func)
            all_impacts.update(impacts)
        return all_impacts

    @staticmethod
    def analyze(changed_files: List[str]) -> CodeImpact:
        # 真实场景：从 git diff 获取每个文件的变更内容
        # 这里用模拟文件内容
        mock_file_content = {
            "order.py": "def calculate_price(discount, amount): return amount * (1 - discount)\n",
            "login.py": "def verify_captcha(code): return code == '123456'\n"
        }
        
        all_impacts = set()
        all_functions = set()
        
        for file in changed_files:
            content = mock_file_content.get(file, "")
            functions = CodeImpactAgent._extract_changed_functions(file, [])
            semantic = CodeImpactAgent._semantic_impact(content, functions)
            all_impacts.update(semantic)
            all_functions.update(functions)
        
        return CodeImpact(
            changed_files=changed_files,
            affected_business_rules=all_impacts,
            changed_functions=list(all_functions)
        )

# ========== Agent 3: 测试缺口检测 ==========
class TestGapAgent:
    @staticmethod
    def detect(requirement: RequirementInfo, code_impact: CodeImpact) -> TestGap:
        """
        对比：需求中的测试用例 vs 代码实际影响范围
        找出未被测试覆盖的影响点
        """
        # 真实场景：去测试管理系统 / pytest 收集的 mapping
        existing_tests = set(requirement.test_cases)
        
        # 建立影响点到测试用例的映射（这里用规则，真实场景用向量检索）
        impact_to_test = {
            "订单金额计算": {"test_discount_stack"},
            "折扣叠加边界": {"test_discount_stack", "test_boundary"},
            "价格舍入逻辑": {"test_rounding"},
            "登录流程": {"test_login_flow"},
            "验证码校验": {"test_captcha_generate", "test_captcha_expire"},
        }
        
        uncovered = []
        for impact in code_impact.affected_business_rules:
            needed_tests = impact_to_test.get(impact, set())
            if not needed_tests.intersection(existing_tests):
                uncovered.append(impact)
        
        return TestGap(
            missing_scenarios=uncovered,
            uncovered_impacts=uncovered
        )

# ========== 长链推理引擎（核心对齐逻辑）==========
class ConsistencyReasoningEngine:
    @staticmethod
    def align(
        requirement: RequirementInfo, 
        code_impact: CodeImpact
    ) -> Tuple[int, Dict[str, List[str]]]:
        """
        长链推理（多轮）：
        1. 从需求验收标准提取“应当影响的业务规则”
        2. 对比代码实际影响
        3. 差异分类：缺失 / 多余 / 漂移
        """
        # 第1轮：解析验收标准 -> 应当影响的规则（可用 LLM 做）
        should_have_rules = set()
        for criteria in requirement.acceptance_criteria:
            if "折扣" in criteria or "金额" in criteria:
                should_have_rules.add("订单金额计算")
            if "外币" in criteria:
                should_have_rules.add("汇率转换")
            if "验证码" in criteria:
                should_have_rules.add("验证码校验")
        
        actual_rules = code_impact.affected_business_rules
        
        # 第2轮：对比差异
        missing = should_have_rules - actual_rules      # 需求有但代码未覆盖
        extra = actual_rules - should_have_rules        # 代码多了不该影响的
        aligned = should_have_rules & actual_rules
        
        # 第3轮：评分（每缺失一项扣20分，多余一项扣10分）
        score = 100 - len(missing) * 20 - len(extra) * 10
        score = max(0, min(100, score))
        
        diff = {
            "missing_impacts": list(missing),
            "extra_impacts": list(extra),
            "aligned_impacts": list(aligned)
        }
        return score, diff

# ========== 主 Agent（编排） ==========
class ConsistencyCheckOrchestrator:
    def __init__(self):
        self.req_agent = RequirementParserAgent()
        self.code_agent = CodeImpactAgent()
        self.test_agent = TestGapAgent()
        self.reasoning = ConsistencyReasoningEngine()
    
    def run(self, pr_text: str, changed_files: List[str]) -> ConsistencyReport:
        # Step 1: 解析需求ID
        req_id = self.req_agent.extract_req_id_from_pr(pr_text)
        print(f"[Agent 1] 提取需求ID: {req_id}")
        
        # Step 2: 获取需求详情
        requirement = self.req_agent.fetch_requirement(req_id)
        print(f"[Agent 1] 需求标题: {requirement.title}")
        
        # Step 3: 代码影响分析（多 Agent 协作）
        code_impact = self.code_agent.analyze(changed_files)
        print(f"[Agent 2] 影响业务规则: {code_impact.affected_business_rules}")
        
        # Step 4: 长链推理（需求 vs 代码对齐）
        score, diff = self.reasoning.align(requirement, code_impact)
        print(f"[推理引擎] 一致性评分: {score}/100")
        
        # Step 5: 测试缺口检测
        test_gap = self.test_agent.detect(requirement, code_impact)
        print(f"[Agent 3] 未覆盖影响: {test_gap.missing_scenarios}")
        
        # Step 6: 生成最终报告
        if score >= 80 and not test_gap.missing_scenarios:
            grade = ConsistencyGrade.EXCELLENT
            suggestion = "一致性良好，可以合并"
        elif score >= 60:
            grade = ConsistencyGrade.WARNING
            suggestion = f"存在偏差，请补充: {diff['missing_impacts']}"
        else:
            grade = ConsistencyGrade.CRITICAL
            suggestion = f"严重不一致，需重新对齐需求: {diff['missing_impacts']}"
        
        return ConsistencyReport(
            grade=grade,
            score=score,
            alignment_diff=diff,
            test_gap=test_gap,
            suggestion=suggestion
        )

# ========== 运行示例 ==========
if __name__ == "__main__":
    # 模拟 PR 内容 + 变更文件列表（真实场景从 GitLab/GitHub webhook 获取）
    pr_description = """
    ### 变更说明
    实现需求 REQ-101 的订单折扣叠加功能
    - 支持满减与折扣码同时生效
    - 增加金额下限保护
    """
    changed_files_list = ["order.py", "discount_handler.py"]
    
    orchestrator = ConsistencyCheckOrchestrator()
    report = orchestrator.run(pr_description, changed_files_list)
    
    print("\n" + "=" * 60)
    print(f"📋 最终报告")
    print(f"等级: {report.grade.value}")
    print(f"评分: {report.score}/100")
    print(f"差异: {report.alignment_diff}")
    print(f"测试缺口: {report.test_gap.missing_scenarios}")
    print(f"建议: {report.suggestion}")