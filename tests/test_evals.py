import json
from pathlib import Path

from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet


def test_the_evalset_and_its_config_load():
    es = EvalSet.model_validate_json(Path("adk/evals/retail_stories.evalset.json").read_text())
    assert len(es.eval_cases) == 6
    EvalConfig.model_validate(json.loads(Path("adk/evals/test_config.json").read_text()))


def test_question_bank_is_well_formed():
    import yaml

    bank = yaml.safe_load(Path("adk/evals/question_bank.yaml").read_text())
    assert len(bank) >= 30
    for item in bank:
        assert item["kind"] and item["question"] and item["expect"], item
    assert len({i["kind"] for i in bank}) >= 15  # many kinds of question, not one
