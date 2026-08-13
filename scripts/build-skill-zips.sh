#!/usr/bin/env bash
#
# Build one zip per skill directory into dist/, plus dist/RELEASE_NOTES.md.
#
# A "skill directory" is any top-level directory containing a SKILL.md.
# Zip contents come from `git archive` of HEAD, not the filesystem, so neither
# untracked files (tokens/, credentials.json, .venv/) nor uncommitted local
# edits can leak into a release.
#
# A skill that is built from sources ships only its built artifact: mark the
# sources, tests, and build script `export-ignore` in the skill's .gitattributes
# and `git archive` leaves them out. See google-sheets-skill/.gitattributes.
#
# Optional env:
#   GITHUB_REPOSITORY  owner/repo — when set with RELEASE_TAG, skill names in
#   RELEASE_TAG        the notes link to their asset download URL.

set -euo pipefail

repo_root="$(git rev-parse --show-toplevel)"
cd "$repo_root"

dist="dist"
rm -rf "$dist"
mkdir -p "$dist"

# Discover skills: top-level directories containing SKILL.md, sorted.
skills=()
for skill_md in */SKILL.md; do
    [ -f "$skill_md" ] || continue
    skills+=("${skill_md%/SKILL.md}")
done

if [ "${#skills[@]}" -eq 0 ]; then
    echo "error: no skill directories found (expected at least one */SKILL.md)" >&2
    exit 1
fi

# Read the `description:` field from a SKILL.md YAML frontmatter block.
skill_description() {
    awk '
        NR == 1 && $0 == "---" { in_fm = 1; next }
        in_fm && $0 == "---"   { exit }
        in_fm && /^description:[[:space:]]*/ {
            sub(/^description:[[:space:]]*/, "")
            gsub(/^"|"$|^'\''|'\''$/, "")
            print
            exit
        }
    ' "$1/SKILL.md"
}

# Escape characters that would break out of a markdown table cell.
md_cell() {
    printf '%s' "$1" | sed 's/|/\\|/g'
}

notes="$dist/RELEASE_NOTES.md"
{
    echo "Rolling release — always tracks the latest commit on \`main\`."
    echo
    echo "Download a skill's zip and unpack it into \`~/.claude/skills/\`:"
    echo
    echo '```'
    echo "unzip ${skills[0]}.zip -d ~/.claude/skills/"
    echo '```'
    echo
    echo "| Skill | Description | Last change | Date |"
    echo "| --- | --- | --- | --- |"
} >"$notes"

for skill in "${skills[@]}"; do
    # Archive from the repo root so entries are `<skill>/...`. Directory
    # entries (trailing `/`) are dropped from the count, which reports files.
    file_count="$(git archive --format=tar HEAD -- "$skill" 2>/dev/null |
        tar -t 2>/dev/null | grep -cv '/$' || true)"
    if [ "$file_count" -eq 0 ]; then
        echo "error: $skill contributes no files to a release (all tracked" \
             "files export-ignored, or none tracked)" >&2
        exit 1
    fi
    git archive --format=zip -o "$dist/$skill.zip" HEAD -- "$skill"
    echo "built $dist/$skill.zip ($file_count files)"

    # Most recent commit touching this skill directory. Unit-separator delimited
    # because commit subjects can contain anything else.
    log_line="$(git log -1 --format='%s%x1f%cs%x1f%h' -- "$skill")"
    subject="${log_line%%$'\x1f'*}"
    rest="${log_line#*$'\x1f'}"
    date="${rest%%$'\x1f'*}"
    short_sha="${rest#*$'\x1f'}"

    name_cell="\`$skill\`"
    if [ -n "${GITHUB_REPOSITORY:-}" ] && [ -n "${RELEASE_TAG:-}" ]; then
        url="https://github.com/$GITHUB_REPOSITORY/releases/download/$RELEASE_TAG/$skill.zip"
        name_cell="[\`$skill\`]($url)"
    fi

    printf '| %s | %s | %s | %s |\n' \
        "$name_cell" \
        "$(md_cell "$(skill_description "$skill")")" \
        "$(md_cell "$subject") (\`$short_sha\`)" \
        "$date" \
        >>"$notes"
done

echo
echo "wrote $notes"
