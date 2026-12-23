"""PC builder: compatibility rules, build by budget and the page."""
from PySide6.QtWidgets import QApplication

from app.i18n import S
from core import pcbuild
from core.pcbuild import BY_ID, build_for_budget, check, min_budget, problems, total_price


def keys(checks):
    return {c.key for c in checks}


def test_catalog_is_consistent():
    assert len(BY_ID) == len(pcbuild.CATALOG)
    for p in pcbuild.CATALOG:
        assert p.kind in pcbuild.KINDS and p.price > 0
    sockets = {p.socket for p in pcbuild.parts("cpu")}
    assert sockets == {p.socket for p in pcbuild.parts("mobo")}
    for k in pcbuild.KINDS:
        assert "bd_k_" + k in S


def test_detects_incompatible_parts():
    b = {"cpu": BY_ID["r7_7800x3d"], "mobo": BY_ID["z790_d5"], "ram": BY_ID["ddr4_16"],
         "gpu": BY_ID["rtx5090"], "case": BY_ID["case_air"], "psu": BY_ID["psu_550"], "storage": BY_ID["nvme_1tb"]}
    k = keys(check(b))
    assert {"bd_c_socket_bad", "bd_c_mem_bad", "bd_c_psu_bad", "bd_c_cool_none"} <= k
    assert "bd_c_len_ok" in k                                     # 350 mm card in a 380 mm case
    b["case"] = BY_ID["case_matx"]
    k = keys(check(b))
    assert {"bd_c_len_bad", "bd_c_form_bad"} <= k                 # ATX board + 350 mm card in a mATX case


def test_f_cpu_needs_a_graphics_card_and_stock_cooler_counts():
    b = {"cpu": BY_ID["i5_12400f"], "mobo": BY_ID["b760m_d4"], "ram": BY_ID["ddr4_16"]}
    k = keys(check(b))
    assert "bd_c_display_bad" in k and "bd_c_cool_stock" in k and "bd_c_socket_ok" in k and "bd_c_mem_ok" in k
    assert "bd_c_missing" in k


def test_good_build_has_no_problems():
    b = {"cpu": BY_ID["r7_9800x3d"], "mobo": BY_ID["b650"], "ram": BY_ID["ddr5_32"], "gpu": BY_ID["rtx5080"],
         "storage": BY_ID["nvme_2tb"], "psu": BY_ID["psu_850"], "case": BY_ID["case_air"], "cooler": BY_ID["cool_dual"]}
    c = check(b)
    assert problems(c) == 0 and all(x.state == "ok" for x in c)


def test_budget_builds_are_compatible_and_fit():
    for use in ("gaming", "work"):
        lo = min_budget(use)
        assert build_for_budget(lo - 1, use) is None
        for sar in (lo, 3000, 4000, 5000, 7000, 10000, 15000, 40000):
            b = build_for_budget(sar, use)
            if sar < lo:
                continue
            assert b is not None, (use, sar)
            assert total_price(b) <= sar
            assert problems(check(b)) == 0, (use, sar, [c.key for c in check(b)])
            assert not any(c.key == "bd_c_missing" for c in check(b))
            if use == "gaming":
                assert "gpu" in b


def test_bigger_budget_gets_better_gpu():
    small = build_for_budget(5000, "gaming")
    big = build_for_budget(12000, "gaming")
    assert big["gpu"].game > small["gpu"].game


def test_currency():
    assert pcbuild.to_sar(1000, "USD") == 3750 and pcbuild.to_sar(500, "SAR") == 500
    assert pcbuild.money(375, "USD") == "100 USD" and pcbuild.money(25725, "SAR") == "25,725 SAR"
    assert BY_ID["rtx5090"].price > 20000          # Amazon.sa price, not a USD figure


def test_check_messages_are_translated():
    for k in ("bd_c_missing", "bd_c_socket_ok", "bd_c_socket_bad", "bd_c_mem_ok", "bd_c_mem_bad", "bd_c_form_ok",
              "bd_c_form_bad", "bd_c_len_ok", "bd_c_len_bad", "bd_c_psu_ok", "bd_c_psu_warn", "bd_c_psu_bad",
              "bd_c_cool_ok", "bd_c_cool_weak", "bd_c_cool_stock", "bd_c_cool_none", "bd_c_display_bad",
              "bd_c_display_igpu", "bd_c_bottleneck", "nav_build", "home_tool_build", "home_tool_build_d"):
        assert k in S


def test_build_page():
    QApplication.instance() or QApplication([])
    from ui.pages.build import BuildPage
    p = BuildPage(ctl=None)
    p.currency.setCurrentIndex(p.currency.findData("USD"))
    p.budget.setValue(1500)
    p.make_build()
    assert p.result and p.res_box.count() >= 7
    p._send_to_check()
    assert p.stack.currentIndex() == 1
    chosen = {k: v for k, v in p.chosen().items() if v}
    assert chosen == p.result
    p.budget.setValue(100)
    p.make_build()
    assert p.result is None and p.res_info.text()
