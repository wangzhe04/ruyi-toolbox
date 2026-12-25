# Ruyi HyperLink 2.0 and the v1 protocol

[中文](10-ruyi-hyperlink.md) · **English**

Ruyi HyperLink tracks tasks, asset provenance, and selection history within a project. 2.0 retains the `ruyi.hyperlink.v1` receipt, `rlink` fields, [component registration schema 1](00-component-registry_EN.md), and 15-point `ruyi.motion.v1`. It can connect to Motion Engine 1.2 or 2.0, the ASR shim, and workbench video frame capture. Enable new features according to tool declarations and actual receipts. Quality and preview evidence missing from old tasks remains unknown.

## From candidate to project

1. Check `kimodo_info` and `tools/list` first. Generation can optionally use `reviewCandidate` and `quality.mode=per_candidate`. For accepted count, total samples, rounds, time budget, and partial completion semantics, see the engine-bundled MOTION_2.md. `state=partial` allows viewing passed masters one by one; an explicit selection is still required. A failed automatic review can be re-reviewed separately.
2. In the workbench, use `hyperlink`'s `library` and `compare` to select candidates. Scores, previews, and quality reports are associated by source path and SHA-256. Standalone `kimodo_status` with `scope=masters` checks only masters and does not rewrite the original delivery record. If standalone validation fails, the same master must not continue to be reused. After `motion_analyze` completes, also check `analysis.status`. Task completion may report quality failure or insufficient evidence at the same time.
3. Local edits can select body parts and intensity. `rebuild` gives directly affected actionable recommendations, and `hyperlink_select` carries `planFrom` to save a multi-layer plan. Any affected input can block reuse. Recheck existing results from old branches and earlier plans by job ID first. Execution, retry, selection, and writing to the project each follow existing permissions.
4. An exported edit manifest contains only fingerprints, relative asset identifiers, timing relationships, and anchors, not the media itself. First copy assets you have the right to use and register them in the new project, then pre-check, resolve candidate ambiguities, and save explicitly. The manifest does not grant editor permissions and must not overwrite an existing project.
5. Project access grants and read-back (see the engine-bundled EDITORS.md) distinguish exported files, native asset reload, and Godot character playback. If an interruption occurs after creation, first check the original task and project state. Only when ownership is provable and the grant remains valid may you validate only existing assets.

## Connection methods

