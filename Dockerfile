FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    CONFIG_DIR=/config

COPY requirements.txt .
# pypi 直连不通时可传镜像：--build-arg PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN pip install --no-cache-dir --index-url "$PIP_INDEX_URL" -r requirements.txt

COPY zsh_bridge ./zsh_bridge

# 配置在运行时挂载：-v ./config:/config
VOLUME ["/config"]
CMD ["python", "-m", "zsh_bridge"]
