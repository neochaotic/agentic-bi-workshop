import json
from pathlib import Path

from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet


def test_the_evalset_and_its_config_load():
    es = EvalSet.model_validate_json(Path("adk/evals/retail_stories.evalset.json").read_text())
    assert len(es.eval_cases) == 6
    EvalConfig.model_validate(json.loads(Path("adk/evals/test_config.json").read_text()))
