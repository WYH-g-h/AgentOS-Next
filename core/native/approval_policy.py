# core/native/approval_policy.py
"""
审批策略服务：决定"当前这轮工具调用是否需要人类审批"。

设计：
- 策略是服务实例（system.approval_policy），不污染 registry 全局列表。
- 规则用 @approval_rule(priority) 注册到策略实例的规则表。
- 规则函数签名: fn(state) -> str | None
    - 返回 None：不命中
    - 返回字符串：命中，字符串作为审批原因（给 UI 展示）
- 评估顺序按 priority 升序，第一条命中的规则生效。
"""
from core.logger import log


class ApprovalPolicy:
    def __init__(self):
        # list of (priority, fn)
        self._rules: list[tuple[int, callable]] = []

    def add_rule(self, fn, priority: int = 100):
        """注册一条审批规则。重复 fn 不重复添加。"""
        if any(existing is fn for _, existing in self._rules):
            return
        self._rules.append((priority, fn))
        self._rules.sort(key=lambda x: x[0])

    def remove_rule(self, fn):
        self._rules = [(p, f) for p, f in self._rules if f is not fn]

    def clear(self):
        self._rules.clear()

    def needs_approval(self, state) -> tuple[bool, str | None]:
        """
        评估所有规则。返回 (是否需要审批, 命中的原因)。
        """
        for priority, fn in self._rules:
            try:
                reason = fn(state)
            except Exception as e:
                log.error(f"❌ [审批策略] 规则 {getattr(fn, '__name__', fn)} 执行异常: {e}")
                continue
            if reason is not None:
                return True, reason
        return False, None


# 全局装饰器：挂在 ApprovalPolicy 实例上（import 期注册）
# 因为规则需要挂到"服务实例"，而服务实例是懒加载的，这里用 pending 列表暂存，
# 首次 get("system.approval_policy") 构造实例后由 build 工厂统一 mount。
_PENDING_RULES: list[tuple[callable, int]] = []


def approval_rule(priority: int = 100):
    """
    装饰器：注册一条审批规则。
    用法:
        @approval_rule(priority=10)
        def dangerous_tool_rule(state):
            ...
            return "reason" or None
    """
    def deco(fn):
        _PENDING_RULES.append((fn, priority))
        # 若服务已构造，直接挂上去（支持运行期动态注册）
        from core.registry import _INSTANCES
        policy = _INSTANCES.get("system.approval_policy")
        if policy is not None:
            policy.add_rule(fn, priority)
        log.info(f"🪝 [审批策略] 已登记规则: {fn.__name__} (priority={priority})")
        return fn
    return deco


def mount_pending_rules(policy: ApprovalPolicy):
    """由 build 工厂调用：把 import 期登记的规则挂到实例。"""
    for fn, priority in _PENDING_RULES:
        policy.add_rule(fn, priority)
    return policy