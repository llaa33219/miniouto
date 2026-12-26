---
name: plan-authoring
description: The plan file location ./.miniouto/plans/<kebab-case-name>.md, that ./.miniouto/ is project-local and created with mkdir -p, and that a plan's format and content are the agent's own choice because the harness never reads it.
---

# Plan file location

A plan file lives at `./.miniouto/plans/<kebab-case-name>.md` (for example `./.miniouto/plans/add-rate-limiting.md`). `./.miniouto/` is project-local, in the invocation directory. Create the directory with `mkdir -p ./.miniouto/plans` when you want one.

The harness never reads a plan file: nothing in miniouto loads it, checks it, or expects a particular structure in it.

The file's format and content are the agent's own to decide — sections, ordering, checklists, or free prose. No layout, working-set convention, companion file, or lifecycle is prescribed.
