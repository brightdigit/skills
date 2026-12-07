---
name: where-i-left-off
description: Write a WHERE-I-LEFT-OFF.md checklist from the Claude Code sessions open on this Mac, so the owner can pick up later. Reads each session's transcript, checks the PRs it names on GitHub, and drops anything already merged. Use when asked where I left off, to save my place, to sum up the open sessions, or to refresh that file.
---

# Where I left off

The note is one Markdown checklist covering every open Claude Code session, written to the folder the owner names (by default the current working directory, which need not be a repo). Each session gets: where it runs, where it stopped, and what's next, in order.

## Steps

1. **Find the sessions.** `ListAgents` lists the open peer sessions on this Mac. When the owner says "the open sessions", use all of them; this session doesn't count. Each session's transcript is the newest `*.jsonl` in `~/.claude/projects/<dir>/`, where `<dir>` is the session's folder with `/` and `.` turned into `-` (`/Users/me/Projects/example.dev` → `-Users-me-Projects-example-dev`). The names start with `-`, so pass them as `./-Users-…` or after `--`.
2. **Read where each one stopped.** Pull out the text turns and read the tail; the last assistant reply usually holds the state and the next steps:

   ```sh
   jq -r 'select(.type=="user" or .type=="assistant")
     | .type as $t | .message.content
     | if type=="string" then "\($t): \(.)"
       else (.[]? | select(.type=="text") | "\($t): \(.text)") end' "$f" | tail -c 6000
   jq -r 'select(.cwd) | "\(.cwd) \(.gitBranch // "")"' "$f" | tail -1   # folder and branch
   ```

   Skip user turns that are only `<system-reminder>`, `<command-…>` or `<local-command-…>` wrappers.
3. **Check GitHub, don't trust the transcript.** For every PR named, `gh pr view N -R owner/repo --json state,mergedAt,statusCheckRollup`. Get `owner/repo` from `git -C <folder> remote get-url origin`. A merged PR leaves the list; a still-running check is noted ("CI still running as of 5:45 PM"). For "stack #N", read `gh api repos/<owner>/<repo>/stacks/N`. For a worktree with no PR named, `gh pr list --head <branch> --state all` finds it, and `git status -s` shows uncommitted work, which the note flags.
4. **Add the owner's own items** under the project they belong to (a new `##` section if it has none), with the folder and branch, and the PR number when one exists.
5. **Write the file** in the format below. If it exists, update it in place: keep the owner's edits, tick or drop what's done, and refresh the timestamp.

## Format

```markdown
# Where I Left Off: Dec 7, 2026 (~5:40 PM)

## project (release `v1.0.0`)
Session folder: `~/Projects/project/worktree` (`branch`)
**Last state:** what the session last did, in a sentence or two. ⚠️ flag uncommitted work.
**Review order:**
- [ ] 1. **Stack #81:** #75 → #77 (what each does)
- [ ] 2. #76: what it does (CI still running as of 5:45 PM)
**Notes:**
- anything that changes how to do the next step
```

- One blank line before each `##` heading and nowhere else.
- Checkboxes for every action; number them only when order matters.
- Name PRs, stacks, branches and paths exactly; write `~` for the home folder.
- Leave out what's finished: merged PRs, questions they settled.

Then tell the owner the file's full path and, in a few lines per project, the first thing to do in each.
