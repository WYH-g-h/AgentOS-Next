#!/bin/bash
cd "$(dirname "$0")/.."

# 赋予脚本执行权限：chmod +x install.sh
echo "========================================="
echo "   🤖 AgentOS-Next 微内核版 启动向导"
echo "========================================="
echo ""

# 1. 检查 Python 环境
if ! command -v python3 &> /dev/null; then
    echo "❌ 未检测到 python3 环境，请先安装 Python 3.12+"
    exit 1
fi

# 2. 创建虚拟环境
if [ ! -d ".venv" ]; then
    echo "📦 [1/3] 首次运行，正在创建独立的虚拟环境..."
    python3 -m venv .venv
fi

# 3. 激活并安装依赖
source .venv/bin/activate
echo "📦 [2/3] 正在检查并安装核心依赖..."
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 4. 配置环境变量提示
if [ -z "$DEEPSEEK_API_KEY" ]; then
    echo ""
    echo "⚠️ 警告: 未检测到 DEEPSEEK_API_KEY 环境变量。"
    echo "如果你使用云端模型，请先 export DEEPSEEK_API_KEY='sk-xxx'"
    echo ""
fi

# 5. 启动应用
echo "🚀 [3/3] 环境准备完毕，正在启动 Streamlit 界面..."
echo "请稍候，浏览器将自动打开 http://localhost:8501"
echo ""
streamlit run app.py