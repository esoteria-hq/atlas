"""The frames that held the GIL most in a py-spy speedscope profile, per thread: each frame's
share of that thread's samples, counted once per sample however often it recurs in the stack.

    uv run python .scratch/trace-work-speed/profile_top.py <profile.speedscope.json> [frames]"""

import json
import sys
from collections import Counter

data = json.load(open(sys.argv[1]))
wanted = int(sys.argv[2]) if len(sys.argv) > 2 else 25
frames = data["shared"]["frames"]
for profile in data["profiles"]:
    samples = profile["samples"]
    if len(samples) < 50:
        continue
    inclusive: Counter[str] = Counter()
    for stack in samples:
        seen = set()
        for index in stack:
            frame = frames[index]
            name = f"{frame['name']} ({frame.get('file', '').split('/')[-1]}:{frame.get('line')})"
            if name not in seen:
                inclusive[name] += 1
                seen.add(name)
    print(f"\n== {profile['name']}: {len(samples)} samples holding the GIL")
    for name, count in inclusive.most_common(wanted):
        print(f"{100 * count / len(samples):5.1f}%  {name}")
