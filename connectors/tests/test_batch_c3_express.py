"""Comprehensive offline unit tests for Batch C3 Express Logistics connectors:
sf-express and cainiao.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest


ROOT = Path(__file__).resolve().parents[2]
CS_PATH = ROOT / "macOS/Resources/OddotID/connector_sources.py"
C3_PATH = ROOT / "macOS/Tools/Exchange/staged_adapters/batch_c3_express.py"
GUIDES_ROOT = ROOT / "macOS/Resources/SourceGuides"
IMAGES_ROOT = ROOT / "macOS/Resources/GuideImages"
KITS_ROOT = ROOT / "macOS/Tools/Exchange/kits"

SERVICES = ("sf-express", "cainiao")

LOCAL_CONNECTOR_SECRET_RE = re.compile(
    r"(?i)-----BEGIN .*PRIVATE KEY"
    r"|\b(?:gh[pousr]_|sk-|ntn_|ya29\.)[a-z0-9_\-]{12,}"
    r"|(?:password|token|api[_-]?key)\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{10,}"
)

FORBIDDEN_EDITION_STRINGS = (
    "国内版",
    "国际版",
    "海外版",
    "DeepSeek版",
    "Codex版",
    "CN Edition",
    "Global Edition",
)

RAW_MOBILE_RE = re.compile(r"(?<![A-Za-z0-9])1[3-9]\d{9}(?![A-Za-z0-9])")


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


cs = _load_module("batch_c3_connector_sources", CS_PATH)
c3 = _load_module("batch_c3_express", C3_PATH)


def _rows_text(rows) -> str:
    return "\n".join(f"{r[3]}\n{r[4]}" for r in rows)


# ---------------------------------------------------------------------------
# 1. Isolated stdlib import & catalog metadata
# ---------------------------------------------------------------------------


def test_isolated_stdlib_import_and_exports():
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            "-c",
            (
                f"import sys; sys.path.insert(0, {str(C3_PATH.parent)!r}); "
                "import batch_c3_express as m; "
                "assert m.EXTRA_HOSTS == set(); "
                "assert m.CLOUD_SERVICES == (); "
                "assert m.ALL_NEW_SERVICES == ('sf-express', 'cainiao'); "
                "assert len(m.ADAPTER_SPECS) == 2; "
                "print('BATCH_C3_STDLIB_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BATCH_C3_STDLIB_OK" in proc.stdout

    required_keys = {
        "id",
        "zh",
        "en",
        "scope_zh",
        "scope_en",
        "source_type",
        "requires_secret",
        "optional_secret",
        "needs_scope",
        "portal_url",
        "portal_zh",
        "portal_en",
        "symbol",
        "accent_group",
        "live_mcp",
        "upstream_refs",
        "kit_files",
        "summary_notes",
    }
    ids = []
    for spec in c3.ADAPTER_SPECS:
        assert required_keys.issubset(spec.keys())
        ids.append(spec["id"])
        assert 1 <= len(spec["zh"]) <= 40
        assert 1 <= len(spec["en"]) <= 40
        assert 1 <= len(spec["scope_zh"]) <= 75
        assert 1 <= len(spec["scope_en"]) <= 75
        assert spec["source_type"] == "local_import"
        assert spec["requires_secret"] is False
        assert spec["optional_secret"] is False
        assert spec["needs_scope"] is True
        assert spec["live_mcp"]["risk_default"] == "read"
        assert spec["live_mcp"]["offline_only"] is True
        serialized = json.dumps(spec, ensure_ascii=False)
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in serialized
        assert LOCAL_CONNECTOR_SECRET_RE.search(serialized) is None

    assert tuple(ids) == SERVICES


# ---------------------------------------------------------------------------
# 2. SF Express: parsing, dedup, phone masking, official URL, live helper
# ---------------------------------------------------------------------------


def test_sf_express_sample_json_sync_dedup_and_phone_masking():
    sample = KITS_ROOT / "sf-express" / "sample-sf-express.json"
    rows, tools = c3.sf_express_sync(cs, str(sample))

    # 1 summary + 3 unique waybills (SF1608923456789 deduplicated from 2 events)
    assert len(rows) == 4
    assert rows[0][0] == "sf-express:summary"
    assert len(tools) == 1
    assert tools[0][0] == "sf_express_parse_waybill"
    assert tools[0][4] == "read"

    by_key = {r[0]: r for r in rows}
    wb1 = by_key["sf-express:waybill:SF1608923456789"]
    wb2 = by_key["sf-express:waybill:SF1608923456790"]
    wb3 = by_key["sf-express:waybill:SF1608923456791"]

    # Merged status advances from 已揽收 -> 派送中 and preserves timeline
    assert "派送中" in wb1[3]
    assert "已揽收" in wb1[4] and "派送中" in wb1[4]
    assert "138****8000" in wb1[4]
    assert "139****8899" in wb1[4]
    assert "运输中" in wb2[3]
    assert "已签收" in wb3[3]

    # Official SF tracking URL & Kuaidi100 cross-reference note present
    for r in rows:
        assert "https://www.sf-express.com/chn/sc/waybill" in r[4]
        assert "kuaidi100" in r[4]
        assert "后 4 位" in r[4]

    # Zero raw 11-digit mobile numbers anywhere in output
    all_text = _rows_text(rows)
    assert "13800138000" not in all_text
    assert "13912348899" not in all_text
    assert RAW_MOBILE_RE.search(all_text) is None


def test_sf_express_txt_csv_jsonl_folder_and_monotonic_status(tmp_path):
    # File 1: GB18030 CSV with already-signed waybill + phone with dashes
    csv_path = tmp_path / "01_sf.csv"
    csv_content = (
        "运单号,状态,更新时间,联系电话,备注\n"
        "SF1381234800012,已签收,2026-12-29 15:00:00,138-1234-8000,本人签收\n"
    )
    csv_path.write_bytes(csv_content.encode("gb18030"))

    # File 2: TXT SMS with an OLDER collected notice for the SAME waybill + a second waybill
    txt_path = tmp_path / "02_sms.txt"
    txt_path.write_text(
        "【顺丰速运】您的快件SF1381234800012于2026-12-27 09:00已揽收，联系138 1234 8000。\n"
        "【顺丰速运】快件SF99887766554433正从上海发往北京，正在运输中。\n",
        encoding="utf-8",
    )

    # File 3: JSONL with duplicate SF99887766554433 (case-insensitive lowercase sf)
    jsonl_path = tmp_path / "03_updates.jsonl"
    jsonl_path.write_text(
        json.dumps({"_type": "header", "version": 1})
        + "\n"
        + json.dumps(
            {
                "waybill": "sf99887766554433",
                "status": "派送中",
                "courier_phone": "15900112233",
                "updated_at": "2026-12-29T11:20:00+08:00",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    rows, _ = c3.sf_express_sync(cs, str(tmp_path))
    assert len(rows) == 3  # summary + 2 unique waybills
    by_key = {r[0]: r for r in rows}

    # SF1381234800012 MUST stay intact (not masked as a phone!) AND remain 已签收
    wb_a = by_key["sf-express:waybill:SF1381234800012"]
    assert "SF1381234800012" in wb_a[3]
    assert "已签收" in wb_a[3]
    assert "138****8000" in wb_a[4]

    wb_b = by_key["sf-express:waybill:SF99887766554433"]
    assert "派送中" in wb_b[3]
    assert "159****2233" in wb_b[4]

    all_text = _rows_text(rows)
    assert "138-1234-8000" not in all_text
    assert "138 1234 8000" not in all_text
    assert "15900112233" not in all_text
    assert RAW_MOBILE_RE.search(all_text) is None


def test_sf_express_live_helper_parse_waybill():
    sms = (
        "【顺丰速运】您的快件SF1608923456789与SF1608923456799正在为您派送，"
        "派件员赵师傅13612345678，预计今日17:00前送达。"
    )
    res = c3.sf_express_parse_waybill(cs, sms)
    assert res["ok"] is True
    assert res["courier"] == "顺丰速运"
    assert res["waybill"] == "SF1608923456789"
    assert res["waybills"] == ["SF1608923456789", "SF1608923456799"]
    assert res["status"] == "派送中"
    assert res["status_code"] == "out_for_delivery"
    assert res["tracking_url"] == "https://www.sf-express.com/chn/sc/waybill"
    assert res["masked_phones"] == ["136****5678"]
    assert "13612345678" not in json.dumps(res, ensure_ascii=False)
    assert "kuaidi100" in res["kuaidi100_hint"]

    # Inline scope sync with bare waybill
    rows, tools = c3.sf_express_sync(cs, "SF1608923456789")
    assert len(rows) == 2
    assert rows[1][0] == "sf-express:waybill:SF1608923456789"
    assert tools[0][0] == "sf_express_parse_waybill"

    # Empty text raises Failure("format")
    with pytest.raises(cs.Failure) as exc:
        c3.sf_express_parse_waybill(cs, "   ")
    assert str(exc.value) == "format"


def test_sf_express_empty_scope_ready_state(monkeypatch, tmp_path):
    monkeypatch.setattr(c3, "_default_import_dir", lambda cid: tmp_path / cid)
    rows, tools = c3.sf_express_sync(cs, "")
    assert len(rows) == 1
    assert rows[0][0] == "sf-express:ready"
    assert len(tools) == 1
    assert tools[0][0] == "sf_express_parse_waybill"


# ---------------------------------------------------------------------------
# 3. Cainiao: dedup, station/address/deadline, default masking & auto-clear
# ---------------------------------------------------------------------------


def test_cainiao_sample_json_default_masking_and_auto_clear_on_pickup():
    sample = KITS_ROOT / "cainiao" / "sample-cainiao.json"
    rows, tools = c3.cainiao_sync(cs, str(sample))

    # 1 summary + 3 unique (carrier, tracking_number) parcels (ZTO758899001122 merged!)
    assert len(rows) == 4
    assert rows[0][0] == "cainiao:summary"
    assert len(tools) == 1
    assert tools[0][0] == "cainiao_parse_notice"
    assert tools[0][4] == "read"

    all_text = _rows_text(rows)

    # CRITICAL PRIVACY RULE 1: Default masking for pending parcels
    assert "取件码：[已隐藏，尾号 **48]" in all_text
    assert "取件码：[已隐藏，尾号 **92]" in all_text
    assert "12-3-1048" not in all_text
    assert "8-4-3092" not in all_text

    # Station, address, arrival time, pickup deadline & phone masking verified
    assert "望京SOHO北门菜鸟驿站" in all_text
    assert "北京市朝阳区阜通东大街1号院塔1底商108室" in all_text
    assert "取件时限：48小时内免费保管（2026-12-31 09:30前）" in all_text
    assert "137****7000" in all_text
    assert "13700137000" not in all_text
    assert RAW_MOBILE_RE.search(all_text) is None

    # CRITICAL PRIVACY RULE 2: Picked-up parcel ZTO758899001122 has pickup code COMPLETELY cleared
    zto_rows = [r for r in rows if "ZTO758899001122" in r[3] or "ZTO758899001122" in r[4]]
    assert len(zto_rows) == 1
    zto_entry = zto_rows[0]
    assert "已取件" in zto_entry[3]
    assert "已清除" in zto_entry[4]
    assert "5-1-2086" not in zto_entry[4]
    assert "**86" not in zto_entry[4]
    assert "2086" not in zto_entry[4]


def test_cainiao_reveal_code_opt_in_still_clears_picked_up_parcels():
    sample = KITS_ROOT / "cainiao" / "sample-cainiao.json"
    rows, _ = c3.cainiao_sync(cs, str(sample), reveal_code=True)

    yt_entry = next(r for r in rows if "YT8899001122334" in r[4])
    zto_entry = next(r for r in rows if "ZTO758899001122" in r[4])

    # Pending parcel reveals when explicitly opted in
    assert "12-3-1048" in yt_entry[4]
    # Picked-up parcel NEVER reveals pickup code even when reveal_code=True!
    assert "已清除" in zto_entry[4]
    assert "5-1-2086" not in zto_entry[4]
    assert "**86" not in zto_entry[4]
    assert "2086" not in zto_entry[4]


def test_cainiao_out_of_order_pickup_and_carrier_dedup_and_multiline_txt(tmp_path):
    # File 1: Multi-line structured arrival notice (pending) + another notice that gets picked up
    f1 = tmp_path / "01_arrivals.txt"
    f1.write_text(
        "【菜鸟驿站】包裹到站通知\n"
        "快递公司：圆通速递\n"
        "运单号：YT5555666677778\n"
        "驿站名称：三里屯太古里南区菜鸟驿站\n"
        "驿站地址：北京市朝阳区三里屯路19号院底商\n"
        "到站时间：2026-12-29 09:00\n"
        "取件时限：48小时内（2026-12-31 09:00前免费保管）\n"
        "取件码：9-2-4077\n\n"
        "【菜鸟驿站】您的中通快递包裹(运单号75998877665544)尚未取件，已到达朝阳门菜鸟驿站（朝阳门内大街8号），"
        "请凭取件码3-1-8824于2026-12-30 20:00前取件。\n",
        encoding="utf-8",
    )

    # File 2: Later delivery/pickup confirmation for YT5555666677778 (even mentions old code -> must be wiped!)
    # PLUS a same-tracking-number parcel under a DIFFERENT carrier (圆通 vs 中通) to test (carrier, tracking) key!
    f2 = tmp_path / "02_updates.csv"
    f2.write_bytes(
        (
            "carrier,tracking_number,status,pickup_code,updated_at,text\n"
            "圆通速递,YT5555666677778,delivered,9-2-4077,2026-12-29 14:30:00,包裹YT5555666677778已签收，原取件码9-2-4077失效\n"
            "圆通速递,75998877665544,待取件,6-5-1199,2026-12-29 11:00:00,圆通同号测试包裹\n"
        ).encode("gb18030")
    )

    rows, _ = c3.cainiao_sync(cs, str(tmp_path))
    # 1 summary + 3 parcels: (圆通, YT5555666677778), (中通, 75998877665544), (圆通, 75998877665544)
    assert len(rows) == 4

    yt_cleared = next(r for r in rows if "YT5555666677778" in r[4])
    assert "已签收" in yt_cleared[3]
    assert "三里屯太古里南区菜鸟驿站" in yt_cleared[4]
    assert "北京市朝阳区三里屯路19号院底商" in yt_cleared[4]
    assert "已清除" in yt_cleared[4]
    assert "9-2-4077" not in yt_cleared[4]
    assert "**77" not in yt_cleared[4]
    assert "4077" not in yt_cleared[4]

    # Negation check: "尚未取件" must remain 待取件 and masked as **24
    zto_pending = next(r for r in rows if "中通快递" in r[3] and "75998877665544" in r[3])
    assert "待取件" in zto_pending[3]
    assert "取件码：[已隐藏，尾号 **24]" in zto_pending[4]
    assert "3-1-8824" not in zto_pending[4]
    assert "朝阳门内大街8号" in zto_pending[4]
    assert "2026-12-30 20:00前" in zto_pending[4]

    # Different carrier with same numeric tracking number stays separate
    yto_other = next(r for r in rows if "圆通速递" in r[3] and "75998877665544" in r[3])
    assert "取件码：[已隐藏，尾号 **99]" in yto_other[4]
    assert "6-5-1199" not in yto_other[4]


def test_cainiao_carrierless_pickup_clears_earlier_arrival(tmp_path):
    """A generic pickup SMS without carrier name still merges with its arrival by tracking number."""
    f = tmp_path / "notices.json"
    f.write_text(
        json.dumps(
            [
                {
                    "carrier": "中通快递",
                    "tracking_number": "75112233445566",
                    "station": "国贸菜鸟驿站",
                    "pickup_code": "582948",
                    "status": "待取件",
                    "updated_at": "2026-12-28T10:00:00+08:00",
                },
                {
                    "tracking_number": "75112233445566",
                    "status": "picked_up",
                    "updated_at": "2026-12-28T16:00:00+08:00",
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows, _ = c3.cainiao_sync(cs, str(f))
    assert len(rows) == 2
    parcel_row = rows[1]
    assert "已取件" in parcel_row[3]
    assert "582948" not in parcel_row[4]
    assert "**48" not in parcel_row[4]
    assert "已清除" in parcel_row[4]


def test_cainiao_live_helper_parse_notice_masking_and_clearance():
    arrival_sms = (
        "【菜鸟驿站】您的圆通速递包裹YT8899001122334已到达望京SOHO北门菜鸟驿站（阜通东大街1号院108室），"
        "凭取件码12-3-1048请于2026-12-31 18:00前取件，站长13812349999。"
    )
    # 1. Default (masked)
    masked_res = c3.cainiao_parse_notice(cs, arrival_sms)
    assert masked_res["ok"] is True
    assert masked_res["carrier"] == "圆通速递"
    assert masked_res["tracking_number"] == "YT8899001122334"
    assert masked_res["station"] == "望京SOHO北门菜鸟驿站"
    assert masked_res["address"] == "阜通东大街1号院108室"
    assert "2026-12-31 18:00前" in masked_res["pickup_deadline"]
    assert masked_res["status"] == "待取件"
    assert masked_res["pickup_code"] == ""
    assert masked_res["pickup_codes"] == []
    assert masked_res["pickup_code_masked"] is True
    assert masked_res["pickup_code_cleared"] is False
    assert masked_res["pickup_code_display"] == "取件码：[已隐藏，尾号 **48]"
    assert masked_res["masked_phones"] == ["138****9999"]
    dumped = json.dumps(masked_res, ensure_ascii=False)
    assert "12-3-1048" not in dumped
    assert "13812349999" not in dumped

    # 2. Explicit opt-in reveal_code=True on pending parcel
    revealed_res = c3.cainiao_parse_notice(cs, arrival_sms, reveal_code=True)
    assert revealed_res["pickup_code"] == "12-3-1048"
    assert revealed_res["pickup_codes"] == ["12-3-1048"]
    assert revealed_res["pickup_code_masked"] is False
    assert "13812349999" not in json.dumps(revealed_res, ensure_ascii=False)

    # 3. Picked-up / delivered notice -> ALWAYS cleared even with reveal_code=True!
    picked_sms = "【菜鸟驿站】您的圆通速递包裹YT8899001122334已取件，原取件码12-3-1048已作废。"
    for opt in (False, True):
        picked_res = c3.cainiao_parse_notice(cs, picked_sms, reveal_code=opt)
        assert picked_res["status"] == "已取件"
        assert picked_res["pickup_code"] == ""
        assert picked_res["pickup_codes"] == []
        assert picked_res["pickup_code_cleared"] is True
        assert "已清除" in picked_res["pickup_code_display"]
        ser = json.dumps(picked_res, ensure_ascii=False)
        assert "12-3-1048" not in ser
        assert "**48" not in ser
        assert "1048" not in ser

    # Empty input raises Failure("format")
    with pytest.raises(cs.Failure) as exc:
        c3.cainiao_parse_notice(cs, "")
    assert str(exc.value) == "format"


def test_cainiao_empty_scope_ready_state(monkeypatch, tmp_path):
    monkeypatch.setattr(c3, "_default_import_dir", lambda cid: tmp_path / cid)
    rows, tools = c3.cainiao_sync(cs, "")
    assert len(rows) == 1
    assert rows[0][0] == "cainiao:ready"
    assert len(tools) == 1
    assert tools[0][0] == "cainiao_parse_notice"


# ---------------------------------------------------------------------------
# 3b. Audit regression tests: phone masking, bracketed codes, boundary scrub,
#     English negations, cumulative dir cap, default-dir symlink guards
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "phone_raw,expected_masked",
    [
        ("+8613800138000", "138****8000"),
        ("+86-138-0013-8000", "138****8000"),
        ("+86 138 0013 8000", "138****8000"),
        ("8613800138000", "138****8000"),
        ("138-0013 8000", "138****8000"),
        ("138 0013-8000", "138****8000"),
    ],
)
def test_mobile_phone_masking_audit_variants_preserve_waybills(phone_raw, expected_masked):
    sf_text = (
        f"【顺丰速运】快件SF8613700137000与SF1370013700012正在派送，"
        f"联系派件员{phone_raw}，另参考单号758613700137000。"
    )
    sf_res = c3.sf_express_parse_waybill(cs, sf_text)
    sf_dump = json.dumps(sf_res, ensure_ascii=False)
    assert "SF8613700137000" in sf_res["waybills"]
    assert "SF1370013700012" in sf_res["waybills"]
    assert "758613700137000" in sf_res["masked_text"]
    assert expected_masked in sf_res["masked_phones"]
    assert expected_masked in sf_res["masked_text"]
    assert phone_raw not in sf_dump
    assert "00138000" not in sf_dump

    # Also verify in Cainiao parser + tracking label protection for bare 13-digit 86...
    cn_text = f"【菜鸟驿站】运单号：8613700137000已到达望京菜鸟驿站，取件码12-3-1048，站长电话：{phone_raw}。"
    cn_res = c3.cainiao_parse_notice(cs, cn_text)
    cn_dump = json.dumps(cn_res, ensure_ascii=False)
    assert cn_res["tracking_number"] == "8613700137000"
    assert expected_masked in cn_res["masked_phones"]
    assert expected_masked in cn_res["masked_text"]
    assert "运单号：8613700137000" in cn_res["masked_text"]
    assert phone_raw not in cn_dump
    assert "00138000" not in cn_dump


@pytest.mark.parametrize(
    "notice_text,raw_code,tail",
    [
        ("【菜鸟驿站】包裹YT8899001122334已到站，凭取件码【582948】取件。", "582948", "**48"),
        ("【菜鸟驿站】包裹YT8899001122334已到站，取件码[12-3-1048]请及时领取。", "12-3-1048", "**48"),
        ("【菜鸟驿站】包裹YT8899001122334已到站，取件码「662291」请领取。", "662291", "**91"),
        ("【菜鸟驿站】包裹YT8899001122334已到站，取件码(773355)请领取。", "773355", "**55"),
        ('【菜鸟驿站】包裹YT8899001122334已到站，取件码"884466"请领取。', "884466", "**66"),
    ],
)
def test_cainiao_bracketed_and_quoted_pickup_codes_extracted_and_masked(notice_text, raw_code, tail):
    res = c3.cainiao_parse_notice(cs, notice_text)
    assert res["status"] == "待取件"
    assert res["pickup_code_masked"] is True
    assert res["pickup_code_display"] == f"取件码：[已隐藏，尾号 {tail}]"
    assert raw_code not in json.dumps(res, ensure_ascii=False)

    # Reveal opt-in extracts exact code
    rev = c3.cainiao_parse_notice(cs, notice_text, reveal_code=True)
    assert rev["pickup_code"] == raw_code


def test_cainiao_boundary_scrub_does_not_corrupt_dates_or_tracking_numbers(tmp_path):
    """Pickup code '2026' MUST NOT corrupt YT2026001122334 or 2026-12-29 / 2026/12/29 / 2026年12月29日."""
    sms_pending = (
        "【菜鸟驿站】您的圆通速递包裹YT2026001122334于2026-12-29 10:00到达望京菜鸟驿站，"
        "凭取件码【2026】请于2026/12/31前（2026年12月31日）取件。"
    )
    res = c3.cainiao_parse_notice(cs, sms_pending)
    assert res["tracking_number"] == "YT2026001122334"
    assert res["pickup_code_display"] == "取件码：[已隐藏，尾号 **26]"
    assert "YT2026001122334" in res["masked_text"]
    assert "2026-12-29" in res["masked_text"]
    assert "2026/12/31" in res["masked_text"]
    assert "2026年12月31日" in res["masked_text"]
    assert "【[已隐藏，尾号 **26]】" in res["masked_text"]
    assert "【2026】" not in res["masked_text"]

    # Also verify in cainiao_sync when later marked picked up!
    f = tmp_path / "code_2026.json"
    f.write_text(
        json.dumps(
            [
                {
                    "carrier": "圆通速递",
                    "tracking_number": "YT2026001122334",
                    "station": "望京菜鸟驿站",
                    "arrival_time": "2026-12-29 10:00",
                    "pickup_code": "2026",
                    "status": "待取件",
                    "text": sms_pending,
                },
                {
                    "carrier": "圆通速递",
                    "tracking_number": "YT2026001122334",
                    "status": "已取件",
                    "updated_at": "2026-12-29T18:00:00+08:00",
                    "text": "包裹YT2026001122334于2026-12-29已取件，原取件码【2026】失效。",
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows, _ = c3.cainiao_sync(cs, str(f))
    parcel_row = rows[1]
    assert "YT2026001122334" in parcel_row[3]
    assert "YT2026001122334" in parcel_row[4]
    assert "2026-12-29" in parcel_row[4]
    assert "【[已清除]】" in parcel_row[4]
    assert "【2026】" not in parcel_row[4]
    assert "**26" not in parcel_row[4]


@pytest.mark.parametrize(
    "text,code,tail",
    [
        ("YT8899001122334 not picked up yet, pickup code 12-3-1048", "12-3-1048", "**48"),
        ("YT8899001122335 not yet picked up, pickup code 5-2-3049", "5-2-3049", "**49"),
        ("YT8899001122336 unpicked parcel at station, pickup code 6-1-4050", "6-1-4050", "**50"),
        ("YT8899001122337 not delivered yet, pickup code 7-3-5051", "7-3-5051", "**51"),
        ("YT8899001122338 undelivered parcel, pickup code 8-4-6052", "8-4-6052", "**52"),
    ],
)
def test_cainiao_english_negations_stay_awaiting_pickup(text, code, tail):
    res = c3.cainiao_parse_notice(cs, text)
    assert res["status_code"] == "awaiting_pickup"
    assert res["status"] == "待取件"
    assert res["pickup_code_cleared"] is False
    assert res["pickup_code_masked"] is True
    assert res["pickup_code_display"] == f"取件码：[已隐藏，尾号 {tail}]"
    assert code not in json.dumps(res, ensure_ascii=False)

    # Reveal opt-in still returns code since it was NOT picked up
    rev = c3.cainiao_parse_notice(cs, text, reveal_code=True)
    assert rev["pickup_code"] == code


@pytest.mark.parametrize("sync_fn", [c3.sf_express_sync, c3.cainiao_sync])
def test_cumulative_directory_byte_cap_enforced(sync_fn, tmp_path, monkeypatch):
    monkeypatch.setattr(c3, "MAX_LOCAL_FILE_BYTES", 200)
    monkeypatch.setattr(c3, "MAX_TOTAL_DIR_BYTES", 250)
    (tmp_path / "01.txt").write_text("SF1608923456789 " * 9, encoding="utf-8")  # 144 bytes (<= 200)
    (tmp_path / "02.txt").write_text("SF1608923456790 " * 9, encoding="utf-8")  # 144 bytes (sum 288 > 250)
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, str(tmp_path))
    assert str(exc.value) == "size"


@pytest.mark.parametrize("sync_fn,cid", [(c3.sf_express_sync, "sf-express"), (c3.cainiao_sync, "cainiao")])
def test_empty_scope_rejects_symlinked_default_dir_and_parent(sync_fn, cid, tmp_path, monkeypatch):
    # Case 1: default_dir itself is a symlink (valid target)
    real_target = tmp_path / "real_target"
    real_target.mkdir()
    imports_root = tmp_path / "Oddot-Imports"
    imports_root.mkdir()
    sym_default = imports_root / cid
    sym_default.symlink_to(real_target)
    monkeypatch.setattr(c3, "_default_import_dir", lambda _cid: sym_default)
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, "")
    assert str(exc.value) == "size"

    # Case 2: default_dir is a broken symlink
    broken = imports_root / f"{cid}-broken"
    broken.symlink_to(tmp_path / "nonexistent_target")
    monkeypatch.setattr(c3, "_default_import_dir", lambda _cid: broken)
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, "")
    assert str(exc.value) == "size"

    # Case 3: parent Oddot-Imports is a symlink
    sym_parent = tmp_path / "sym-imports"
    sym_parent.symlink_to(real_target)
    monkeypatch.setattr(c3, "_default_import_dir", lambda _cid: sym_parent / cid)
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, "")
    assert str(exc.value) == "size"

    # Case 4: default_dir contains ONLY a symlink file
    only_sym_dir = tmp_path / f"only-sym-{cid}"
    only_sym_dir.mkdir()
    real_file = tmp_path / "real.txt"
    real_file.write_text("SF1608923456789", encoding="utf-8")
    (only_sym_dir / "bad.txt").symlink_to(real_file)
    monkeypatch.setattr(c3, "_default_import_dir", lambda _cid: only_sym_dir)
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, "")
    assert str(exc.value) == "size"


# ---------------------------------------------------------------------------
# 4. Security guards: SSRF/URL rejection, symlinks, size cap, malformed inputs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://www.sf-express.com/chn/sc/waybill",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.100.100.200/latest/meta-data/",
        "http://127.0.0.1:8080/mcp",
        "file:///etc/passwd",
    ],
)
@pytest.mark.parametrize("sync_fn", [c3.sf_express_sync, c3.cainiao_sync])
def test_rejects_network_and_ssrf_urls(sync_fn, bad_url):
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, bad_url)
    assert str(exc.value) == "destination"


@pytest.mark.parametrize("sync_fn", [c3.sf_express_sync, c3.cainiao_sync])
def test_rejects_symlinks_and_skips_symlinks_in_dir(sync_fn, tmp_path):
    real_file = tmp_path / "real.txt"
    real_file.write_text("SF1608923456789 菜鸟驿站 取件码12-3-1048", encoding="utf-8")

    # Direct symlink file -> Failure("size")
    link_file = tmp_path / "link.txt"
    link_file.symlink_to(real_file)
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, str(link_file))
    assert str(exc.value) == "size"

    # Symlink directory -> Failure("size")
    real_dir = tmp_path / "real_dir"
    real_dir.mkdir()
    link_dir = tmp_path / "link_dir"
    link_dir.symlink_to(real_dir)
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, str(link_dir))
    assert str(exc.value) == "size"

    # Directory containing ONLY a symlink -> Failure("size")
    only_link_dir = tmp_path / "only_links"
    only_link_dir.mkdir()
    (only_link_dir / "bad.txt").symlink_to(real_file)
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, str(only_link_dir))
    assert str(exc.value) == "size"


@pytest.mark.parametrize("sync_fn", [c3.sf_express_sync, c3.cainiao_sync])
def test_rejects_oversized_file(sync_fn, tmp_path, monkeypatch):
    monkeypatch.setattr(c3, "MAX_LOCAL_FILE_BYTES", 128)
    big = tmp_path / "big.txt"
    big.write_text("SF1608923456789 " * 30, encoding="utf-8")
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, str(big))
    assert str(exc.value) == "size"


@pytest.mark.parametrize("sync_fn", [c3.sf_express_sync, c3.cainiao_sync])
def test_malformed_files_bad_ext_and_missing_scope(sync_fn, tmp_path):
    # Missing path -> Failure("scope")
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, str(tmp_path / "nonexistent.json"))
    assert str(exc.value) == "scope"

    # Unsupported extension -> Failure("format")
    bad_ext = tmp_path / "archive.pdf"
    bad_ext.write_bytes(b"%PDF-1.4")
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, str(bad_ext))
    assert str(exc.value) == "format"

    # Malformed JSON -> Failure("format")
    bad_json = tmp_path / "broken.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, str(bad_json))
    assert str(exc.value) == "format"

    # Empty valid JSON list -> Failure("empty")
    empty_json = tmp_path / "empty.json"
    empty_json.write_text("[]", encoding="utf-8")
    with pytest.raises(cs.Failure) as exc:
        sync_fn(cs, str(empty_json))
    assert str(exc.value) == "empty"


# ---------------------------------------------------------------------------
# 5. Guides, SVGs, Kit .command scripts & Samples
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cid", SERVICES)
@pytest.mark.parametrize(
    "lang,notice,step_hdr,priv_hdr",
    [
        (
            "zh-Hans",
            "来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。",
            "## 操作步骤",
            "## 隐私与安全",
        ),
        (
            "en",
            "Third-party connector. Verify the publisher and permissions to protect your privacy.",
            "## Setup steps",
            "## Privacy & security",
        ),
    ],
)
def test_guides_header_structure_privacy_and_no_secrets(cid, lang, notice, step_hdr, priv_hdr):
    gpath = GUIDES_ROOT / cid / f"{lang}-human.md"
    assert gpath.is_file(), f"Missing guide: {gpath}"
    text = gpath.read_text(encoding="utf-8")
    parts = text.split("\n\n", 2)
    assert len(parts) == 3
    title_line, scope_line, rest = parts
    assert title_line.startswith("# ")
    title = title_line[2:]
    assert 1 <= len(title) <= 60
    assert 1 <= len(scope_line) <= 90
    assert "\n" not in title and "\n" not in scope_line
    assert not any(ord(ch) < 32 for ch in title + scope_line)
    assert rest.startswith(notice)
    assert step_hdr in rest
    assert priv_hdr in rest
    assert f"../../GuideImages/{cid}/{lang}.svg" in rest
    for step_num in ("1. ", "2. ", "3. ", "4. "):
        assert step_num in rest
    assert LOCAL_CONNECTOR_SECRET_RE.search(text) is None
    assert "官方本地导入" not in text
    assert "Official Local Export" not in text
    if lang == "zh-Hans":
        assert "本地离线导入用户自备通知与运单" in text
    else:
        assert "Local offline import of user-provided waybills and notices" in text
    for bad in FORBIDDEN_EDITION_STRINGS:
        assert bad not in text


@pytest.mark.parametrize("cid", SERVICES)
@pytest.mark.parametrize("lang", ["zh-Hans", "en"])
def test_svgs_valid_xml_dimensions_and_3_steps(cid, lang):
    spath = IMAGES_ROOT / cid / f"{lang}.svg"
    assert spath.is_file(), f"Missing SVG: {spath}"
    raw = spath.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    assert root.tag.endswith("svg")
    assert root.attrib.get("width") == "940"
    assert root.attrib.get("height") in ("202", "206")
    assert root.attrib.get("viewBox") in ("0 0 940 202", "0 0 940 206")
    circles = [el for el in root.iter() if el.tag.endswith("circle")]
    assert len(circles) == 3
    for bad in FORBIDDEN_EDITION_STRINGS:
        assert bad not in raw


@pytest.mark.parametrize(
    "cid,script_name,sample_name",
    [
        ("sf-express", "一键导入顺丰运单与通知.command", "sample-sf-express.json"),
        ("cainiao", "一键导入菜鸟到件通知.command", "sample-cainiao.json"),
    ],
)
def test_kit_command_scripts_syntax_perms_and_samples(cid, script_name, sample_name, tmp_path):
    script = KITS_ROOT / cid / script_name
    assert script.is_file(), f"Missing .command script: {script}"
    mode = stat.S_IMODE(script.stat().st_mode)
    assert mode == 0o755, f"Expected 0755 on {script}, got {oct(mode)}"
    content = script.read_text(encoding="utf-8")
    assert content.startswith("#!/bin/bash\n")
    assert "set -euo pipefail" in content
    assert "pbpaste" in content
    assert 'IMPORTS_ROOT="$HOME/Documents/Oddot-Imports"' in content
    assert '[[ -L "$HOME/Documents/Oddot-Imports" || -L "$DEST_DIR" ]]' in content
    assert "MAX_CLIP_BYTES=" in content
    assert f'CONNECTOR_ID="{cid}"' in content
    assert LOCAL_CONNECTOR_SECRET_RE.search(content) is None
    for bad in FORBIDDEN_EDITION_STRINGS:
        assert bad not in content

    proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
    assert proc.returncode == 0, f"bash -n failed for {script}: {proc.stderr}"

    help_proc = subprocess.run([str(script), "--help"], capture_output=True, text=True)
    assert help_proc.returncode == 0

    # Behavioral check 1: rejects symlinked Oddot-Imports root BEFORE mkdir/chmod
    fake_home = tmp_path / f"home_{cid}"
    (fake_home / "Documents").mkdir(parents=True)
    outside = tmp_path / f"outside_{cid}"
    outside.mkdir()
    (fake_home / "Documents" / "Oddot-Imports").symlink_to(outside)
    env = dict(os.environ, HOME=str(fake_home))
    sym_run = subprocess.run(
        [str(script), str(KITS_ROOT / cid / sample_name)],
        input="\n",
        capture_output=True,
        text=True,
        env=env,
    )
    assert sym_run.returncode != 0
    assert not (outside / cid).exists()

    # Behavioral check 2: Terminal drag-and-drop unescaping + no silent overwrite on basename collision
    clean_home = tmp_path / f"clean_home_{cid}"
    (clean_home / "Documents").mkdir(parents=True)
    src_dir_a = tmp_path / f"dir a (1) [{cid}]"
    src_dir_b = tmp_path / f"dir b (2) [{cid}]"
    src_dir_a.mkdir()
    src_dir_b.mkdir()
    f_a = src_dir_a / "notes.txt"
    f_b = src_dir_b / "notes.txt"
    f_a.write_text("SF1608923456789 first\n", encoding="utf-8")
    f_b.write_text("SF1608923456790 second\n", encoding="utf-8")

    escaped_a = (
        str(f_a)
        .replace(" ", r"\ ")
        .replace("(", r"\(")
        .replace(")", r"\)")
        .replace("[", r"\[")
        .replace("]", r"\]")
    )
    clean_env = dict(os.environ, HOME=str(clean_home))
    r1 = subprocess.run([str(script), escaped_a], input="\n", capture_output=True, text=True, env=clean_env)
    assert r1.returncode == 0, r1.stderr + r1.stdout
    r2 = subprocess.run([str(script), str(f_b)], input="\n", capture_output=True, text=True, env=clean_env)
    assert r2.returncode == 0, r2.stderr + r2.stdout

    dest_dir = clean_home / "Documents" / "Oddot-Imports" / cid
    imported_files = sorted(p.name for p in dest_dir.iterdir() if p.is_file())
    assert len(imported_files) == 2, f"Expected 2 non-overwritten files, got {imported_files}"
    contents = {p.read_text(encoding="utf-8") for p in dest_dir.iterdir() if p.is_file()}
    assert "SF1608923456789 first\n" in contents
    assert "SF1608923456790 second\n" in contents

    sample = KITS_ROOT / cid / sample_name
    assert sample.is_file(), f"Missing sample file: {sample}"
    sample_text = sample.read_text(encoding="utf-8")
    json.loads(sample_text)
    assert LOCAL_CONNECTOR_SECRET_RE.search(sample_text) is None
    for bad in FORBIDDEN_EDITION_STRINGS:
        assert bad not in sample_text


def test_adapter_source_has_no_forbidden_words_or_secrets():
    src = C3_PATH.read_text(encoding="utf-8")
    assert LOCAL_CONNECTOR_SECRET_RE.search(src) is None
    for bad in FORBIDDEN_EDITION_STRINGS:
        assert bad not in src
