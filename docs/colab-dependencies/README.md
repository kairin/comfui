# Colab installation inventory · 14 December 2026

The [historical notebook](../../notebooks/comfyui_colab.ipynb) is the baseline. Cell positions include Markdown and start at 1.

| Notebook | Setup and assets | Launch and persistence |
|---|---|---|
| 2024 original | Cell 3 mounts Drive and clones into MyDrive/ComfyUI. Cell 5 is a commented catalog. Cell 7 installs Manager. Cells 8–12 repeat custom node commands. Three active model URLs use wget. | Cells 14, 16 and 18 are mutually exclusive Cloudflare, localtunnel and iframe options. Output defaults under the workspace. |
| Copy with Manager | Cell 2 uses the same Drive path, updates Manager and optionally restores dependencies. Cell 4 includes sample weights. | Cells 6, 8 and 10 offer the same launch choices. No verified resume ledger. |
| CoinNoin Krea 2 Edit | Cell 2 uses uv in /content/ComfyUI. Cell 3 uses aria2. | Cell 4 launches locally and saves on the disposable VM. |
| Ideogram test build 8a5273f4 | Cells 3–7 separate Drive data in MyDrive/Ideogram from runtime files in /content/ideogram. Preview skips HF checks by default. | Loopback port 8189, Results and ledger on Drive. Browser token access and generation remain unverified. |

## Evidence

The T4 browser transcript shows Drive mounting, a complete clone and pip 26.3.1. The last progress line was 13 of 27. Later CLI file checks found main.py, the Ideogram directory and installed metadata for the frontend, templates, docs, kornia, torchsde, spandrel, xformers and huggingface-hub. Neither this nor app.log establishes successful imports or authenticated HF access. No original cell invokes hf or reads HF_TOKEN.

A separate Python 3.13.18 CPU VM verified two SSH connections to one boot, notebook and source checksums, uv and 74 packages in a reduced test environment. CUDA correctly held on CPU. A separate CPU server launch returned 1,130 nodes. This was not the browser T4.

## Dependency lists

[Core](core.txt) includes the ComfyUI requirements and HF client. [Full](full.txt) adds the upstream Manager package, BMAB and ControlNet auxiliary dependencies. Both include transitive packages and parent annotations. See [source commits](sources.json), adjacent direct requirements and [URL results](urls.txt). IPAdapter Plus has no dependency list in its pyproject. The standalone Manager requirements are for the legacy clone route only. Do not install both Manager variants.

These are resolver reports for CPython 3.13 on x86-64 Linux, not install scripts. Preserve the runtime's torch and torchvision CUDA builds. Use uv pip compile with --python-version 3.13 --python-platform x86_64-manylinux_2_28 --only-binary :all: -c colab.constraints and the corresponding inputs. These snapshots exclude dynamically fetched node assets, unselected sample weights and Colab platform internals. Resolve again for changed runtimes.

System tools include Python, google.colab, IPython, Git, uv and the CUDA driver. Legacy cells also invoke pip, wget, sudo, mv, shell utilities and optionally dpkg, cloudflared or npm and localtunnel. Krea additionally uses aria2 and GGUF support. The original installs xformers separately. Keep it optional, with a compatible build tested against the actual torch version.

## URL and HTTPS review

The old clone links redirect to [ComfyUI](https://github.com/Comfy-Org/ComfyUI) and [Manager](https://github.com/Comfy-Org/ComfyUI-Manager). The cu117, cu118 and cu121 indexes responded but are unnecessary for the observed preinstalled cu130 stack. Repository HEAD, release redirects and HTTP 200 do not validate model bytes.

[Cloudflare Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/) accept an HTTP loopback origin and provide HTTPS externally. Use port 8188 for the original or 8189 for the candidate. Verify /system_stats before exposing anything. Use cloudflared >= 2026.9.2 with --allowed-mail and fail closed if unsupported. Check that a signed-out visitor receives a challenge, the intended account can open the UI, WebSocket previews work and stopping the process retires the URL. The original unprotected link grants access to anyone who has it. Never log a live URL. No tunnel was started during review.
