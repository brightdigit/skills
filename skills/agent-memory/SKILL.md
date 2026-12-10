---
name: agent-memory
description: Set up versioned, in-repo agent memory for a repository (`.claude/agent-notes.md`, `.claude/memory/MEMORY.md`, and a Memory & Corrections Convention section in CLAUDE.md or AGENTS.md). Use when asked to set up agent memory, agent notes, or in-repo memory for a project, or when starting agent work in a BrightDigit repository that doesn't have them yet.
---

# In-repo agent memory

The rule and its reasons are in the standard: [Keep project memory in the repository](https://github.com/brightdigit/standards/blob/main/agents/README.md), decided in [decision 0003](https://github.com/brightdigit/standards/blob/main/decisions/0003-in-repo-agent-memory.md). This skill sets a repository up to follow it.

## Steps

1. **Check what's there.** If `.claude/agent-notes.md`, `.claude/memory/MEMORY.md` or a `## Memory & Corrections Convention` section already exist, keep their content and only fill in what's missing.
2. **Agent notes.** Create `.claude/agent-notes.md` with a header that says:
   - read this file at the start of every session, before doing any work;
   - append one line for each correction or always/never instruction, without being asked;
   - newest lines go at the bottom, one line per entry;
   - when an instruction replaces an earlier one, update or remove the old line rather than keeping both.
3. **Memory store.** Create `.claude/memory/MEMORY.md` as an index with a header that says:
   - each project fact worth remembering (decisions, constraints, gotchas, context the code and git history don't show) gets its own markdown file in `.claude/memory/` and one index line here;
   - a memory that turns out wrong is updated or deleted, not left stale;
   - this directory replaces the agent's built-in memory for this project.
4. **Instruction file.** In the file the agent reads at startup (`CLAUDE.md`, `AGENTS.md`, `.cursorrules` or the equivalent; if there is none, create the one you load at startup, such as `CLAUDE.md` for Claude Code or `AGENTS.md` for Codex), add a `## Memory & Corrections Convention` section that names both files as the source of truth and lists the five duties in the standard.
5. **Built-in memory.** Save exactly one memory in your own built-in memory store: a pointer saying this project's memories live in the repository at `.claude/memory/` and `.claude/agent-notes.md`, and that future sessions read and write them there. Save nothing else about the project there, now or later.
6. **Move existing memory.** If your built-in memory already holds facts about this project, move each one into `.claude/memory/` and remove it from the built-in store, then tell the person what moved.

Keep every entry free of secrets, credentials, private repository links, and client details: in a public repository these files are public.

## Done when

- Both files exist, are committed, and say how to use them.
- The instruction file has the convention section.
- Built-in memory holds only the pointer.
