import os
import json
import sys
import subprocess
from config import BASE_DIR,SKILLS_DIR

TIME_LIMIT=120

def list_skill_files(skill_name: str) -> str:
    """
    列出指定技能目录下的所有可用文件（SOP、子文档、脚本）。
    如果你不知道技能里有哪些参考资料，可以先用此工具查看。

    :param skill_name: 技能目录名，如 'pptx_generator'
    """
    skill_dir = os.path.join(SKILLS_DIR, skill_name)
    if not os.path.exists(skill_dir):
        return f"❌ 找不到技能: {skill_name}"

    files = []
    for root, dirs, filenames in os.walk(skill_dir):
        for f in filenames:
            # 获取相对路径
            rel_path = os.path.relpath(os.path.join(root, f), skill_dir)
            files.append(rel_path)

    return f"📁 技能 '{skill_name}' 包含以下文件：\n" + "\n".join(f"- {f}" for f in files)

def read_skill_sop(skill_name:str)->str:
    """
    读取指定技能的核心流程说明书（SKILL.md）。
    当你确定要使用某个技能时，先调用此工具。
    :param skill_name:技能名字
    :return:技能核心流程
    """
    path=os.path.join(SKILLS_DIR,skill_name,"SKILL.md")
    if not os.path.exists(path):
        return f"找不到技能{skill_name}"
    with open(path,'r',encoding='utf-8') as f:
        content=f.read()
        if content.startswith("---"):
            parts=content.split("---",2)
            if len(parts)>=3:
                return parts[2].strip()
        return content


def read_skill_detail(skill_name: str, filename: str) -> str:
    """
    【第三层细则】读取指定技能目录下的子文档（如 html2pptx.md, reference.md 等）。
    只有当你需要深入了解某技能的具体实现细节时，才调用此工具。

    :param skill_name: 技能目录的名称，例如 'pptx_generator'
    :param filename: 子文档的文件名，例如 'html2pptx.md'
    """
    # 安全拼接路径，强制限定在 skills 目录下
    target_path = os.path.join(SKILLS_DIR, skill_name, filename)
    if not os.path.abspath(target_path).startswith(SKILLS_DIR):
        return "❌ 非法的文件路径访问。"

    if not os.path.exists(target_path):
        return f"❌ 找不到子文档: {skill_name}/{filename}"

    try:
        with open(target_path, 'r', encoding='utf-8') as f:
            return f"📄 **{filename}** 的内容如下：\n\n{f.read()}"
    except Exception as e:
        return f"❌ 读取失败: {e}"

def run_skill_script(skill_name: str, script_name: str, args_json: str = "{}") -> str:
    """
    执行技能目录下的专属 Python 脚本（如 scripts/thumbnail.py）。
    返回脚本的标准输出或错误信息。

    :param skill_name: 技能目录名，例如 'pptx_generator'
    :param script_name: 脚本名，例如 'thumbnail.py'
    :param args_json: 传给脚本的 JSON 格式参数，例如 '{"path": "a.pptx"}'
    """
    # 1. 安全校验：防止路径穿越（大模型可能传入 ../../ 恶意路径）
    target_dir = os.path.abspath(os.path.join(SKILLS_DIR, skill_name))

    if not target_dir.startswith(SKILLS_DIR):
        return "❌ 非法的技能名称访问。"

    script_path = os.path.join(target_dir, "scripts", script_name)

    if not os.path.exists(script_path):
        return f"❌ 找不到脚本: {skill_name}/scripts/{script_name}"

    # 2. 简单的 JSON 参数校验
    try:
        json.loads(args_json)
    except json.JSONDecodeError:
        return f"❌ 参数格式错误，必须是合法的 JSON 字符串，收到: {args_json}"

    print(f"  -> [执行器] 正在运行沙箱脚本: {skill_name}/scripts/{script_name}", file=sys.stderr)

    try:
        # 3. 安全执行：设置超时防卡死，限制在当前脚本目录运行
        result = subprocess.run(
            [sys.executable, script_path, args_json],
            capture_output=True,
            text=True,
            timeout=TIME_LIMIT,  # 对于复杂脚本，10秒可能太短，建议放宽到 15-30 秒
            cwd=os.path.dirname(script_path)
        )

        if result.returncode == 0:
            return result.stdout if result.stdout else "✅ 脚本执行成功（无终端输出）"
        else:
            return f"❌ 脚本执行报错:\n{result.stderr}"

    except subprocess.TimeoutExpired:
        return f"❌ 执行超时（超过 {TIME_LIMIT} 秒），脚本已被强制终止，请检查脚本逻辑或传入参数。"
    except Exception as e:
        return f"❌ 执行失败: {e}"