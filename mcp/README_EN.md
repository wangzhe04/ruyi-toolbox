# mcp/ — Supplementary MCP server (placeholder)

[中文](README.md) · **English**

Supplementary MCP servers for Ruyi Workbench will live here. **There is no code yet.**

## What anything added here must follow

A tool for models has **only one integration surface in Ruyi: MCP** — do not invent a third connection method. For the specific conventions, see
[`../docs/00-component-registry.md` §2.3](../docs/00-component-registry_EN.md). The one-sentence version:

- Write a standard **stdio** MCP server (stdio only).
- After installation, put a registration file at `~/.ruyi-toolbox/components/<id>.json`, with `kind: "mcp"`. `run` is the server's startup command (absolute path, no shell, `args` is an array of strings).
- Ruyi connects it as an external MCP server (internal id `toolbox-<id>`). Lifecycle, tool list, and permission levels all go through Ruyi's existing MCP mechanism — a component does not need to know, and should not know, how Ruyi manages MCP internally.
- If it runs for long, uses the graphics card, or should put results into the project history: add a `hyperlink` declaration to the registration file. The workbench needs no change (3.1 and later). See [Connect your component to HyperLink](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components_EN.md).
- Include `register` / `unregister`; `register` self-checks first, then writes atomically; put no secrets in the registration file.

A component that wants to provide both "tools for models" and "capability endpoints for Ruyi itself" registers two files (two ids).
You can copy the pattern in [`../asr-shim/ruyi_asr_shim/registry.py`](../asr-shim/ruyi_asr_shim/registry.py)
(it is `kind: "service"`, but the self-check + atomic write part is the same).

The existing `mcp/ai-computer-control` in the main repository is **not moved here**.
