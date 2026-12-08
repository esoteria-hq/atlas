"""A CVSS vector's base score: v3.0 and v3.1 by the specification's formula, v4.0 as FIRST's
reference calculator (FIRSTdotorg/cvss-v4-calculator, cvss_score.js) scores it, the threat and
environmental metrics left at their defaults. Each step of `_v4` is that calculator's, and the
MACROVECTORS, MAX_VECTORS and MAX_DEPTHS tables are its data (cvss_lookup.js, max_composed.js,
max_severity.js): Copyright FIRST, Red Hat, and contributors, under the BSD 2-Clause license
(THIRD_PARTY_NOTICES.md, "FIRST's CVSS v4.0 calculator").
"""

# Copyright (c) 2023 FIRST.ORG, Inc., Red Hat, and contributors
#
# Redistribution and use in source and binary forms, with or without modification, are permitted
# provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice, this list of
#    conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice, this list of
#    conditions and the following disclaimer in the documentation and/or other materials provided
#    with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR
# IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND
# FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR
# CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
# DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY,
# WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY
# WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

from __future__ import annotations

import math

_V3_WEIGHTS = {
    "AV": {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2},
    "AC": {"L": 0.77, "H": 0.44},
    "UI": {"N": 0.85, "R": 0.62},
    "C": {"H": 0.56, "L": 0.22, "N": 0.0},
    "I": {"H": 0.56, "L": 0.22, "N": 0.0},
    "A": {"H": 0.56, "L": 0.22, "N": 0.0},
}
# Privileges Required weighs more when the scope changes.
_V3_PRIVILEGES = {"U": {"N": 0.85, "L": 0.62, "H": 0.27}, "C": {"N": 0.85, "L": 0.68, "H": 0.5}}

# Each v4.0 MacroVector's score, by its six EQ levels.
_MACROVECTOR_TABLE = """
    000000:10 000001:9.9 000010:9.8 000011:9.5 000020:9.5 000021:9.2 000100:10 000101:9.6
    000110:9.3 000111:8.7 000120:9.1 000121:8.1 000200:9.3 000201:9 000210:8.9 000211:8 000220:8.1
    000221:6.8 001000:9.8 001001:9.5 001010:9.5 001011:9.2 001020:9 001021:8.4 001100:9.3
    001101:9.2 001110:8.9 001111:8.1 001120:8.1 001121:6.5 001200:8.8 001201:8 001210:7.8 001211:7
    001220:6.9 001221:4.8 002001:9.2 002011:8.2 002021:7.2 002101:7.9 002111:6.9 002121:5
    002201:6.9 002211:5.5 002221:2.7 010000:9.9 010001:9.7 010010:9.5 010011:9.2 010020:9.2
    010021:8.5 010100:9.5 010101:9.1 010110:9 010111:8.3 010120:8.4 010121:7.1 010200:9.2
    010201:8.1 010210:8.2 010211:7.1 010220:7.2 010221:5.3 011000:9.5 011001:9.3 011010:9.2
    011011:8.5 011020:8.5 011021:7.3 011100:9.2 011101:8.2 011110:8 011111:7.2 011120:7 011121:5.9
    011200:8.4 011201:7 011210:7.1 011211:5.2 011220:5 011221:3 012001:8.6 012011:7.5 012021:5.2
    012101:7.1 012111:5.2 012121:2.9 012201:6.3 012211:2.9 012221:1.7 100000:9.8 100001:9.5
    100010:9.4 100011:8.7 100020:9.1 100021:8.1 100100:9.4 100101:8.9 100110:8.6 100111:7.4
    100120:7.7 100121:6.4 100200:8.7 100201:7.5 100210:7.4 100211:6.3 100220:6.3 100221:4.9
    101000:9.4 101001:8.9 101010:8.8 101011:7.7 101020:7.6 101021:6.7 101100:8.6 101101:7.6
    101110:7.4 101111:5.8 101120:5.9 101121:5 101200:7.2 101201:5.7 101210:5.7 101211:5.2
    101220:5.2 101221:2.5 102001:8.3 102011:7 102021:5.4 102101:6.5 102111:5.8 102121:2.6
    102201:5.3 102211:2.1 102221:1.3 110000:9.5 110001:9 110010:8.8 110011:7.6 110020:7.6 110021:7
    110100:9 110101:7.7 110110:7.5 110111:6.2 110120:6.1 110121:5.3 110200:7.7 110201:6.6
    110210:6.8 110211:5.9 110220:5.2 110221:3 111000:8.9 111001:7.8 111010:7.6 111011:6.7
    111020:6.2 111021:5.8 111100:7.4 111101:5.9 111110:5.7 111111:5.7 111120:4.7 111121:2.3
    111200:6.1 111201:5.2 111210:5.7 111211:2.9 111220:2.4 111221:1.6 112001:7.1 112011:5.9
    112021:3 112101:5.8 112111:2.6 112121:1.5 112201:2.3 112211:1.3 112221:0.6 200000:9.3
    200001:8.7 200010:8.6 200011:7.2 200020:7.5 200021:5.8 200100:8.6 200101:7.4 200110:7.4
    200111:6.1 200120:5.6 200121:3.4 200200:7 200201:5.4 200210:5.2 200211:4 200220:4 200221:2.2
    201000:8.5 201001:7.5 201010:7.4 201011:5.5 201020:6.2 201021:5.1 201100:7.2 201101:5.7
    201110:5.5 201111:4.1 201120:4.6 201121:1.9 201200:5.3 201201:3.6 201210:3.4 201211:1.9
    201220:1.9 201221:0.8 202001:6.4 202011:5.1 202021:2 202101:4.7 202111:2.1 202121:1.1
    202201:2.4 202211:0.9 202221:0.4 210000:8.8 210001:7.5 210010:7.3 210011:5.3 210020:6 210021:5
    210100:7.3 210101:5.5 210110:5.9 210111:4 210120:4.1 210121:2 210200:5.4 210201:4.3 210210:4.5
    210211:2.2 210220:2 210221:1.1 211000:7.5 211001:5.5 211010:5.8 211011:4.5 211020:4 211021:2.1
    211100:6.1 211101:5.1 211110:4.8 211111:1.8 211120:2 211121:0.9 211200:4.6 211201:1.8
    211210:1.7 211211:0.7 211220:0.8 211221:0.2 212001:5.3 212011:2.4 212021:1.4 212101:2.4
    212111:1.2 212121:0.5 212201:1 212211:0.3 212221:0.1
    """
