#!/usr/bin/env python3
"""Default task Python can clean data and render a PNG without installing packages."""

import argparse
import json
import time
from collections.abc import Callable

COMMAND = """python3 - <<'PY'
import io, json, os
for config in ('/etc/alternatives', '/etc/matplotlibrc'):
    assert os.statvfs(config).f_flag & os.ST_RDONLY
assert not any(os.path.exists(path) for path in (
    '/etc/passwd', '/etc/cloud-computer/key.sha256', '/data/browser-profile', '/data/tasks'
))
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from PIL import Image
source = pd.read_csv(io.StringIO('species,length,depth\\nA,10,2\\nA,14,4\\nB,20,8\\nB,,5\\n'))
cleaned = source.dropna(subset=['length', 'depth'])
assert np.isfinite(cleaned['length']).all()
means = cleaned.groupby('species')['length'].mean()
fig, axes = plt.subplots()
axes.bar(means.index, means.values)
picture = io.BytesIO()
fig.savefig(picture, format='png')
plt.close(fig)
picture.seek(0)
with Image.open(picture) as image:
    assert image.format == 'PNG' and image.width > 0 and image.height > 0
result = {'rows': len(cleaned), 'removed': len(source) - len(cleaned), 'means': means.to_dict()}
print('ATLAS_ANALYSIS_RESULT ' + json.dumps(result))
PY"""


def verify_data_analysis(ask: Callable[..., tuple[int, dict[str, object]]], key: str) -> None:
    """Exercise the installed terminal sandbox and default python3, using synthetic data only."""
    identity = f"analysis-runtime-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "epoch": 1, "trigger": "chat"}
    ask("/tasks/claim", owner, key, expect=200)
    try:
        command = {**owner, "command": COMMAND, "timeout": 60}
        result = ask("/terminal/run", command, key, expect=200)[1]
        assert result.get("exit_code") == 0, result
        marker = "ATLAS_ANALYSIS_RESULT "
        records = [
            line.removeprefix(marker)
            for line in str(result["output"]).splitlines()
            if line.startswith(marker)
        ]
        assert len(records) == 1, result
        assert json.loads(records[0]) == {
            "rows": 3,
            "removed": 1,
            "means": {"A": 12.0, "B": 20.0},
        }, result
    finally:
        ask("/tasks/delete", owner, key, expect=200)


def main() -> None:
    from run import ask, wait_for_service

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True)
    key = parser.parse_args().key
    wait_for_service(key)
    verify_data_analysis(ask, key)
    print("ok    default task Python cleans data and renders PNG without package installation")


if __name__ == "__main__":
    main()
