# extensions/native/context/prompt_provider.py
import hashlib

from core.definitions import keys
from core.definitions.prompt_provider import PromptProviderProtocol
from core.registry import get
from extensions.native.system.config import NATIVE_CONF


class PromptProvider(PromptProviderProtocol):
    def __init__(self):
        self.base_prompt = NATIVE_CONF["system_prompt"]
        self.inject_memory_index = NATIVE_CONF["inject_memory_index"]
        self.index_max_chars = NATIVE_CONF["index_max_chars"]
        self._cache = {}

    def build_system_prompt(self) -> tuple[str, str]:
        # capabilities：skills/memory 开关（profile 可关；默认开）
        try:
            from core.config import get_config
            caps = get_config().get("capabilities") or {}
        except Exception:
            caps = {"skills": True, "memory": True}
        skills_on = bool(caps.get("skills", True))
        memory_on = bool(caps.get("memory", True))

        idx = ""
        if self.inject_memory_index and memory_on:
            try:
                idx = get(keys.WORKSPACE).read_index() or ""
            except Exception:
                idx = ""
        skills_prompt = ""
        if skills_on:
            try:
                skills_prompt = get(keys.SKILL_ROUTER).get_metadata_prompt() or ""
            except Exception:
                pass
        profile_id = ""
        profile_extra = ""
        try:
            from core.config import get_config
            profile_extra = (get_config().get("system_prompt_extra") or "").strip()
            prof = get(keys.PROFILE).current()
            profile_id = prof.get("id") or ""
        except Exception:
            pass

        fp = (
            hashlib.md5(self.base_prompt.encode()).hexdigest(),
            hashlib.md5(idx[:self.index_max_chars].encode()).hexdigest(),
            hashlib.md5(skills_prompt.encode()).hexdigest(),
            profile_id,
            hashlib.md5(profile_extra.encode()).hexdigest(),
        )
        if fp in self._cache:
            return self._cache[fp], fp

        sys_prompt = self.base_prompt
        if self.inject_memory_index and idx:
            ic = idx
            if len(ic) > self.index_max_chars:
                ic = ic[:self.index_max_chars] + "\n\n...[总目录过长，已截断]..."
            sys_prompt += f"\n\n【当前记忆库全局总目录】\n{ic}\n（注意：以上只是目录，若要查看详细内容，请调用 `fs_read` 读取具体文件）"
        if skills_prompt:
            sys_prompt += skills_prompt
        if profile_extra:
            sys_prompt += f"\n\n【当前模式】\n{profile_extra}\n"

        self._cache[fp] = sys_prompt
        return sys_prompt, fp
