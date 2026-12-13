import pathlib
HTML = pathlib.Path(__file__).resolve().parents[1].joinpath("index.html").read_text(encoding="utf-8")

def test_sold_history_grouping():
    assert "function buildSoldHistory()" in HTML
    assert "d.search_key || d.series" in HTML
    assert "avgFold" in HTML and "minFold" in HTML and "maxFold" in HTML
    assert "lastSoldHkd" in HTML and "lastClosedDate" in HTML

def test_reliability_label():
    assert "function reliabilityText" in HTML
    assert "badge-reliability" in HTML
    assert "樣本少" in HTML
    assert "st.count < 3" in HTML
    assert "未有同款成交紀錄" in HTML

def test_denominator_transparency():
    assert "function denominatorStats()" in HTML
    assert "已追蹤結標總數（分母）" in HTML
    assert "接近或高過參考價" in HTML
    assert 'id="hist-stats"' in HTML

def test_history_line_on_hist_cards():
    assert "同款成交歷史" in HTML
    assert "soldHistoryText(d, soldStats)" in HTML
