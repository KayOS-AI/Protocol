#!/usr/bin/env bash
# One agent per vessel server: every Claude Code session on the server shares one session list and one memory,
# whether the open folder is the home folder (~) or the vessel's (~/vessel), in the VS Code panel (through
# Remote-SSH) or in a terminal.
#
#   claude/install.sh ssh://user@host[/folder] [...]      (a vessel's home: the folder defaults to ~/vessel)
#
# Claude Code keeps sessions and memory per starting folder, in ~/.claude/projects/<the folder's path, with every
# character that isn't a letter or digit turned into "-">/: -home-omar for ~, -home-omar-vessel for ~/vessel.
# (Memory goes by the git repository, so ~/vessel's subfolders share ~/vessel's.) Here both of those are links to
# one folder, ~/.claude/projects/vessel/, so everything lands there and every list reads from there.
#
# Links, not Claude Code's own variables for this (CLAUDE_CONFIG_DIR + CLAUDE_CODE_PROJECT_DIR_NAME): the VS Code
# panel lists past conversations from its own process, which doesn't see those variables, and CLAUDE_CONFIG_DIR
# also moves Claude's main config (~/.claude.json).
#
# A session folder that's already there (Claude was used before this) has its sessions and memory moved into the
# shared one first, unless a session is running; then nothing is changed, and it says so. Each step is skipped if
# already done. Then reload the VS Code window on the server.
set -euo pipefail

for url in "$@"; do
	[[ "$url" =~ ^ssh://([^/]+)(/.*)?$ ]] || { echo "$url: expected ssh://user@host[/folder]" >&2; exit 1; }
	host="${BASH_REMATCH[1]}"
	folder="${BASH_REMATCH[2]%/}"
	case "$folder" in "" | "/~") folder="~/vessel" ;; /~/*) folder="${folder#/}" ;; esac   # as bin/vessel's server_of
	ssh "$host" "bash -s -- $(printf %q "$folder")" <<'REMOTE'
set -euo pipefail
folder="$1"
[ "${folder#\~/}" != "$folder" ] && folder="$HOME/${folder#\~/}"
projects="$HOME/.claude/projects"
shared="$projects/vessel"
name() { realpath -m -- "$1" | sed 's/[^A-Za-z0-9]/-/g'; }
mkdir -p "$shared/memory"
done=()
left=0
for dir in "$HOME" "$folder"; do
	link="$projects/$(name "$dir")"
	[ -L "$link" ] && continue
	if [ -d "$link" ]; then
		if pgrep -u "$(id -u)" -f 'native-binary/claude|/claude( |$)' >/dev/null 2>&1; then
			echo "warning: Claude is running; close it and run this again to fold $link into $shared" >&2
			left=1; continue
		fi
		for f in "$link"/* "$link"/memory/*; do
			[ -e "$f" ] || continue
			[ "$f" = "$link/memory" ] && continue
			dest="$shared/${f#"$link"/}"
			[ -e "$dest" ] && { echo "warning: $dest exists already; left $f where it was" >&2; continue; }
			mv -- "$f" "$dest"
		done
		rmdir -- "$link/memory" 2>/dev/null || true
		rmdir -- "$link" 2>/dev/null || { echo "warning: $link isn't empty; left it" >&2; left=1; continue; }
	fi
	ln -s vessel "$link"
	done+=("$(basename "$link")")
done
if [ ${#done[@]} -gt 0 ]; then echo "one agent (~/.claude/projects/vessel): linked ${done[*]}"
elif [ $left -eq 0 ]; then echo "already one agent (~/.claude/projects/vessel)"
else echo "not yet one agent: see the warning"; fi
REMOTE
done
