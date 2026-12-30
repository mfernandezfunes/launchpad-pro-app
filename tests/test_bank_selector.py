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


def test_next_bank_name_uses_button_number():
    from ui.bank_selector import next_bank_name
    assert next_bank_name(["Banco 1"]) == "Banco 2"
    assert next_bank_name(["Batería", "FX"]) == "Banco 3"
    # tras borrar el 2, el nuevo es el 3.º banco pero "Banco 3" ya existe
    assert next_bank_name(["Banco 1", "Banco 3"]) == "Banco 4"


def test_clean_bank_name():
    from ui.bank_selector import clean_bank_name, MAX_NAME_LEN
    assert clean_bank_name("  Batería   1 ") == "Batería 1"
    assert clean_bank_name("   ") == ""
    assert len(clean_bank_name("x" * 50)) == MAX_NAME_LEN


def test_rename_bank_changes_text(selector):
    selector.rename_bank(1, "FX")
    assert selector.tabText(1) == "FX"
    selector.rename_bank(selector.count() - 1, "no")  # pestaña "+": ignorada
    assert selector.tabText(selector.count() - 1) == "+"


def test_double_click_requests_rename(selector, qtbot):
    from PyQt6.QtCore import Qt
    selector.show()
    with qtbot.waitSignal(selector.rename_requested) as blocker:
        qtbot.mouseDClick(selector, Qt.MouseButton.LeftButton,
                          pos=selector.tabRect(2).center())
    assert blocker.args == [2]


def test_context_menu_actions(selector, qtbot):
    menu = selector.build_context_menu(1)
    rename, delete = menu.actions()
    assert delete.isEnabled()
    with qtbot.waitSignal(selector.delete_requested) as blocker:
        delete.trigger()
    assert blocker.args == [1]


def test_delete_disabled_with_single_bank(qapp):
    from ui.bank_selector import BankSelector
    s = BankSelector(names=["A"])
    assert not s.build_context_menu(0).actions()[1].isEnabled()


def test_add_bank_when_reaching_max(qapp):
    from ui.bank_selector import BankSelector
    s = BankSelector(names=list("ABCDEFG"))
    s.add_bank("H")
    assert s.count() == 8 and s.tabText(7) == "H"  # sin "+"
