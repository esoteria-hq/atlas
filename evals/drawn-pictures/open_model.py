"""Makes the briefs' pictures with an open image model on this computer, to set beside Atlas's own
drawings (README, "An image model for someone who has only Claude"). The first picture counts.

PYTHONPATH=. uv run python evals/drawn-pictures/open_model.py <version> z-image \\
    --runtime <folder with sd-cli> --weights <folder> [--set train] [--words briefs.json]

The runtime is stable-diffusion.cpp (MIT), whose releases hold a build for Mac, Windows and Linux.
Each model is the 4-bit copy a 16 GB computer runs; `FILES` says where its three files come from.
`--words` is a JSON object of a brief's name to the words sent in place of the user's own.
"""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

from suite import RUNS, cases

# About a megapixel in each shape, both sides multiples of 16.
SIZES = {
    "1:1": (1024, 1024),
    "4:3": (1184, 896),
    "3:4": (896, 1184),
    "16:9": (1344, 768),
    "9:16": (768, 1344),
}
_HUB = "https://huggingface.co"
# Each model's picture maker, reader of words and decoder, and the steps its makers say it needs.
FILES: dict[str, dict[str, str]] = {
    "z-image": {
        "--diffusion-model": f"{_HUB}/leejet/Z-Image-Turbo-GGUF/resolve/main/"
        "z_image_turbo-Q4_K.gguf",
        "--llm": f"{_HUB}/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/"
        "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        "--vae": f"{_HUB}/Comfy-Org/z_image_turbo/resolve/main/split_files/vae/ae.safetensors",
    },
    "klein": {
        "--diffusion-model": f"{_HUB}/leejet/FLUX.2-klein-4B-GGUF/resolve/main/"
        "flux-2-klein-4b-Q4_0.gguf",
        "--llm": f"{_HUB}/unsloth/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf",
        "--vae": f"{_HUB}/Comfy-Org/Flux-2-Klein-4B/resolve/main/split_files/vae/"
        "flux2-vae.safetensors",
    },
}
STEPS = {"z-image": 8, "klein": 4}


def command(model: str, words: str, shape: str, weights: Path, out: Path) -> list[str]:
    """What asks the runtime for one picture."""
    width, height = SIZES[shape]
    files = [
        part
        for flag, url in FILES[model].items()
        for part in (flag, str(weights / url.rsplit("/", 1)[1]))
    ]
    return [
        *("sd-cli", *files, "--prompt", words, "--steps", str(STEPS[model]), "--cfg-scale", "1.0"),
        *("--width", str(width), "--height", str(height), "--seed", "42", "--output", str(out)),
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("model", choices=FILES)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--set", default="train", help="train, test, every, or names with commas")
    parser.add_argument("--words", type=Path)
    asked = parser.parse_args()
    instead: dict[str, str] = json.loads(asked.words.read_text()) if asked.words else {}
    for name, case in cases(asked.set).items():
        out = RUNS / asked.version / "pictures" / name / "0" / "picture.png"
        if out.exists():
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        words: str = instead.get(name) or case["ask"]
        wanted = command(asked.model, words, case["shape"], asked.weights, out)
        began = time.monotonic()
        subprocess.run(
            [str(asked.runtime / wanted[0]), *wanted[1:]],
            env={**os.environ, "LD_LIBRARY_PATH": str(asked.runtime)},
            stdout=subprocess.DEVNULL,
            check=True,
        )
        print(f"{name:22} {time.monotonic() - began:.0f} s", flush=True)


if __name__ == "__main__":
    main()