MACROVECTORS = {
    key: float(score) for key, score in (pair.split(":") for pair in _MACROVECTOR_TABLE.split())
}
# The highest-severity vectors of each EQ level; EQ3's are by EQ6 too. EQ5 (Exploit Maturity)
# is always its highest, Attacked, in a base score, and adds nothing to the distance.
MAX_VECTORS: dict[str, dict[int, list[str]]] = {
    "eq1": {
        0: ["AV:N/PR:N/UI:N"],
        1: ["AV:A/PR:N/UI:N", "AV:N/PR:L/UI:N", "AV:N/PR:N/UI:P"],
        2: ["AV:P/PR:N/UI:N", "AV:A/PR:L/UI:P"],
    },
    "eq2": {0: ["AC:L/AT:N"], 1: ["AC:H/AT:N", "AC:L/AT:P"]},
    "eq4": {0: ["SC:H/SI:S/SA:S"], 1: ["SC:H/SI:H/SA:H"], 2: ["SC:L/SI:L/SA:L"]},
}
MAX_VECTORS_EQ3_EQ6: dict[tuple[int, int], list[str]] = {
    (0, 0): ["VC:H/VI:H/VA:H/CR:H/IR:H/AR:H"],
    (0, 1): ["VC:H/VI:H/VA:L/CR:M/IR:M/AR:H", "VC:H/VI:H/VA:H/CR:M/IR:M/AR:M"],
    (1, 0): ["VC:L/VI:H/VA:H/CR:H/IR:H/AR:H", "VC:H/VI:L/VA:H/CR:H/IR:H/AR:H"],
    (1, 1): [
        "VC:L/VI:H/VA:L/CR:H/IR:M/AR:H",
        "VC:L/VI:H/VA:H/CR:H/IR:M/AR:M",
        "VC:H/VI:L/VA:H/CR:M/IR:H/AR:M",
        "VC:H/VI:L/VA:L/CR:M/IR:H/AR:H",
        "VC:L/VI:L/VA:H/CR:H/IR:H/AR:M",
    ],
    (2, 1): ["VC:L/VI:L/VA:L/CR:H/IR:H/AR:H"],
}
# Each EQ level's depth: its greatest severity distance from its highest vectors, plus one step.
MAX_DEPTHS: dict[str, dict[int, int]] = {
    "eq1": {0: 1, 1: 4, 2: 5},
    "eq2": {0: 1, 1: 2},
    "eq4": {0: 6, 1: 5, 2: 4},
}
MAX_DEPTHS_EQ3_EQ6 = {(0, 0): 7, (0, 1): 6, (1, 0): 8, (1, 1): 8, (2, 1): 10}
_IMPACT = {"H": 0.0, "L": 0.1, "N": 0.2}
_REQUIREMENT = {"H": 0.0, "M": 0.1, "L": 0.2}
_SUBSEQUENT = {"S": 0.0, "H": 0.1, "L": 0.2, "N": 0.3}
# Each metric's values by severity, 0 the most severe, a step 0.1.
_LEVELS: dict[str, dict[str, float]] = {
    "AV": {"N": 0.0, "A": 0.1, "L": 0.2, "P": 0.3},
    "PR": {"N": 0.0, "L": 0.1, "H": 0.2},
    "UI": {"N": 0.0, "P": 0.1, "A": 0.2},
    "AC": {"L": 0.0, "H": 0.1},
    "AT": {"N": 0.0, "P": 0.1},
    "VC": _IMPACT,
    "VI": _IMPACT,
    "VA": _IMPACT,
    "SC": {"H": 0.1, "L": 0.2, "N": 0.3},
    "SI": _SUBSEQUENT,
    "SA": _SUBSEQUENT,
    "CR": _REQUIREMENT,
    "IR": _REQUIREMENT,
    "AR": _REQUIREMENT,
}
_V4_BASE = ("AV", "AC", "AT", "PR", "UI", "VC", "VI", "VA", "SC", "SI", "SA")


