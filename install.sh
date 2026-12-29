#!/usr/bin/env bash
# skills/ 配下の各スキルを、Claude Code の個人スキル置き場へシンボリックリンクで入れる。
#   ./install.sh            ~/.claude/skills へ全部入れる
#   ./install.sh pr-writing chat-message   指定したスキルだけ入れる
#   SKILLS_DIR=/path ./install.sh          入れ先を変える
#   ./install.sh --uninstall               このリポジトリを指すリンクだけ外す
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dest="${SKILLS_DIR:-$HOME/.claude/skills}"
mkdir -p "$dest"

if [ "${1:-}" = "--uninstall" ]; then
  for link in "$dest"/*; do
    [ -L "$link" ] || continue
    case "$(readlink "$link")" in
      "$repo"/skills/*) rm "$link"; echo "removed  $(basename "$link")" ;;
    esac
  done
  exit 0
fi

if [ "$#" -gt 0 ]; then names=("$@"); else
  names=()
  for d in "$repo"/skills/*/; do names+=("$(basename "$d")"); done
fi

for name in "${names[@]}"; do
  src="$repo/skills/$name"
  [ -f "$src/SKILL.md" ] || { echo "skip     $name (SKILL.md が無い)"; continue; }
  target="$dest/$name"
  if [ -L "$target" ]; then
    ln -sfn "$src" "$target"; echo "updated  $name"
  elif [ -e "$target" ]; then
    echo "skip     $name ($target が既にある。上書きしない)"
  else
    ln -s "$src" "$target"; echo "linked   $name"
  fi
done
