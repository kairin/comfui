# Google Colab learning notebooks

Start with the [Colab Manager design and implementation plan](docs/colab-manager.md) for local preparation, live monitoring, Google Drive storage and remote GPU execution. The [Ideogram weight inventory](docs/ideogram-models.json) records ten candidate pins. Runtime validation is pending.

The [local notebook archive](archive/local-2026-12-14/) collects experiments and earlier versions. Saved outputs and runtime metadata have been removed. The suffix distinguishes versions with different content. Review cells and supply your own Drive paths before running them. These copies have not been execution-tested.

## Colab setup reference

Read the [single-runtime setup and verification guide](docs/colab-comfyui-reference.md) before using the [original notebook](notebooks/comfyui_colab.ipynb). The notebook is a historical example from 2024. Running every cell would repeat installations and attempt several ways of exposing the server. The guide compares the old setup with newer approaches and lists checks for a replacement.

## Ideogram workbench

[Run the local manager](docs/manager-development.md#run-the-local-workbench) to validate the notebook and rehearse a fixture without Colab. Preparing a registered workflow can run local ComfyUI and write to Drive. Paid execution remains disabled.

See the [Colab progress record](docs/ideogram-colab-progress.md), [dependency inventory](docs/colab-dependencies/README.md) and [archived setup draft](archive/2026-12-14/README.md).
