#!/bin/bash
set -eu
cd "$(dirname "$0")"
app="LegionOpen.app"
dst="$HOME/Applications/$app"
if [[ -e "$dst" || -L "$dst" ]]; then echo "已存在。为防覆盖，请先退出旧版并将它移到别处。"; exit 1; fi
/usr/bin/codesign --verify --deep --strict "$app"
mkdir -p "$HOME/Applications"
/usr/bin/ditto "$app" "$dst"
/usr/bin/codesign --verify --deep --strict "$dst"
echo "已安装到 $dst"
if [[ "${1:-}" != --no-open ]]; then /usr/bin/open "$dst"; fi