def _metrics(text: str) -> dict[str, str]:
    return {name: value for name, _, value in (part.partition(":") for part in text.split("/"))}


def base_score(vector: str) -> float | None:
    """The vector's base score, or None for a CVSS version or a metric value this doesn't know."""
    version, _, rest = vector.partition("/")
    metrics = _metrics(rest)
    if version in ("CVSS:3.0", "CVSS:3.1"):
        return _v3(metrics, version)
    if version == "CVSS:4.0":
        return _v4(metrics)
    return None


def _v3(metrics: dict[str, str], version: str) -> float | None:
    try:
        av, ac, ui, c, i, a = (_V3_WEIGHTS[name][metrics[name]] for name in _V3_WEIGHTS)
        scope = metrics["S"]
        pr = _V3_PRIVILEGES[scope][metrics["PR"]]
    except KeyError:
        return None
    severity = 1 - (1 - c) * (1 - i) * (1 - a)
    if scope == "U":
        impact = 6.42 * severity
    else:
        impact = 7.52 * (severity - 0.029) - 3.25 * (severity - 0.02) ** 15
    if impact <= 0:
        return 0.0
    exploitability = 8.22 * av * ac * pr * ui
    total = impact + exploitability if scope == "U" else 1.08 * (impact + exploitability)
    return _round_up(min(total, 10.0), version)


