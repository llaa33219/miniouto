---
name: project-workspace
description: What ./.miniouto/ is in a project — project-local directory distinct from ~/.miniouto/, the one summary path continue_session reads, and that everything else in it and its shape are the agent's own choice.
---

# Project workspace: `./.miniouto/`

`./.miniouto/` sits in the invocation directory — the cwd miniouto was started from. It is project-local, NOT `~/.miniouto/`, which is the per-installation storage root.

The harness reads exactly ONE path under it: `./.miniouto/summary/<session>/`, read by the `continue_session(summary_dir=…)` tool. That directory must hold at least one `*.md`, and `00-overview.md` is the required one; `NN-<topic>.md` files are optional. Nothing else under `./.miniouto/` is read by the harness.

Everything else under `./.miniouto/` is yours: what subdirectories exist, what they hold, and whether any are created at all are entirely your decision. You may keep your own notes somewhere under `./.miniouto/`, in whatever shape you find useful. The directory may be absent and is created with `mkdir -p` when wanted.

`./.miniouto/` can be committed with the work it describes, or ignored — your call. It is not ephemeral storage.

A summary hand-off is the one case with a fixed shape, because `continue_session` reads it; the rest has no shape.
