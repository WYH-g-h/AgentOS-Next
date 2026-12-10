# 使用轻量级的 Python 3.12 基础镜像
FROM python:3.12-slim

# 设置容器内的工作目录
WORKDIR /app

# 安装系统级依赖（避免某些库编译报错）
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# 先复制依赖文件并安装（利用 Docker 缓存加速构建）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 复制项目所有代码到容器
COPY . .

# 设置环境变量
ENV PYTHONUNBUFFERED=1
ENV AGENT_WORKSPACE_DIR=/app/workspace
ENV USE_CLOUD_MODEL=true

# 暴露 Streamlit 和 FastAPI 的端口
EXPOSE 8501
EXPOSE 8080

# 容器启动时的默认命令（启动 Streamlit UI）
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]