The table lists what is built into the workbench. From workbench 3.1 on, your own MCP component takes part with a declaration; the guide in the workbench repository has the rules: [Connect your component to HyperLink](https://github.com/wangzhe04/ruyi-workbench-oss/blob/master/docs/architecture/ruyi-hyperlink-components_EN.md).

| Component | Negotiation | Compatibility path |
|---|---|---|
| Motion Engine | `kimodo_info.rlink` declares capabilities; submission parameters follow the actual `tools/list`. MCP 2025-06-18 and 2025-11-25 additionally provide `structuredContent` | All four supported MCP versions retain JSON text and the original eight tools. 1.1.0 can wait and query by ID; old artifacts are marked unverified |
| ASR shim | The workbench sends `X-Ruyi-HyperLink: 1` to an enabled and running `toolbox-asr-shim` whose loopback address and port match, using the existing transcription interface | Without the request header, keep existing responses. Returned text from old services can still be used; do not generate timestamps without evidence. Streaming microphone is unchanged |
| motion-reference | Attach four artifact digests to the native `motion_build` return value | Do not change worker requests or files. The proxy preserves the 15-point precision marker |
| Local video | Explicitly request `file_read` with `as=image, videoMode=frames` | The original full-segment input, overview, time window, and subtitle paths are unchanged |

[Production-side JSON Schema for successful delivery](ruyi-hyperlink-v1.schema.json) is used to check the basic structure of `rlink` in return values. It does not apply to capability descriptions, jobs in progress, supplementary information from the old protocol, or workbench projections. Unknown optional fields can be ignored. Do not claim validation passed when the major version is unknown, required fields are missing, digests change, or timing contradictions occur. JSON Schema cannot replace the workbench's authorization checks or the engine's verification of actual files.

## Dialogue example

> Use Kimodo to generate two 2-second walk candidates. Keep the full motion, compare them first, then join the two candidates into 108 frames. Check the seam and the UE export. Save the selected motion as the first revision of the walk track.

1. Run `kimodo_info` to confirm the model is on this machine, then submit `kimodo_generate` with `samples=2`. Ruyi waits automatically. Check `state`. If it is still running, use `kimodo_status` and the original ID to continue. Use `rlinkWait` only in Ruyi bridge tool parameters. Omit it when calling MCP directly.
2. Take two references with `type=motion.clip` and `role=master` from the result or from `hyperlink` `inspect` records. A reference has the form `rlink:<32-character run>:<zero-based index>`. The example below shows the native `hyperlink` motion planning parameters. Replace the references with the actual return values.

```json
{
  "action": "compose",
  "clips": [
    {"ref": "rlink:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa:2", "startFrame": 0, "endFrame": 60},
    {"ref": "rlink:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa:6", "startFrame": 0, "endFrame": 60, "blendFrames": 12}
  ],
  "expectedFrames": 108,
  "unreal": true,
  "stabilizeFeet": true
}
```

3. The planner returns only inspectable `motion_compose` parameters, including `expectedSources` and `expectedFrames`. Execution still goes through the original MCP permission entry point. Inputs known to come from estimated poses cannot be used with this high-precision planner. Regular MCP still supports proxy input and preserves its precision provenance. `untracked` means the historical source is missing. Do not infer the original capture precision from it.
4. The `observe` action of `hyperlink` returns numerical evidence for the specified seam and local frame extraction parameters. Execute this plan only on a preview clip whose revision, timeline, and frame rate all match. `review.mp4` is a low-precision reference clip. It cannot prove the final finger rotation or the UE asset quality. `compare` can compare records from two tasks of the same type.
5. Read `selected` from `hyperlink`, then pass `track`, `expectedRevision`, `run`, `digest`, and the candidate `ref` to `hyperlink_select`. For a new track, the expected revision is 0. When multiple masters exist, you must specify the candidate. On a revision conflict, keep both results, read the selection again, then decide. Selection changes only the project record. It does not rewrite the original file or run an import script.

## Single execution and revision semantics

- The workbench `run`, engine `id`, asset `ref`, content `sha256`, and track `revision` represent the processing record, actual job, file reference, byte fingerprint, and the user's selection history, respectively. A reference is not an access credential. The receiver must check the component, workspace, and permissions each time.
- Motion tools that support idempotent submission can pass an `idempotencyKey` of 32 lowercase hexadecimal characters. By default, the workbench generates a new key for each independent submission. Compute `SHA256("ruyi.hyperlink.v1/motion/" + key)` as UTF-8. Its first 32 lowercase hexadecimal characters are the job ID. Repeating the same key, operation, parameters, and source digest returns the original job. Parameter conflicts are rejected. If the response is lost, query the original ID first. If an old service does not return an ID, mark it only as unknown. Safe retry cannot be guaranteed.
- A task's `running` and `cancelling` do not mean delivery. `failed` and `cancelled` should stop further publication. `unknown` or `invalid` requires review. Cancellation is cooperative. Stopping the wait does not mean the engine has canceled. After reopening the workbench, run `hyperlink list` first, then query the `jobId` bound in the record. This version does not resume diffusion inference from checkpoints after a process interruption.
- Files remain in the engine's own studio. Workbench records do not contain model weights, original audio/video files, or transcript text. A motion submission can specify an `expectedSources` object that maps relative paths to file SHA-256. After queuing, the actual working copy is checked again. The delivery manifest and files are rechecked on requery. Validation is used to identify content changes. It cannot authenticate a writer who can arbitrarily modify files on this machine.
- Skeleton coordinates, length units, rotation representation, skeleton name, candidate index, and precision should be carried with the master file. Seams and source ranges are consistently 0-based and end-exclusive. The joined output is fixed at 30 fps. `timeline.ranges` keeps both sources in overlapping regions. `maxRootStepMetres`, `contactCorrectionMetres`, and displacement during contact are different metrics. Without readback through the target mesh, the UE status can only be that the import package was delivered.

## Audio/video and offline requirements

- The ASR source hash corresponds to the original audio bytes. The transcript hash corresponds to the UTF-8 bytes of the returned text. `[startMs,endMs)` corresponds to the decoding window, and `[startByte,endByte)` corresponds to the UTF-8 byte range. The workbench checks boundaries and coverage. A complete PCM WAV can independently verify duration. Durations for other encodings are provided by the component. A window must not be treated as word-level alignment. `hyperlink observe` can filter windows by milliseconds. Before use, still verify against the text digest.
- An example of exact frame extraction is `{"path":"motions/review.mp4","as":"image","videoMode":"frames","firstFrame":48,"endFrame":60,"overviewCount":4}`. The combined limit for windows and overview is 24 frames. Protected content is limited to at most 4 frames. After deduplication, there may be fewer than requested. The decoder returns `frameIndices` and `timestampUs` by frame index and actual display time and rejects invalid or incomplete ranges. A standalone window endpoint may be at most 12000. When a full-clip overview is added, the source clip may have at most 6000 frames. What is returned here is still frames. There is no audio track, and it cannot prove that the remote model actually viewed all frames.
- Keep the existing AMD online preparation and NVIDIA offline self-check flows. HyperLink does not download models and does not require a remote registry. The workbench dialogue model is configured separately. If strict offline operation is required, use a local dialogue model and keep the target environment offline. Local computation by a component does not mean tool results will not be sent externally when a cloud model is selected.
- Set the environment variable `RUYI_HYPERLINK=0` and restart the workbench to disable enhanced task management and local ASR negotiation. Exact frame extraction remains as an explicit file inspection capability. When working data encryption is enabled, plaintext record persistence and queries are disabled. Existing history is not migrated automatically. Privacy mode follows the workbench's existing media restrictions.

## Verification entry points

- Motion Engine is maintained separately; its documentation is included with the installer. See [asr-shim](../asr-shim/README_EN.md) for ASR. Licensed weights and local recordings do not enter the repository.
- The workbench implementation is in [ruyi-workbench-oss](https://github.com/wangzhe04/ruyi-workbench-oss). In that repository, run the isolated test with `node dev-harness/ruyi-hyperlink.e2e.js`. You can also add a real registered directory and a generated task ID for local verification.
- The [ASR self-check script](../asr-shim/scripts/verify-hyperlink.cjs) supports both new and old local services. Provide a trusted source path, an existing virtual environment and model directory, and a synthetic speech sample.

## Capability extensions in the 1.0 release

Old clients can continue to use the original eight motion tools and text responses. The workbench uses optional fields, and the new editor integration provides two additional tools. Read `kimodo_info.rlink` and the actual tool list, then call according to capability. For GPU scheduling and release policy, see [Local compute resources](11-ruyi-compute_EN.md).

### Dependency graph and project timeline

1. Use `file_read` with `hyperlinkAsset:true` to register audio, video, animation, or SRT/VTT subtitles in the current project and obtain a local reference with a SHA-256 digest. This call returns only the digest and subtitle timing; it does not submit the original file to the model. Use `audio_transcribe` to obtain decoded timing and the byte mapping.
2. Pass the existing `run`, `digest`, `ref`, `expectedRevision`, and optional `layers` together to `hyperlink_select`. One atomic selection saves a timeline snapshot that can be queried later. It must include the primary selected asset. Each media layer has a source `ref`, project start `atMs`, optional source trim range `[inMs,outMs)`, and track identifier `lane`. If the duration cannot be measured, `outMs` must be provided. Markers use a simple `event` identifier and `atMs`. `dependsOn` can point to an earlier media layer index in this snapshot to indicate an editorial dependency.
3. The `timeline` operation of `hyperlink` returns overlapping subtitles, transcripts, video, motion, transitions, and events by track selection, revision, and millisecond window. The ASR byte range is always the entire decoded window (several neighbouring windows in recordings of more than 128 pieces). A video layer can return `file_read` parameters for ranges of interest; you must separately provide the verified path of the corresponding file. The timeline supports at most 48 layers and 24 hours. Each query returns the first 32 intersecting subtitle or ASR windows per layer; if more are exceeded, it marks the result partial, and narrowing the time window lets you continue querying.
4. `graph` queries upstream and downstream by `run` or `ref`. Use `impact` to inspect downstream items that will be affected; with a frame range, it identifies untouched trimmed versions. With `offset`, it returns at most 80 items per call. input means the artifact path and digest match; matching_content means the bytes are identical; editorial means an editorial dependency declared in the current revision; selected and placed mean track usage relationships. Old revisions can still be queried from the original timeline. A matching digest alone does not prove that it is the same file. The graph reflects only records that are visible and already registered in the current project. After offline editing, re-register first or check the upstream `kimodo_status`.

### Automated quality checks, local regeneration, and incremental execution

You can pass the following quality requirements to `kimodo_generate`. The example values are only optional production constraints for the user; they must not be used as a uniform pass threshold for all motion.

```json
{"quality":{"attempts":3,"maxRootStepMetres":0.18,"peakRotationDegrees":90,"maxContactStepMetres":0.05}}
```

Load the model once per call, and check each sample's maximum single-frame root displacement, local rotation angle, and horizontal foot displacement during predicted contact. Only explicitly set thresholds participate in the check. Missing required contact evidence also causes failure. On failure, increment the random seed, up to four generation rounds. If all rounds fail, the task status is failed; the metrics from each round are retained, and no failed candidate is published. If the user does not set quality, keep one round. Transition quality and semantics still require separate review.

- The `patch` operation of `hyperlink` produces `kimodo_generate` parameters for the original master file, an English prompt, and `[startFrame,endFrame)`. By default, it allows at most two rounds and a peak rotation limit of 120°. One local proposal in the workbench supports 4–300 frames. When shorter than one second, the model generates one second of context, takes the middle segment, and offsets the constraints. Use the model corresponding to the original skeleton, lock the source digest, and blend at the edges. Before publishing the new file, compare the NPZ data outside the window channel by channel; the original file remains unchanged.
- `rebuild` takes the original `ref` and a new `replacement`. When producer-side evidence of local replacement exists, tasks whose trim ranges do not overlap can be reused. For affected direct join tasks, the workbench generates an idempotent call with locked inputs and identical settings. It still requires MCP tool authorization to execute, and then you repeat this operation for the next layer. During a join, fully rebuild the derived channels of the resulting clip. The editor, old records with missing parameters, and other operations prompt for separate review; they do not silently write to the project.
- The EDITORS.md bundled with the engine covers local project access grants, version reading, and native import read-back. An export package does not mean the import succeeded. Only the read-back record from `motion_editor_import` can mark this delivery as editor_asset_reloaded.
