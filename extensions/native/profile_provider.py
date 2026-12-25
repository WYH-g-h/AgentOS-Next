# plugins/native_plugins/native/profile_provider.py
import os
import json
from core.registry import get
from core.logger import log


class ProfileProvider:
    def __init__(self):
        self._profiles_path = get("system.paths").profiles_file
        self._mtime = -1
        self._default_id = "coder-normal"
        self._profiles: dict = {}
        self._current_id: str | None = None
        self._load()

    def _load(self):
        if not os.path.exists(self._profiles_path):
            self._profiles = {}
            self._default_id = "coder-normal"
            self._mtime = -1
            return
        try:
            mtime = os.path.getmtime(self._profiles_path)
            if mtime == self._mtime:
                return
            with open(self._profiles_path, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
            self._profiles = data.get("profiles") or {}
            self._default_id = data.get("default") or "coder-normal"
            self._mtime = mtime
            log.info(f"  -> 👤 [Profile] 已加载 {len(self._profiles)} 个 profile，default={self._default_id}")
        except Exception as e:
            log.error(f"  -> ⚠️ [Profile] 读取 profiles.json 失败: {e}")
            self._profiles = {}
            self._default_id = "coder-normal"

    def list(self) -> list:
        self._load()
        return [{"id": pid, "description": p.get("description", "")} for pid, p in self._profiles.items()]

    def get(self, profile_id: str) -> dict:
        self._load()
        p = self._profiles.get(profile_id)
        if not p:
            return {}
        out = dict(p)
        out["id"] = profile_id
        return out

    def current(self) -> dict:
        self._load()
        pid = self._current_id or self._default_id
        if pid not in self._profiles:
            pid = next(iter(self._profiles.keys()), None)
        if not pid:
            return {"id": None}
        return self.get(pid)

    def current_id(self) -> str | None:
        return self.current().get("id")

    def switch(self, profile_id: str) -> bool:
        self._load()
        if profile_id not in self._profiles:
            log.warning(f"  -> ⚠️ [Profile] 未知 profile: {profile_id}")
            return False
        self._current_id = profile_id
        log.info(f"  -> 👤 [Profile] 已切换到 {profile_id}")
        return True