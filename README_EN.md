# ruyi-toolbox

[中文](README.md) · **English**

Optional components for [Ruyi Workbench](https://github.com/wangzhe04/ruyi-workbench-oss), and the **HyperLink** contracts that connect a component to it.

The workbench itself ships no large models or heavy dependencies. Features that need a separate installation, such as speech recognition or motion generation, are separate components. The workbench finds them once they are installed, and you can disable or remove them at any time. The workbench does not depend on this repository.

- To use a component, see [Components](#components).
- To connect your own program, see [Connect a new component](#connect-a-new-component). All steps are in the [component guide](docs/12-hyperlink-component-guide_EN.md).

## What HyperLink is

HyperLink is three contracts between a component and the workbench. Everything runs on your machine, and you can use just one of them.

**HyperLink 2.0** is the product version. The protocol has not changed: registration is still schema 1 and the receipt is still `ruyi.hyperlink.v1`. Components written for 1.0 need no change. What 2.0 adds is in the workbench: checking a motion plan before generation, several motions in a row, aligning dialogue and music to the beat, checking the result after import into Unreal and Godot, and a queue when several sessions use the same engine.

| Contract | What it solves | Document |
|---|---|---|
| **Registration** | How the workbench finds, starts and disables a component | [Component registration](docs/00-component-registry_EN.md) |
| **Receipt** `ruyi.hyperlink.v1` | What a result was made from, which checks it went through, and whether it may enter the project history | [HyperLink protocol](docs/10-ruyi-hyperlink_EN.md), [JSON Schema](docs/ruyi-hyperlink-v1.schema.json) |
| **GPU queue** `ruyi.compute.v1` | How several local models take turns on one graphics card | [GPU queue](docs/11-ruyi-compute_EN.md) |

```text
Your component ── registration file ─────▶ the workbench finds and starts it
               ◀─ tool call (MCP or HTTP)─ started by the model or the user
               ── result + rlink receipt ▶ checked, then kept in the project history
               ◀─ take turns on the GPU ─▶ other components
```

## Connect a new component

The usual way is a standard stdio MCP server plus one registration file. A component does not need any code of the workbench, and you can use any language.

1. Make sure that one command starts your MCP server.
2. Save the following as `%USERPROFILE%\.ruyi-toolbox\components\my-tool.json` and replace the paths with your own absolute paths:

   ```json
   {
     "schema": 1,
     "id": "my-tool",
     "kind": "mcp",
     "name": "My tool",
     "version": "0.1.0",
     "run": {
       "command": "D:\\my-tool\\.venv\\Scripts\\python.exe",
       "args": ["-m", "my_tool"],
       "cwd": "D:\\my-tool"
     },
     "mcp": { "transport": "stdio" },
     "storesText": true,
     "sendsOut": false,
     "needs": { "workbench": "3.1.0", "contract": [1, 1] },
     "licences": [{ "part": "code", "name": "my-tool", "licence": "Apache-2.0" }]
   }
   ```

   The last four say whether it keeps your words, whether anything leaves the computer, which Ruyi it needs and its licences; see [registry §2.5](docs/00-component-registry_EN.md).

3. Restart the workbench. It tells you when it connects a component for the first time. You can disable each component in the settings. Delete the file to remove the registration.

### What you can connect today

| Your component | Registration | GPU queue | Receipt in the project history |
|---|---|---|---|
| A tool for the model (MCP) | Works now | Write `gpu` in the declaration | Write `studio` and `files` in the declaration. You choose the types |
| A speech recognition service (`asr`, `asr-stream`) | Works now | Uses the `asr` role | Supported by `asr-shim` |
| Another kind of service, such as text to speech | Not known to the workbench yet. Make it an MCP server | As in the first row | As in the first row |

From workbench 3.1 on, a new type of component needs **no change in the workbench**. The guide in the workbench repository, [Connect your component to HyperLink](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components_EN.md), is the single source for the declaration and for what a job returns.
Open an issue first only if you need a new **service** type, or a new role that joins the `ruyi.compute.v1` queue directly.

### Reference code

| To learn about | Look at |
|---|---|
| Registering and unregistering | [asr-shim/ruyi_asr_shim/registry.py](asr-shim/ruyi_asr_shim/registry.py) |
| Creating a receipt | [asr-shim/ruyi_asr_shim/hyperlink.py](asr-shim/ruyi_asr_shim/hyperlink.py) |
| The GPU queue | [asr-shim/ruyi_asr_shim/ruyi_compute.py](asr-shim/ruyi_asr_shim/ruyi_compute.py) |

## Components

| Component | Purpose | Connected through |
|---|---|---|
| [asr-shim](asr-shim/README_EN.md) | Local speech recognition with an OpenAI-compatible transcription API. Audio never leaves your machine | Registration, receipt, GPU queue |
| [asr-stream](asr-stream/README_EN.md) | Live speech recognition on the CPU: text appears while you speak. Together with asr-shim, each sentence is corrected when it ends | Registration |
| [audio-notes](audio-notes/README_EN.md) | Turns recordings of up to two hours into timed text and subtitles, on the CPU and without a network. Goes on where it stopped after an interruption | Registration, receipt |
| [scan-text](scan-text/README_EN.md) | Reads the printed text in scans, photos and PDFs, with page numbers and places, on the CPU and without a network. Tables with ruling lines can become an Excel draft that you check against the scan. No handwriting | Registration, receipt |
| [mcp](mcp/README_EN.md) | Reserved for additional MCP servers | No code yet |

**How to install**: use the [component manager](manager/README_EN.md). A double click installs, updates, rolls back and removes components, and the PC needs no Python. For now, install the GPU version of `asr-shim` once as its own guide describes, then let the manager take it over.

Each component is installed on its own, as its README describes. To move one to another PC, pack it into a single archive with the scripts in [tools](tools/README_EN.md) and double-click the installer on the new PC.

**Ruyi Motion Engine** has its own repository and its own license since 2.0: [ruyi-motion](https://github.com/wangzhe04/ruyi-motion). The 1.x sources stay here under the tags `kimodo-v*` and `motion-engine-v*` and remain Apache-2.0. It follows the same HyperLink contracts.

## Documents

| Document | Content |
|---|---|
| [Component guide](docs/12-hyperlink-component-guide_EN.md) | Registration, rules for services, sharing the graphics card, checks before you submit |
| [Connect your component to HyperLink](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components_EN.md) (workbench repository) | The single source for declarations, job states and receipts |
| [Component registration](docs/00-component-registry_EN.md) | All fields of the registration file and the start rules |
| [HyperLink protocol](docs/10-ruyi-hyperlink_EN.md) | Receipts, project history, timeline and security boundaries |
| [GPU queue](docs/11-ruyi-compute_EN.md) | Locks, yielding and VRAM estimates |
| [Component packages and the component manager](docs/14-component-packages.md) (Chinese) | The package format, the license check, and every step of installing and removing |
| [Moving installed components out of a checkout](docs/13-move-installed-components.md) (Chinese) | Why, how, and the way back. Only for people who installed components inside a development checkout |
| [Status of all planned abilities](docs/03-expansion-roadmap.md) (Chinese) | What is planned, evaluated or built, and what that means for the Slim and the Full package |
| [asr-shim design](docs/01-asr-shim-plan.md), [asr-stream design](docs/02-asr-stream-plan.md) (Chinese) | The design of the two speech components |
| [Document parser evaluation](evaluation/document-parser/README.md) (Chinese) | A development tool for choosing a parser, not a component |

## Contributing

- One top-level folder per component, installed on its own, with its own README, tests and license notes.
- Virtual environments, model weights and recordings do not go into the repository.
- `.ps1` files use UTF-8 with BOM and CRLF. Otherwise Windows PowerShell 5.1 misreads Chinese text.
- A change to the registration or the protocol needs the matching implementation and tests in the workbench repository. Existing components must keep working.

## License

[Apache-2.0](LICENSE). Models and third-party libraries keep their own licenses.
