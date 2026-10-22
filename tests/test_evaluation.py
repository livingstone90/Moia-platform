from ledger.evaluation import cer, field_accuracy, wer


def test_wer_and_cer():
    assert wer("tafi kilo nne", "tafi kilo nne") == 0
    assert abs(wer("tafi kilo nne", "tafi kilo tano") - 1 / 3) < 1e-9
    assert cer("abc", "abd") == 1 / 3


def test_field_accuracy_counts_missing_records_as_wrong():
    truth = [{"species_local": "tafi", "weight_kg": 4}, {"species_local": "pono", "weight_kg": 6}]
    res = field_accuracy([{"species_local": "tafi", "weight_kg": 4}], truth, fields=["species_local", "weight_kg"])
    assert res["correct"] == 2 and res["total"] == 4
