#!/bin/sh
# 发版：sh scripts/release.sh X.Y.Z
#
# 先在 CHANGELOG.md 写好「## X.Y.Z · 日期」一节并提交到 main，这一节就是 GitHub Release 的说明。
# 脚本只做机械的部分，任何一步不满足就停下：
#   1. 核对：在 main 上、工作区干净、与 origin/main 一致；版本号比当前新，tag 还不存在，CHANGELOG 有这一节
#   2. 改版本：pyproject.toml、uv.lock、两版 README 的版本标签
#   3. 跑全部门禁：测试、lint、格式、类型、依赖规则（测试里核对 vidoc --version 报的就是新版本）
#   4. 提交「发版 X.Y.Z」，打 tag vX.Y.Z，推送 main 和 tag，用 CHANGELOG 那一节建 GitHub Release
set -eu
cd "$(dirname "$0")/.."

die() {
  printf 'release：%s\n' "$*" >&2
  exit 1
}

new=${1:-}
printf '%s' "${new}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || die "用法：sh scripts/release.sh X.Y.Z"
tag="v${new}"

[ "$(git branch --show-current)" = main ] || die "只在 main 上发版"
[ -z "$(git status --porcelain)" ] || die "工作区有未提交的改动"
git fetch -q origin
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "本地 main 与 origin/main 不一致，先同步"
if git rev-parse -q --verify "refs/tags/${tag}" >/dev/null; then die "tag ${tag} 已存在"; fi

old=$(sed -n 's/^version = "\(.*\)"$/\1/p' pyproject.toml)
newest=$(printf '%s\n%s\n' "${old}" "${new}" | sort -V | tail -n 1)
[ "${old}" != "${new}" ] && [ "${newest}" = "${new}" ] || die "新版本 ${new} 必须比当前 ${old} 新"

# 按字节比较，避开 macOS awk 在 UTF-8 下比较中文的误判
notes=$(LC_ALL=C awk -v v="## ${new}" '
  index($0, v " ") == 1 || $0 == v { on = 1; next }
  on && /^## / { exit }
  on { print }
' CHANGELOG.md)
[ -n "$(printf '%s' "${notes}" | tr -d '[:space:]')" ] || die "CHANGELOG.md 里没有「## ${new}」一节"

printf '%s\n' "${old} → ${new}"
sed -i.bak "s/^version = \"${old}\"\$/version = \"${new}\"/" pyproject.toml
sed -i.bak -E "s/-v[0-9]+\.[0-9]+\.[0-9]+-blue/-v${new}-blue/" README.md README.en.md
rm -f pyproject.toml.bak README.md.bak README.en.md.bak
uv lock -q

undo="git checkout -- pyproject.toml uv.lock README.md README.en.md"
uv run pytest -q || die "测试没过，版本号的改动未提交；撤回：${undo}"
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports ||
  die "门禁没过，版本号的改动未提交；撤回：${undo}"

git commit -q -m "发版 ${new}" pyproject.toml uv.lock README.md README.en.md
git tag -a "${tag}" -m "vidoc ${new}"
git push -q origin main "${tag}"
printf '%s\n' "${notes}" | gh release create "${tag}" --verify-tag --title "vidoc ${new}" --notes-file -
printf '%s\n' "已发布 ${tag}。本机的全局命令要用上新版：vidoc update"
