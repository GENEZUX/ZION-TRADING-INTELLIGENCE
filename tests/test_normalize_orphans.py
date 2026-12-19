"""Tests para normalize_orphans.py: parser de Kraken y dicts."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from normalize_orphans import parse_list_ohlc, parse_dict


def test_parse_list_kraken_valido():
    payload = [1792709220, "81235.8", "81235.8", "81225.3", "81225.3", "81230.5", "0.18185448", 176]
    rec = parse_list_ohlc(payload)
    assert rec is not None
    assert rec["instrument_id"] == "BTC/USD"
    assert rec["asset_class"] == "crypto"
    assert rec["open"] == 81235.8
    assert rec["high"] == 81235.8
    assert rec["low"] == 81225.3
    assert rec["close"] == 81225.3
    assert rec["volume"] == 0.18185448
    assert rec["interval"] == "1m"


def test_parse_list_kraken_invalido():
    assert parse_list_ohlc([1, 2, 3]) is None
    assert parse_list_ohlc("no es lista") is None
    assert parse_list_ohlc([1, "not-a-number", 3, 4, 5, 6, 7, 8]) is None


def test_parse_dict_ohlc_completo():
    payload = {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 10, "instrument": "AAPL", "asset_class": "equity", "interval": "1d", "event_time": "2026-10-24T00:00:00Z"}
    rec = parse_dict(payload, "2026-10-24T00:00:00Z")
    assert rec is not None
    assert rec["instrument_id"] == "AAPL"
    assert rec["asset_class"] == "equity"
    assert rec["open"] == 100.0
    assert rec["close"] == 100.5
    assert rec["interval"] == "1d"


def test_parse_dict_sin_ohlc():
    payload = {"precio": 25319.77, "source": "yahoo"}
    assert parse_dict(payload, "2026-10-24T00:00:00Z") is None


def test_parse_dict_con_not_a_number():
    payload = {"open": 100, "high": 101, "low": 99, "close": "not-a-number", "volume": 10}
    assert parse_dict(payload, "2026-10-24T00:00:00Z") is None
