# ComfyUI on Colab with a single runtime

Reviewed 14 December 2026. This is an engineering comparison, not a tested GPU deployment. The goal is a single Drive mount, a short setup, fresh Hugging Face weights on each new VM and recoverable work after a disconnect. Decide on a CUDA runtime before starting. GPU time includes setup, transfers and idle time. Run offline checks first.

## What to reuse

| Reference | Reuse | Change before adopting |
| --- | --- | --- |
| [HJR’s May 2026 cache guide](https://note.com/iwata9999/n/n91e9cf2c2e63) | Copy a small number of archives to local disk before extracting. Time cold and warm starts separately. | Keep model weights ephemeral. Authenticate archives independently. The author’s warm start time does not include this workflow’s fresh downloads. |
| [CoinNoin Krea 2 Edit](https://huggingface.co/coinnoin/Krea-2-Edit-in-Google-Colab/blob/be66b36864dfa848d66a64a6f4f2495b6676e8f2/Krea_2_Edit_CoinNoin.ipynb) | Simple setup, assets and generation controls. Local queue and image preview. | Check subprocess results, remove unlimited waits and validate model bytes. Keep Krea and Ideogram environments separate. Never run both pipelines by default. |
| ComfyUI with Manager, local notebook reviewed | Drive-first options, conditional directory creation and notebook UI. | Avoid automatic pulls, restoring arbitrary dependencies, sample checkpoint downloads and public tunnels. |
| [Easy Colab notebook at 6525308](https://github.com/CodeyNotFound/comfyui-Easy-Colab/blob/6525308e4290cdbc92d3b50340f91997025d3436/ComfyUI_Search_And_Run_Colab.ipynb) | Model search, destination selection, byte progress, partial downloads and bounded readiness polling. | Storage defaults to the VM. A file over 1 MB can still be truncated. Verify size and SHA-256 before reuse. Check the service identity and response status instead of accepting any HTTP response. |

## Nine steps reviewed

| Article step | Decision | Observable check |
| --- | --- | --- |
| 1. Choose GPU | Select once. Verify Python ABI, free space, CUDA PyTorch and a small device operation before large transfers. Never replace the platform GPU stack implicitly. | An incompatible runtime stops with a reason and zero model downloads. |
| 2. Mount Drive | Make this the first runnable cell. Reuse a real mount and create missing input, reference, review, results, archive and runtime folders. Confirm the intended account and write access. | Run twice. No second mount, duplicate folders or changed existing files. A plain local directory cannot stand in for Drive. |
| 3. Cache ComfyUI | Pin a [ComfyUI revision](https://github.com/Comfy-Org/ComfyUI/tree/6fe8a34635f29664a0e2b12cc135c4426fe24dda). Verify an archive against a digest from the reviewed release before local extraction. Reject traversal, links and invalid archives. | Restore and cold install yield the same source inventory. A damaged cache is rejected before execution. |
| 4. Install dependencies | Bootstrap a verified uv binary before installing packages. Use a hash-locked wheel set for the active interpreter. Keep the [uv cache](https://docs.astral.sh/uv/concepts/cache/) local. If persisting wheels, key them by lock digest, architecture, Python ABI and relevant PyTorch/CUDA versions. | Cold and warm imports succeed with the same platform PyTorch. A changed ABI invalidates incompatible wheels. |
| 5. Configure paths | Use explicit input and output paths. Never recursively remove a populated directory to replace it with a link. Keep weights and temporary files on the VM. Persist results, masks, boxes, selections, provenance and ledger on Drive. | Read back a saved test image and verify its remote checksum before disconnecting. |
| 6. Install custom nodes | Inventory built-in nodes first. Pin only missing extensions by repository and full revision. Hash the resolved contents, not just the list of URLs. | Query /object_info for every planned node. Hold unsupported depth branches with the missing node or weight name. |
| 7. Install node dependencies | Resolve one compatible dependency set. Build reviewed VCS wheels away from the GPU session. Key each wheel by commit, build inputs and platform. Propagate errors and keep sanitized diagnostics. | A failed build stops startup. A changed commit cannot reuse a stale wheel with the same name. |
| 8. Start ComfyUI | Use loopback, a dedicated port and a bounded timeout. Check process health, /system_stats, /object_info and /queue. Keep existing servers untouched. | Queue a synthetic image, poll its specific prompt ID, then decode the output and check its dimensions and pixels. |
| 9. Remote access | Default to the notebook and local API. Use an authenticated, approved access method only where supported. Treat SSH as a separate capability to verify on the same session. | No public share link, permissive CORS or exposed listener on normal startup. Reconnection must retain the same runtime identity. |

## Authentication and durable work

Use a read-only HF_TOKEN from Colab Secrets for [gated files](https://huggingface.co/docs/hub/models-gated). Accept the publisher’s terms on the matching account first. Check the exact revision and file through an authenticated request before large downloads. Metadata alone can be public. Do not forward credentials to redirect destinations. Distinguish missing credentials, denied access, missing files and network failures. Keep tokens out of notebook outputs, links, logs, Drive, process arguments and the ComfyUI environment. CivitAI credentials are separate and unnecessary for a Hugging Face-only run.

Use the [Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/guides/cli) with immutable revisions. Verify each expected size and hash before model loading. Resume partial transfers only for the same artifact. A server that ignores a range request requires a fresh write. On a fresh VM fetch weights again. The four-file [Ideogram](https://huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy/tree/d93b2476272e07ca999f8931ed950b7d8691c2ac) and [SAM](https://huggingface.co/Comfy-Org/sam3.1/tree/7bb8374780a725b4353ed31f3a9395c9742b5621) selection totals 29,995,929,156 bytes. This is a download size, not a VRAM estimate.

Plan the recursive batch before generation. Key jobs by source and reference content, selection, model revisions, branch, seed and settings. Reuse reviewed detections. Show held targets separately. Record running state before submission. After interruption, reconcile pending work against output hashes and queue history before retrying. Move originals only after explicit review and remote verification. A failed copy must leave the source intact.

## Evidence and limits

Local CPU checks exercised a Jupyter kernel, a simulated Drive tree, a real ComfyUI queue and a 64 by 64 solid-color PNG round trip. A pinned uv setup installed 74 packages and correctly stopped at the CUDA gate on CPU. These checks do not establish live Colab compatibility, gated access, remote Drive durability, image quality, GPU memory fit or cost. Compare cold and warm runs using elapsed setup, download and generation times, bytes transferred, and compute units per accepted image. Consult the [Colab FAQ](https://research.google.com/colaboratory/faq.html) before selecting a runtime or remote access method.

## What the original notebook did

The last [notebook edit](https://github.com/kairin/000-111-google-colab/blob/76daace05cfc48d625763b8dd8038d632b982101/notebooks/comfyui_colab.ipynb) was on 19 October 2024. The May 2025 repository changes did not update the notebook. Its 18 cells have no saved execution outputs. The code shows the intended workflow, without proving a successful run.

- The setup defaults to mounting Drive and updating a checkout in MyDrive/ComfyUI. Reuse the Drive-first controls. Use local storage for the active environment and check a specific commit instead of pulling a moving branch.
- The model catalog consists of commented examples. It does not fetch checkpoints by default. Replace manual uncommenting with a manifest and explicit download status.
- The active installers include Manager, BMAB, ControlNet auxiliary preprocessors and IPAdapter Plus. Four later code cells repeat the same three installation commands. Keep only nodes the selected workflow needs. Review extension code before granting it access to a mounted Drive.
- Cloudflared, localtunnel and an embedded Colab display are alternative interfaces. Select at most one. A notebook calling the loopback API needs no tunnel.

## Release checks

Keep one workflow active per GPU. If another service owns a port, stop setup without terminating the existing process. Keep authentication in the download step and remove provider credentials from the server environment. Never print signed download URLs. On the local CPU probe the template package was older than the version requested by ComfyUI. The API test used built-in nodes with custom nodes disabled. Check the exact template version before claiming UI compatibility and run a separate test for each extension.

Before an actual batch, test one approved input and reference. Confirm subject selection and unchanged background, then compare the stored image, maps and selection record with their Drive counterparts. Reopen the same run after a simulated interruption. Confirm that completed jobs are skipped, ambiguous jobs are held and an altered copy prevents removal of the original.