def _round_up(value: float, version: str) -> float:
    """Up to one decimal; 3.1's way works in integers so 4.000000001 isn't 4.1."""
    if version == "CVSS:3.0":
        return math.ceil(value * 10) / 10
    whole = round(value * 100_000)
    return whole / 100_000 if whole % 10_000 == 0 else (whole // 10_000 + 1) / 10


def _v4(metrics: dict[str, str]) -> float | None:
    chosen = {name: metrics.get(name, "") for name in _V4_BASE}
    if any(value not in _LEVELS[name] or value == "S" for name, value in chosen.items()):
        return None
    # A base score takes the security requirements at their default, High.
    chosen |= {"CR": "H", "IR": "H", "AR": "H"}
    if all(chosen[name] == "N" for name in ("VC", "VI", "VA", "SC", "SI", "SA")):
        return 0.0
    eq = _macrovector(chosen)
    value = MACROVECTORS[_key(eq)]

    def lower(*steps: int) -> float | None:
        return MACROVECTORS.get(
            _key(tuple(level + step for level, step in zip(eq, steps, strict=True)))
        )

    eq1, eq2, eq3, eq4, _, eq6 = eq
    lower_eq3eq6: float | None
    if (eq3, eq6) == (0, 0):
        left, right = lower(0, 0, 0, 0, 0, 1), lower(0, 0, 1, 0, 0, 0)
        lower_eq3eq6 = left if left is not None and right is not None and left > right else right
    elif (eq3, eq6) == (1, 0):
        lower_eq3eq6 = lower(0, 0, 0, 0, 0, 1)
    else:
        lower_eq3eq6 = lower(0, 0, 1, 0, 0, 1 if (eq3, eq6) == (2, 1) else 0)
    distance = _distance(chosen, eq)
    parts = [
        (lower(1, 0, 0, 0, 0, 0), distance["eq1"], MAX_DEPTHS["eq1"][eq1]),
        (lower(0, 1, 0, 0, 0, 0), distance["eq2"], MAX_DEPTHS["eq2"][eq2]),
        (lower_eq3eq6, distance["eq3eq6"], MAX_DEPTHS_EQ3_EQ6[(eq3, eq6)]),
        (lower(0, 0, 0, 1, 0, 0), distance["eq4"], MAX_DEPTHS["eq4"][eq4]),
        # Exploit Maturity's distance is always nothing.
        (lower(0, 0, 0, 0, 1, 0), 0.0, 1),
    ]
    existing = [
        (value - score) * (now / (depth * 0.1)) for score, now, depth in parts if score is not None
    ]
    if existing:
        value -= sum(existing) / len(existing)
    return math.floor(min(max(value, 0.0), 10.0) * 10 + 0.5) / 10


def _key(eq: tuple[int, ...]) -> str:
    return "".join(str(level) for level in eq)


def _macrovector(chosen: dict[str, str]) -> tuple[int, int, int, int, int, int]:
    av, pr, ui = chosen["AV"], chosen["PR"], chosen["UI"]
    if av == pr == ui == "N":
        eq1 = 0
    elif "N" in (av, pr, ui) and av != "P":
        eq1 = 1
    else:
        eq1 = 2
    eq2 = 0 if chosen["AC"] == "L" and chosen["AT"] == "N" else 1
    vulnerable = (chosen["VC"], chosen["VI"], chosen["VA"])
    if vulnerable[:2] == ("H", "H"):
        eq3 = 0
    elif "H" in vulnerable:
        eq3 = 1
    else:
        eq3 = 2
    eq4 = 1 if "H" in (chosen["SC"], chosen["SI"], chosen["SA"]) else 2
    # With every requirement High, EQ6 is 0 whenever any impact on the system is High.
    eq6 = 0 if "H" in vulnerable else 1
    return eq1, eq2, eq3, eq4, 0, eq6


def _distance(chosen: dict[str, str], eq: tuple[int, ...]) -> dict[str, float]:
    """Each EQ's severity distance from the first highest vector of its MacroVector that is no
    less severe in any metric (the last one when none is)."""
    eq1, eq2, eq3, eq4, _, eq6 = eq
    step: dict[str, float] = {}
    for parts in (
        (first, second, third, fourth)
        for first in MAX_VECTORS["eq1"][eq1]
        for second in MAX_VECTORS["eq2"][eq2]
        for third in MAX_VECTORS_EQ3_EQ6[(eq3, eq6)]
        for fourth in MAX_VECTORS["eq4"][eq4]
    ):
        highest = _metrics("/".join(parts))
        step = {
            name: _LEVELS[name][chosen[name]] - _LEVELS[name][highest[name]] for name in _LEVELS
        }
        if all(value >= 0 for value in step.values()):
            break
    return {
        "eq1": step["AV"] + step["PR"] + step["UI"],
        "eq2": step["AC"] + step["AT"],
        "eq3eq6": step["VC"] + step["VI"] + step["VA"] + step["CR"] + step["IR"] + step["AR"],
        "eq4": step["SC"] + step["SI"] + step["SA"],
    }
