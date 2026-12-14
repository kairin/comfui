"""Stream pinned provider content without persisting credentials or signed URLs."""

import os
import re
import shutil
from contextlib import contextmanager
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _HTTPSRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise ValueError("insecure provider redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Providers:
    def __init__(self):
        if not shutil.which("hf"):
            raise ValueError("Hugging Face CLI required for preparation")

    @staticmethod
    def resolve(asset):
        p = asset["provider"]
        if p.get("access") is not True or p.get("license") is not True:
            raise ValueError("provider access and license approval required")
        rev = asset["revision"]
        if p["kind"] == "hf":
            repo, file = p["repo"], p["file"]
            if (
                not re.fullmatch(r"[\w.-]+/[\w.-]+", repo)
                or not re.fullmatch("[0-9a-f]{40}", rev)
                or any(
                    part in ("", ".", "..") for part in (repo + "/" + file).split("/")
                )
            ):
                raise ValueError(
                    "exact Hugging Face repository, commit and file required"
                )
            return (
                f"https://huggingface.co/{repo}/resolve/{rev}/{quote(file)}",
                "HF_TOKEN",
            )
        if p["kind"] == "civitai" and re.fullmatch("[1-9][0-9]*", rev):
            if not os.environ.get("CIVITAI_API_KEY"):
                raise ValueError("Civitai provider not configured")
            return f"https://civitai.com/api/download/models/{rev}", "CIVITAI_API_KEY"
        raise ValueError("unsupported provider or version")

    @contextmanager
    def open(self, asset):
        url, variable = self.resolve(asset)
        request = Request(url)
        if token := os.environ.get(variable):
            request.add_unredirected_header("Authorization", "Bearer " + token)
        try:
            response = build_opener(_HTTPSRedirect).open(request, timeout=60)
        except OSError:
            raise OSError("provider download unavailable") from None
        with response:
            yield response
