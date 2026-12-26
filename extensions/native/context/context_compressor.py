# extensions/native/context/context_compressor.py
"""
上下文规则压缩器（不调 LLM，确定性）。
5 步：
  1. 按优先级给消息分类打标
  2. 划出"保护区"：最近 N 轮 user + 最后 K 个原子块（缓存友好 + 防失忆）
  3. 高优先级消息整条保留
  4. 低优先级 ToolMessage 按长度分档压缩（短原样 / 中头尾+结构提取 / 超长同样头尾+结构，不落盘）
  5. 预算循环：压到 soft_limit 以下；仍超 hard_limit 则按【原子块】更激进地丢低优先级
"""
import os
import json
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from core.definitions.context_compressor import ContextCompressorProtocol
from core.registry import get
from core.logger import log


SHORT_LIMIT = 4000
MEDIUM_LIMIT = 15000

PRIO_DECISION = 100
PRIO_VERIFICATION = 95
PRIO_TODO = 95
PRIO_CONCLUSION = 90
PRIO_FILE_CHANGE = 90
PRIO_FAILURE = 80
PRIO_ASSISTANT_ANSWER = 70
PRIO_USER = 60
PRIO_OTHER = 50
PRIO_TOOL_OUTPUT = 20

KEEP_PRIO = 70
KEEP_LAST_BLOCKS = 2

# 压缩后目标：降到 soft_limit 的这个比例以下，避免下轮又触发
TARGET_RATIO = 0.6


def _classify(msg) -> tuple[str, int]:
    content = getattr(msg, "content", "") or ""
    if "【决策】" in content or "【约束】" in content:
        return ("decision", PRIO_DECISION)
    if "【验证】" in content:
        return ("verification", PRIO_VERIFICATION)
    if "【TODO】" in content or "【回滚】" in content:
        return ("todo", PRIO_TODO)

    if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
        if any(tc.get("name") == "finish_task" for tc in msg.tool_calls):
            return ("conclusion", PRIO_CONCLUSION)

    if isinstance(msg, ToolMessage) and getattr(msg, "name", None) in ("fs_write", "fs_edit", "fs_append"):
        return ("file_change", PRIO_FILE_CHANGE)

    if isinstance(msg, ToolMessage) and content.lstrip().startswith("❌"):
        return ("failure", PRIO_FAILURE)

    if isinstance(msg, AIMessage) and not getattr(msg, "tool_calls", None) and content:
        return ("assistant_answer", PRIO_ASSISTANT_ANSWER)

    if isinstance(msg, ToolMessage):
        return ("tool_output", PRIO_TOOL_OUTPUT)

    if isinstance(msg, HumanMessage):
        return ("user", PRIO_USER)

    return ("other", PRIO_OTHER)


def _extract_structure(text: str) -> str:
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            keys = list(data.keys())[:20]
            lines = [f"- {k}: {str(data[k])[:100]}" for k in keys]
            return "JSON 结构摘要:\n" + "\n".join(lines)
        if isinstance(data, list):
            return f"JSON 数组，共 {len(data)} 项。前 3 项: {str(data[:3])[:300]}"
    except Exception:
        pass

    lines = text.splitlines()
    kept = []
    for line in lines:
        s = line.strip()
        if s.startswith("#") or s.startswith("- ") or s.startswith("* "):
            kept.append(s[:120])
    if kept:
        return "结构摘要:\n" + "\n".join(kept[:30])

    return "\n".join(lines[:20]) + "\n...\n" + "\n".join(lines[-10:])


def _group_atomic_blocks(messages: list) -> list[list]:
    blocks = []
    i = 0
    while i < len(messages):
        msg = messages[i]
        if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
            block = [msg]
            i += 1
            while i < len(messages) and isinstance(messages[i], ToolMessage):
                block.append(messages[i])
                i += 1
            blocks.append(block)
        else:
            blocks.append([msg])
            i += 1
    return blocks


def _block_priority(block: list) -> int:
    return max(_classify(m)[1] for m in block)


def _block_tokens(block: list, tokenizer) -> int:
    total = 0
    for m in block:
        c = getattr(m, "content", None)
        if isinstance(c, list):
            for b in c:
                if isinstance(b, dict):
                    if b.get("type") == "text":
                        total += tokenizer.count(b.get("text", ""))
                    elif b.get("type") in ("image_url", "image"):
                        total += 85
                    else:
                        total += tokenizer.count(str(b))
                else:
                    total += tokenizer.count(str(b))
        else:
            total += tokenizer.count(c or "")
        if getattr(m, "tool_calls", None):
            total += tokenizer.count(str(m.tool_calls))
    return total

