"""Prueft, ob PyTorch die NVIDIA-GPU wirklich verwendet."""

from __future__ import annotations

import sys

import torch


def main() -> int:
    print(f"Python:  {sys.version.split()[0]}")
    print(f"PyTorch: {torch.__version__}")
    print(f"CUDA in PyTorch: {torch.version.cuda or 'nicht enthalten'}")

    if not torch.cuda.is_available():
        print("\nFEHLER: PyTorch sieht keine CUDA-GPU.")
        print("Installiere auf dem Heim-PC eine CUDA-Version von PyTorch und pruefe den NVIDIA-Treiber.")
        return 1

    properties = torch.cuda.get_device_properties(0)
    print(f"GPU:      {properties.name}")
    print(f"VRAM:     {properties.total_memory / 1024**3:.1f} GB")
    print("\nGPU-Test erfolgreich. Das Training kann mit --device 0 laufen.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

