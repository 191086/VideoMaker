# VideoMaker 开发环境镜像：Node 22 + pnpm + Python 3.12(uv) + FFmpeg + Cairo/Pango。
# 一个镜像同时覆盖 web / api / worker / Remotion 渲染所需的运行时与系统库，
# 镜像内直接提供 node / pnpm / uv / ffmpeg / cairo / pango，宿主机无需安装。
#
#   docker compose build
#   docker compose up -d
#
# 基础镜像走 AWS ECR Public 的 Docker Official Images 镜像，避免依赖 Docker Hub；
# 如所在地区访问 ECR 较慢，可换成任意可用的 node:22-bookworm-slim 镜像源。
FROM public.ecr.aws/docker/library/node:22-bookworm-slim

ARG PNPM_VERSION=10.32.0

# UV_DEFAULT_INDEX 必须与 apps/api/uv.lock 里记录的 registry 一致，
# 否则 uv sync --locked 会判定锁文件过期而报错。
ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    NEXT_TELEMETRY_DISABLED=1 \
    UV_PYTHON_INSTALL_DIR=/opt/uv/python \
    UV_CACHE_DIR=/opt/uv/cache \
    PNPM_HOME=/opt/pnpm \
    npm_config_store_dir=/opt/pnpm/store \
    npm_config_registry=https://registry.npmmirror.com \
    UV_DEFAULT_INDEX=https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple/

# apt 换国内镜像（默认 deb.debian.org 在部分网络下极慢）；镜像站被限流或
# 偶发断连时可用 --build-arg APT_MIRROR=mirrors.aliyun.com 等替换。
ARG APT_MIRROR=mirrors.tuna.tsinghua.edu.cn
RUN sed -i "s|deb.debian.org|${APT_MIRROR}|g" /etc/apt/sources.list.d/debian.sources \
    && printf 'Acquire::Retries "5";\nAcquire::http::Timeout "30";\nAcquire::https::Timeout "30";\n' \
       > /etc/apt/apt.conf.d/80-retries

# 系统依赖：
# - ffmpeg：Remotion 渲染后的拼接 / 混音 / 字幕烧录
# - cairo / pango / pkg-config / build-essential：pycairo、manimpango 在 Linux 上从源码构建
# - libnss3 等：Remotion 的 Chrome Headless Shell 运行时依赖
# - fonts-*：渲染与视觉回归所需字体（Inter / Noto CJK / Liberation）
#   注意不装 Debian 的 fonts-stix：那是 STIX 1.x（STIXGeneral），设计令牌
#   font.math 要求的是 STIX Two Math，装了会被 fc-match 错误回落。
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential pkg-config \
    ffmpeg \
    libcairo2-dev libpango1.0-dev libpangocairo-1.0-0 \
    libjpeg62-turbo-dev libgif-dev \
    libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
    libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 \
    libgbm1 libasound2 libatspi2.0-0 \
    postgresql-client \
    ca-certificates curl git openssh-client \
    fonts-inter fonts-noto-cjk fonts-liberation \
    && fc-cache -f \
    && rm -rf /var/lib/apt/lists/*

# STIX Two Math 入库在 ops/fonts/（OFL，来源与版本见 ops/fonts/README.md），
# 构建期不依赖外网下载；视觉 baseline 的公式字体由它决定。
COPY ops/fonts/STIXTwoMath-Regular.ttf /usr/local/share/fonts/opentype/stix-two/
RUN fc-cache -f /usr/local/share/fonts/opentype/stix-two

# uv：Python 版本与虚拟环境管理（与 apps/api/.python-version 的 3.12 对齐）
COPY --from=ghcr.io/astral-sh/uv:0.11.1 /uv /uvx /bin/

RUN uv python install 3.12 \
    && ln -sf "$(uv python find 3.12)" /usr/local/bin/python3 \
    && ln -sf "$(uv python find 3.12)" /usr/local/bin/python3.12 \
    && npm install -g pnpm@${PNPM_VERSION}

WORKDIR /app

# 先复制依赖清单，利用 Docker 层缓存；.dockerignore 排除了宿主机的 node_modules
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/
COPY apps/api/package.json apps/api/
COPY apps/render/package.json apps/render/
COPY packages/animation/package.json packages/animation/
COPY packages/scene-dsl/package.json packages/scene-dsl/

RUN pnpm install --frozen-lockfile

# Python 依赖只依赖清单文件（pyproject.toml + uv.lock）：日常源码改动不会触发
# uv sync 重跑（pycairo / manimpango 要源码编译，很慢）。uv sync 使用镜像内的
# CPython 3.12；Chrome Headless Shell 由 compose 的 deps-browser 服务在运行时装进
# bind mount 的 apps/render/node_modules/.remotion（镜像内预装会被 bind mount
# 遮蔽），见 compose.yaml。
COPY apps/api/pyproject.toml apps/api/uv.lock apps/api/
RUN cd apps/api && uv sync --locked

COPY --chown=node:node . .

# 容器以 node 用户运行：deps-* 与 CI 的 docker run 都会把 Chrome Headless
# Shell 装进 apps/render/node_modules/.remotion，deps-node 会重排各 workspace
# 的 node_modules，因此镜像里 root 装出来的依赖目录必须全部预置 node 属主
# （COPY --chown 只覆盖源码；无 bind mount 时没有任何卷可以兜底）。
RUN mkdir -p /app/renders /app/apps/web/.next /opt/pnpm/store /opt/uv/cache \
    && chown -R node:node \
      /app/node_modules \
      /app/apps/render/node_modules /app/apps/web/node_modules \
      /app/packages/animation/node_modules /app/packages/scene-dsl/node_modules \
      /app/apps/api/.venv /opt/pnpm /opt/uv \
    && chown node:node /app/renders /app/apps/web/.next

USER node

WORKDIR /app