def _text_of_any(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return str(content or "")

class ContextCompressor(ContextCompressorProtocol):
    def __init__(self):
        self.tokenizer = get("system.tokenizer")
        self.keep_recent_rounds = int(os.environ.get("AGENT_COMPRESS_KEEP_ROUNDS", "3"))
        self._cache = {}

        # ---- 阈值：按当前模型 context_window 算，env 可覆盖 ----
        window = self._resolve_context_window()
        self.soft_limit = int(window * 0.5)
        self.hard_limit = int(window * 0.75)
        # ---- profile 的 history_token_budget 覆盖（非 null） ----
        try:
            prof = get("system.profile").current()
            pb = prof.get("history_token_budget")
            if pb:
                self.soft_limit = int(pb)
                self.hard_limit = int(int(pb) * 1.5)
        except Exception:
            pass
        if os.environ.get("AGENT_COMPRESS_SOFT_LIMIT", "").isdigit():
            self.soft_limit = int(os.environ["AGENT_COMPRESS_SOFT_LIMIT"])
        if os.environ.get("AGENT_COMPRESS_HARD_LIMIT", "").isdigit():
            self.hard_limit = int(os.environ["AGENT_COMPRESS_HARD_LIMIT"])
        self.hard_limit = max(self.hard_limit, 1500)

        log.info(
            f"  -> 🗜️ [压缩器] context_window={window}, "
            f"soft={self.soft_limit}, hard={self.hard_limit}, "
            f"keep_recent_rounds={self.keep_recent_rounds}"
        )

    def _current_limits(self) -> tuple[int, int]:
        soft, hard = self.soft_limit, self.hard_limit  # __init__ 已含 env 覆盖
        # env 优先级最高：若设了 env，不再被 profile 覆盖
        if os.environ.get("AGENT_COMPRESS_SOFT_LIMIT", "").isdigit() or os.environ.get("AGENT_COMPRESS_HARD_LIMIT",
                                                                                       "").isdigit():
            return soft, hard
        try:
            pb = get("system.profile").current().get("history_token_budget")
            if pb:
                soft = int(pb)
                hard = int(int(pb) * 1.5)
        except Exception:
            pass
        hard = max(hard, 1500)
        return soft, hard

    def _resolve_context_window(self) -> int:
        """按当前默认模型取 context_window；拿不到 fallback 65536。"""
        try:
            from extensions.native.system.llm_models import MODELS
            provider = get("llm.provider")
            name = provider._resolve_name(None) if hasattr(provider, "_resolve_name") else None
            cfg = MODELS.get(name or "")
            if not cfg:
                cfg = next(iter(MODELS.values()), {})
            return int(cfg.get("context_window") or cfg.get("num_ctx") or 65536)
        except Exception:
            return 65536

    # ---------- helpers ----------

    def _count_content(self, content) -> int:
        if isinstance(content, list):
            total = 0
            for b in content:
                if isinstance(b, dict):
                    bt = b.get("type")
                    if bt == "text":
                        total += self.tokenizer.count(b.get("text", ""))
                    elif bt in ("image_url", "image"):
                        total += 85
                    else:
                        total += self.tokenizer.count(str(b))
                else:
                    total += self.tokenizer.count(str(b))
            return total
        return self.tokenizer.count(content or "")

    def _count(self, msg) -> int:
        return self._count_content(getattr(msg, "content", None)) + (
            self.tokenizer.count(str(msg.tool_calls)) if getattr(msg, "tool_calls", None) else 0
        )

    def _total(self, messages: list) -> int:
        return sum(self._count(m) for m in messages)

    def _split_protected(self, messages: list) -> tuple[list, list]:
        blocks = _group_atomic_blocks(messages)

        cut_by_rounds = len(blocks)
        rounds_from_tail = 0
        for idx in range(len(blocks) - 1, -1, -1):
            if isinstance(blocks[idx][0], HumanMessage):
                rounds_from_tail += 1
                if rounds_from_tail >= self.keep_recent_rounds:
                    cut_by_rounds = idx
                    break

        cut_by_blocks = max(0, len(blocks) - KEEP_LAST_BLOCKS)
        cut_idx = min(cut_by_rounds, cut_by_blocks)

        protected_blocks = blocks[cut_idx:]
        compressible_blocks = blocks[:cut_idx]
        compressible = [m for b in compressible_blocks for m in b]
        protected = [m for b in protected_blocks for m in b]
        return compressible, protected

    # ---------- 单条 ToolMessage 压缩（不落盘） ----------

    def _compress_tool_output(self, msg):
        content = getattr(msg, "content", "") or ""
        if isinstance(content, list):
            return msg   # 多模态不压缩
        if len(content) <= SHORT_LIMIT:
            return msg

        # 中/超长：统一「头 1000 + 尾 500 + 中间结构摘要」，不落盘
        head = content[:1000]
        tail = content[-500:]
        if len(content) > 1500:
            mid = _extract_structure(content[1000:-500])
            new_content = (
                f"{head}\n\n...[中间已压缩 {len(content) - 1500} 字符]...\n\n"
                f"{mid}\n\n{tail}"
            )
        else:
            new_content = content
        return self._clone_with_content(msg, new_content)

    @staticmethod
    def _clone_with_content(msg, new_content: str):
        if isinstance(msg, ToolMessage):
            return ToolMessage(content=new_content, tool_call_id=msg.tool_call_id, name=getattr(msg, "name", None))
        if isinstance(msg, AIMessage):
            return AIMessage(content=new_content)
        if isinstance(msg, HumanMessage):
            return HumanMessage(content=new_content)
        return msg

    # ---------- 主入口 ----------

    def compress(self, messages: list, query: str = "") -> list:
        if not messages:
            return messages
        try:
            import hashlib, json as _json
            sig = hashlib.md5(
                (_json.dumps([str(getattr(m, "content", ""))[:500] for m in messages], ensure_ascii=False) + (
                            query or "")).encode()
            ).hexdigest()
            if sig in self._cache:
                return self._cache[sig]
        except Exception:
            sig = None

        soft, hard = self._current_limits()
        total = self._total(messages)
        if total <= soft:
            if sig:
                self._cache[sig] = messages
                if len(self._cache) > 32:
                    self._cache.pop(next(iter(self._cache)))
            return messages

        compressible, protected = self._split_protected(messages)

        result = []
        for msg in compressible:
            cat, prio = _classify(msg)
            if prio >= KEEP_PRIO:
                result.append(msg)
            else:
                result.append(self._compress_tool_output(msg))
        new_messages = result + protected

        new_total = self._total(new_messages)
        if new_total <= hard:
            log.info(f"  -> 🗜️ [压缩] {total} → {new_total} tokens（规则层）")
            if sig: self._cache[sig] = new_messages
            return new_messages
        out = self._aggressive_trim_by_blocks(new_messages, total, soft, hard)
        log.warning(f"  -> ⚠️ [压缩] 规则压后仍 {new_total} > hard_limit {hard}，按原子块激进丢弃")
        if sig: self._cache[sig] = out
        return out

    def _aggressive_trim_by_blocks(self, messages: list, orig_total: int, soft: int = None, hard: int = None) -> list:
        if soft is None or hard is None:
            soft, hard = self._current_limits()
        compressible, protected = self._split_protected(messages)
        blocks = _group_atomic_blocks(compressible)
        meta = [(i, _block_priority(b), _block_tokens(b, self.tokenizer)) for i, b in enumerate(blocks)]
        meta.sort(key=lambda x: (x[1], -x[2]))

        target = int(soft * TARGET_RATIO)
        dropped = set()
        cur_total = self._total(messages)

        for i, prio, cnt in meta:
            if cur_total <= target:
                break
            if prio >= KEEP_PRIO:
                continue
            dropped.add(i)
            cur_total -= cnt

        kept_blocks = [b for i, b in enumerate(blocks) if i not in dropped]
        kept_msgs = [m for b in kept_blocks for m in b]
        out = kept_msgs + protected

        dropped_count = len(dropped)
        final_total = self._total(out)
        log.info(
            f"  -> 🗜️ [压缩] {orig_total} → {final_total} tokens"
            f"（原子块丢弃 {dropped_count}/{len(blocks)} 块，保护区 {len(protected)} 条）"
        )
        return out
    async def compress_async(self, messages: list, query: str = "") -> list:
        out = self.compress(messages, query)
        # 规则层后仍超 hard 且开了 LLM 摘要 → LLM 兜底
        if os.environ.get("AGENT_COMPRESS_LLM_SUMMARY", "").lower() not in ("1", "true", "yes"):
            return out
        soft, hard = self._current_limits()
        if self._total(out) <= hard:
            return out
        # 取低优先级块做 LLM 摘要
        compressible, protected = self._split_protected(out)
        blocks = _group_atomic_blocks(compressible)
        low_blocks = [b for b in blocks if _block_priority(b) < KEEP_PRIO]
        if not low_blocks:
            return out
        summary = await self._llm_summarize_blocks(low_blocks, query)
        if not summary:
            return out
        from langchain_core.messages import HumanMessage
        summary_msg = HumanMessage(content=f"【压缩摘要】\n{summary}")
        high_blocks = [b for b in blocks if _block_priority(b) >= KEEP_PRIO]
        high_msgs = [m for b in high_blocks for m in b]
        new = high_msgs + [summary_msg] + protected
        log.info(f"  -> 🗜️ [压缩] LLM 摘要层：{self._total(out)} → {self._total(new)} tokens")
        return new

    async def _llm_summarize_blocks(self, blocks, query):
        try:
            from core.registry import get
            from core.definitions import keys
            llm = get(keys.LLM_PROVIDER).get()
        except Exception:
            return None
        text = "\n".join(
            f"[{_classify(m)[0]}] {str(getattr(m,'content',''))[:1500]}"
            for b in blocks for m in b
        )[:8000]
        prompt = (
            f"Given the search query: {query or '(none)'}\n"
            "Compress the following conversation history into a concise summary.\n"
            "Keep: architecture decisions/constraints, file changes, verification pass/fail, TODOs.\n"
            "Drop: redundant tool outputs (keep pass/fail conclusion only).\n"
            "Output plain text summary (Chinese if content is Chinese).\n---\n" + text
        )
        try:
            resp = await llm.ainvoke(prompt)
            return _text_of_any(getattr(resp, "content", str(resp)))
        except Exception as e:
            log.warning(f"LLM 摘要失败: {e}")
            return None