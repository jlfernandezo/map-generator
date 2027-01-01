"""Compile survey measurements once. Both versions of generate read identical rules."""

import json
from pathlib import Path

from mapgen.temple_survey import compile_rules

root = Path(__file__).parent
rules = json.loads((root / "annotations.json").read_text())
for survey in sorted(root.glob("*-survey.json")):
    data = json.loads((root / survey.name.replace("-survey", "")).read_text())
    result = compile_rules(survey, data, rules)
    print(result["object"], result["qid"], result["width_m"], result["sample_srgb"], len(result["observations"]))
(root / "rules.json").write_text(json.dumps(rules, indent=2) + "\n")
