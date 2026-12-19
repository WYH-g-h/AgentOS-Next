import hashlib
from core.native.config import NATIVE_CONF
from core.registry import get
from core.definitions.prompt_provider import PromptProviderProtocol


class PromptProvider(PromptProviderProtocol):
    def __init__(self):
        self.base_prompt = NATIVE_CONF["system_prompt"]
        self.inject_memory_index = NATIVE_CONF["inject_memory_index"]
        self.index_max_chars = NATIVE_CONF["index_max_chars"]

    def build_system_prompt(self) -> tuple[str, str]:
        """
        组装最终的系统提示词。
        返回: (完整的提示词字符串, 用于缓存的哈希 Key)
        """
        sys_prompt = self.base_prompt

        # 1. 拼装记忆索引
        if self.inject_memory_index:
            workspace = get("system.workspace")
            index_content = workspace.read_index()
            if index_content:
                if len(index_content) > self.index_max_chars:
                    index_content = index_content[:self.index_max_chars] + "\n\n...[总目录过长，已截断]..."
                sys_prompt += f"\n\n【当前记忆库全局总目录】\n{index_content}\n（注意：以上只是目录，若要查看详细内容，请调用 `fs_read` 读取具体文件）"

        # 2. 拼装技能元数据
        skill_router = get("skill.router")
        skills_prompt = skill_router.get_metadata_prompt()
        if skills_prompt:
            sys_prompt += skills_prompt

        # 3. 生成缓存 Hash
        skills_hash = hashlib.md5((skills_prompt or "").encode("utf-8")).hexdigest()
        cache_key = (sys_prompt, skills_hash)

        return sys_prompt, cache_key