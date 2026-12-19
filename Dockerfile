FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    CONFIG_DIR=/config

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY zsh_bridge ./zsh_bridge

# 配置在运行时挂载：-v ./config:/config
VOLUME ["/config"]
CMD ["python", "-m", "zsh_bridge"]
