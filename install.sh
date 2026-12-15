#!/bin/sh
# vidoc 的安装、升级、卸载。程序、依赖、产物全在一个目录里（默认 ~/.vidoc/），
# 删掉这个目录就干干净净。
#
#   sh install.sh               在 vidoc 源码目录里运行：装好全局命令 vidoc
#   vidoc self update           从安装时记下的源码目录重装（调的就是本脚本）
#   vidoc self uninstall --yes  删掉整个目录，去掉 shell 配置里 vidoc 加的 PATH
#
# 只依赖 uv：机器上有 uv 就拷一份私有的进来，没有就从官方下载。之后只用私有那份，
# 用户自己的 uv 升级、卸载都不影响 vidoc。Python 也由这份 uv 下载到目录里，不用系统的。
set -eu

VIDOC_DIR="${VIDOC_HOME:-${HOME}/.vidoc}"
ENV_DIR="${VIDOC_DIR}/env"
BIN_DIR="${VIDOC_DIR}/bin"
UV="${ENV_DIR}/uv"
MARK_BEGIN="# >>> vidoc >>>"
MARK_END="# <<< vidoc <<<"
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)

say() { printf '%s\n' "$*"; }
die() {
  printf 'vidoc：%s\n' "$*" >&2
  exit 1
}

# 当前 shell 的配置文件；不认识的 shell 返回空，改为提示用户手动加
rc_file() {
  case "$(basename "${SHELL:-}")" in
    zsh) say "${ZDOTDIR:-${HOME}}/.zshrc" ;;
    bash) if [ "$(uname)" = Darwin ]; then say "${HOME}/.bash_profile"; else say "${HOME}/.bashrc"; fi ;;
    *) say "" ;;
  esac
}

# 去掉 vidoc 加的那段；写回时用 cat 覆盖而不是 mv，配置文件是软链接（dotfiles）时不会被换成普通文件
remove_path_block() {
  rc=$1
  [ -f "${rc}" ] || return 0
  grep -qxF "${MARK_BEGIN}" "${rc}" || return 0
  tmp=$(mktemp)
  awk -v b="${MARK_BEGIN}" -v e="${MARK_END}" '$0 == b { skip = 1; next } $0 == e { skip = 0; next } !skip' "${rc}" >"${tmp}"
  cat "${tmp}" >"${rc}"
  rm -f "${tmp}"
}

add_path_block() {
  rc=$(rc_file)
  if [ -z "${rc}" ]; then
    say "没认出你的 shell，请把这一行加进它的配置：export PATH=\"${BIN_DIR}:\${PATH}\""
    return 0
  fi
  remove_path_block "${rc}"
  printf '%s\nexport PATH="%s:${PATH}"\n%s\n' "${MARK_BEGIN}" "${BIN_DIR}" "${MARK_END}" >>"${rc}"
  say "已在 ${rc} 加上 PATH；新开一个终端生效，或者现在运行：export PATH=\"${BIN_DIR}:\${PATH}\""
}

ensure_uv() {
  if [ -x "${UV}" ] && "${UV}" --version >/dev/null 2>&1; then
    return 0
  fi
  mkdir -p "${ENV_DIR}"
  # 拷用户已有的 uv（不联网）；拷来的跑不起来（比如是版本管理器的转发脚本）就改为下载
  if command -v uv >/dev/null 2>&1 && cp "$(command -v uv)" "${UV}" && "${UV}" --version >/dev/null 2>&1; then
    return 0
  fi
  command -v curl >/dev/null 2>&1 || die "需要 curl 来下载 uv"
  say "下载 uv ..."
  dist="${ENV_DIR}/uv-dist"
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="${dist}" UV_NO_MODIFY_PATH=1 sh >/dev/null
  cp "${dist}/uv" "${UV}"
  rm -rf "${dist}"
  "${UV}" --version >/dev/null 2>&1 || die "uv 下载后跑不起来：${UV}"
}

# 让 uv 把工具环境、Python、可执行文件、缓存都放进 vidoc 的目录
in_vidoc_dir() {
  UV_TOOL_DIR="${ENV_DIR}/tools" UV_TOOL_BIN_DIR="${BIN_DIR}" \
    UV_PYTHON_INSTALL_DIR="${ENV_DIR}/python" UV_PYTHON_BIN_DIR="${ENV_DIR}/python/bin" \
    UV_CACHE_DIR="${ENV_DIR}/cache" "$@"
}

install_from() {
  src=$1
  [ -f "${src}/pyproject.toml" ] && [ -f "${src}/uv.lock" ] || die "${src} 不是 vidoc 源码目录"
  ensure_uv
  mkdir -p "${BIN_DIR}"
  # 依赖版本按源码里的 uv.lock 钉死：tool install 自己不读锁文件
  constraints="${ENV_DIR}/constraints.txt"
  in_vidoc_dir "${UV}" export --project "${src}" --frozen --no-dev --no-emit-project --no-hashes \
    --format requirements.txt --quiet -o "${constraints}" || die "从 uv.lock 导出依赖版本失败"
  say "安装 vidoc 和依赖（首次要下载 Python，约一分钟）..."
  in_vidoc_dir "${UV}" tool install --quiet --reinstall --managed-python --constraints "${constraints}" \
    --from "${src}" vidoc || die "安装 vidoc 失败"
  cp "${src}/install.sh" "${VIDOC_DIR}/install.sh"
  say "${src}" >"${VIDOC_DIR}/source"
  if [ "${VIDOC_NO_MODIFY_PATH:-}" != 1 ]; then
    add_path_block
  fi
  say "装好了：${BIN_DIR}/vidoc（程序和产物都在 ${VIDOC_DIR}）"
}

update() {
  [ -f "${VIDOC_DIR}/source" ] || die "没找到安装记录 ${VIDOC_DIR}/source；在 vidoc 源码目录里运行 sh install.sh"
  src=$(cat "${VIDOC_DIR}/source")
  [ -f "${src}/install.sh" ] || die "安装时的源码目录 ${src} 不在了；在新的源码目录里运行 sh install.sh"
  # 用源码里最新的安装脚本来装：安装逻辑改了也跟着更新
  exec sh "${src}/install.sh" install
}

uninstall() {
  # 防误删：只删确实是 vidoc 装出来的目录
  case "${VIDOC_DIR}" in
    "" | / | "${HOME}" | "${HOME}/") die "拒绝删除 ${VIDOC_DIR}" ;;
  esac
  [ -f "${VIDOC_DIR}/install.sh" ] || die "${VIDOC_DIR} 不像 vidoc 的安装目录，没有删"
  for rc in "${ZDOTDIR:-${HOME}}/.zshrc" "${HOME}/.bashrc" "${HOME}/.bash_profile"; do
    remove_path_block "${rc}"
  done
  rm -rf "${VIDOC_DIR}"
  say "已卸载：删掉了 ${VIDOC_DIR}，并去掉了 shell 配置里的 PATH"
}

case "${1:-install}" in
  install) install_from "${SCRIPT_DIR}" ;;
  update) update ;;
  uninstall) uninstall ;;
  *) die "用法：sh install.sh [install|update|uninstall]" ;;
esac
