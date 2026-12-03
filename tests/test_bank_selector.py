import pytest
from ui.bank_selector import BankSelector


@pytest.fixture
def selector(qapp):
    return BankSelector(names=["A", "B", "C"])


def test_shows_initial_banks(selector):
    assert selector.count() == 4  # 3 banks + "+"


def test_add_bank(selector):
    selector.add_bank("D")
    assert selector.count() == 5  # 4 banks + "+"


def test_bank_change_emits_signal(selector, qtbot):
    signals = []
    selector.bank_changed.connect(signals.append)
    selector.setCurrentIndex(1)
    assert 1 in signals


def test_active_bank_index(selector):
    selector.setCurrentIndex(2)
    assert selector.active_bank == 2


def test_set_banks_rebuilds_tabs(selector):
    selector.set_banks(["A", "B"], current=1)
    assert selector.count() == 3  # 2 banks + "+"
    assert selector.active_bank == 1


def test_set_banks_full_has_no_plus_tab(selector):
    selector.set_banks(list("ABCDEFGH"))
    assert selector.count() == 8
