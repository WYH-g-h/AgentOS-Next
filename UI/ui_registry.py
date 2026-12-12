# ui_registry.py
_UI_COMPONENTS = {}

def register_ui(location: str, name: str, render_func):
    """注册 UI 组件。location 分为 'sidebar' 和 'main'"""
    if location not in _UI_COMPONENTS:
        _UI_COMPONENTS[location] = {}
    _UI_COMPONENTS[location][name] = render_func

def get_ui(location: str):
    """获取某个区域的组件列表"""
    return _UI_COMPONENTS.get(location, {})