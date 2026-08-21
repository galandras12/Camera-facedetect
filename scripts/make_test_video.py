"""Teszt videó generálása, hogy valódi kamera nélkül is próbálható legyen a rendszer.

    python scripts/make_test_video.py samples/test.mp4
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

WIDTH, HEIGHT, FPS, SECONDS = 640, 480, 20, 10


def main(argv: list[str]) -> int:
    target = Path(argv[1] if len(argv) > 1 else "samples/test.mp4")
    target.parent.mkdir(parents=True, exist_ok=True)

    writer = cv2.VideoWriter(str(target), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        print("Nem sikerült megnyitni a videó írót (hiányzó kodek?).", file=sys.stderr)
        return 1

    total = FPS * SECONDS
    for index in range(total):
        frame = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        frame[:] = (40, 40, 40)
        # mozgó négyzet, hogy a képen látszódjon a haladás
        x = int((WIDTH - 80) * index / total)
        cv2.rectangle(frame, (x, HEIGHT // 2 - 40), (x + 80, HEIGHT // 2 + 40), (0, 165, 255), -1)
        cv2.putText(
            frame, f"teszt {index + 1}/{total}", (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2,
        )
        writer.write(frame)
    writer.release()
    print(f"Teszt videó elkészült: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
