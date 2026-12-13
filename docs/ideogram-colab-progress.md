# Ideogram Colab progress

## Verified runs

The original notebook mounted Drive and cloned ComfyUI. The T4 ran ComfyUI 0.48.0 with Python 3.13.18 and PyTorch 2.14.1 with CUDA 13.0. The Cloudflare test confirmed HTTPS, API responses, a WebSocket upgrade and all 22 nodes checked for the initial workflow. The expected weights were absent. The original notebook used wget for optional public model files and did not invoke Hugging Face CLI authentication.

A separate CLI-managed Colab CPU test verified SSH reconnection to the same boot, notebook upload, pinned uv and ComfyUI source, installation of 74 dependencies and discovery of 1,130 nodes. CUDA correctly held on the CPU runtime. An earlier L4 test passed a CUDA calculation. No complete live Ideogram generation has been verified on Colab.

## Design under integration

Use one named CUDA runtime and verify the assigned hardware before setup. Mount Drive first. Keep persistent models, inputs, results, archives and reports under MyDrive/Ideogram. Configure ComfyUI with explicit input, output and model search paths. Use external HTTPS sources for downloads, record revisions and validate file sizes and hashes. Reuse verified Drive weights. Use the Colab Secrets entry HF_TOKEN for gated Hugging Face access. Keep optional tools outside the default install.

Organize related cells into chapters and verify each operation immediately. Preserve the local workflow's shared SAM detections, five depth maps, bounding boxes, largest and nearest subject rankings, review overrides and model-labelled variants. Verify saved results before moving originals. Export sanitized run logs and timings to Drive as phases finish, with separate measures for first downloads, reuse and resumed transfers. Run a final nvidia-smi and CUDA tensor check before shutdown.

## Open acceptance checks

Exercise startup on a clean VM, gated downloads, custom depth loaders, equivalent selection on a reviewed fixture, resume after interruption, and saving and reopening a real Ideogram output. Verify the report survives reconnection. Compare cold and warm timings on the same hardware. Keep TPU evaluation separate from CUDA acceptance.
