#!/bin/sh
# vidoc 的引子：新机器上先把 vidoc 临时拿到手，再让它自己装自己（vidoc install）。
#
#   sh install.sh      在 vidoc 源码目录里运行一次
#
# 装好之后只用 vidoc 命令：vidoc update 升级，vidoc uninstall --yes 卸载。
# 引子只做两件事：确保有 uv（机器上有就用，没有就从官方下载到临时目录），再用它临时跑一次
# vidoc install。拷私有 uv、装依赖、加 PATH 都在 vidoc 里（src/vidoc/installer.py），只有那一份。
set -eu

VIDOC_DIR="${VIDOC_HOME:-${HOME}/.vidoc}"
ENV_DIR="${VIDOC_DIR}/env"
SRC=$(cd "$(dirname "$0")" && pwd)

die() {
  printf 'vidoc：%s\n' "$*" >&2
  exit 1
}

[ -f "${SRC}/pyproject.toml" ] && [ -f "${SRC}/uv.lock" ] || die "${SRC} 不是 vidoc 源码目录"

tmp=$(mktemp -d)
trap 'rm -rf "${tmp}"' EXIT

# uv 的工具环境、Python、可执行文件、缓存全指到 vidoc 的目录：引子临时跑的这一次也不往别处写，
# 正式安装时直接复用下载好的 Python 和依赖
export UV_TOOL_DIR="${ENV_DIR}/tools" UV_TOOL_BIN_DIR="${VIDOC_DIR}/bin" \
  UV_PYTHON_INSTALL_DIR="${ENV_DIR}/python" UV_PYTHON_BIN_DIR="${ENV_DIR}/python/bin" \
  UV_CACHE_DIR="${ENV_DIR}/cache"

if command -v uv >/dev/null 2>&1 && uv --version >/dev/null 2>&1; then
  UV=$(command -v uv)
else
  command -v curl >/dev/null 2>&1 || die "需要 curl 来下载 uv"
  printf '%s\n' "下载 uv ..."
  # 只放进临时目录：UV_UNMANAGED_INSTALL 不写安装记录、不改 PATH
  curl -LsSf https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL="${tmp}/uv" sh >/dev/null
  UV="${tmp}/uv/uv"
  "${UV}" --version >/dev/null 2>&1 || die "uv 下载后跑不起来"
fi

# 临时跑的这一次也按 uv.lock 钉死依赖
"${UV}" export --project "${SRC}" --frozen --no-dev --no-emit-project --no-hashes \
  --format requirements.txt --quiet -o "${tmp}/constraints.txt"
VIDOC_UV="${UV}" "${UV}" tool run --quiet --isolated --managed-python \
  --constraints "${tmp}/constraints.txt" --from "${SRC}" vidoc install --from "${SRC}"
# 清掉临时跑那一次留在缓存里的环境（实测约 90 MB）；正式安装用到的依赖还被引用着，不会删
"${UV}" cache prune --quiet
