"""headset 模块六个修复纲领的深度行为测试。

仓库自带的 ``test_headset.py`` 只是 15 个入口的契约冒烟（``fn(1) is not None``）；
本文件按工单五条故障现象驱动真实引擎，校验：

1. 拔出即暂停、音频流停止、扬声器不外放；
2. 插回命中同一稳定设备并按 120s 原进度续播；
3. 蓝牙重连按 MAC 唯一标识识别为同一设备、音量 0.62 保留；
4. 来电独占焦点中断后按 240s 恢复，不从头开始；
5. 线控命令驱动真实状态，UI 投影与音频输出永不分叉、重复命令去重；
6. 焦点管理器统一仲裁 duck/独占/永久丢失/归还。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import mobile.headset as mod

REPO = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# 0. 入口契约与容错
# ---------------------------------------------------------------------------

def test_all_15_entries_return_ok_json_envelope():
    for name in mod.ENTRY_NAMES:
        result = getattr(mod, name)(1)
        assert isinstance(result, dict), name
        assert result.get("ok") is True, (name, result.get("error"))
        json.dumps(result, ensure_ascii=False, default=str)


@pytest.mark.parametrize("junk", [(), (None,), ("garbage",), (object(),),
                                  ([1, 2],), ({"x": object()},)])
def test_entries_tolerate_junk_args(junk):
    for name in mod.ENTRY_NAMES:
        result = getattr(mod, name)(*junk)
        assert isinstance(result, dict)


def test_run_all_scenarios_52_checks_all_met():
    report = mod.run_all_scenarios()
    assert report["check_count"] == 52
    assert report["passed_count"] == 52
    assert report["all_checks_met"] is True
    assert report["all_fixes_verified"] is True
    assert set(report["scenarios"]) == set(mod.FIX_BY_KEY)


# ---------------------------------------------------------------------------
# 1. 拔出按暂停播放
# ---------------------------------------------------------------------------

def test_hsp_unplug_pause_envelope_all_checks_pass():
    result = mod.hsp_unplug_pause(1)
    assert result["ok"] is True
    assert all(c["ok"] for c in result["checks"])
    ev = result["evidence"]
    assert ev["unplug_result"]["paused"] is True
    assert ev["unplug_result"]["speaker_output_active"] is False
    assert ev["speaker_leak_count_fixed"] == 0


def test_unplug_engine_pauses_and_stops_stream():
    _, registry, focus, p = mod.make_world({**mod.default_config(), "initial_position": 0.0})
    p.acquire_focus()
    p.play()
    p.advance(120.0)
    out = p.on_jack_unplug(mod._wired_raw())
    assert out["paused"] is True
    assert p.state == "paused" and p.pause_reason == "headset_unplug"
    assert p.position == 120.0
    assert p.advance(5.0)["position"] == 120.0  # 暂停中时钟冻结
    assert p.audio_output_active is False
    assert p.render_view()["output_active"] is False
    assert p.render_view()["icon"] == "play"
    assert p.stream_events[-1]["type"] == "audio_stream_stop"
    # 旧实现对照：外放泄漏确实存在
    legacy = mod.legacy_unplug_speaker_leak()
    assert legacy["speaker_output_active"] is True
    assert legacy["position_after_advance_10"] == 130.0


# ---------------------------------------------------------------------------
# 2. 插回按原进度
# ---------------------------------------------------------------------------

def test_hsp_replug_progress_envelope_all_checks_pass():
    result = mod.hsp_replug_progress(1)
    assert result["ok"] is True
    assert all(c["ok"] for c in result["checks"])
    assert result["evidence"]["position_error_seconds"] == 0.0


def test_replug_resumes_at_exact_frozen_position():
    _, registry, focus, p = mod.make_world({**mod.default_config(), "initial_position": 0.0})
    p.acquire_focus()
    p.play()
    p.advance(120.0)
    p.on_jack_unplug(mod._wired_raw())
    replug = p.on_jack_replug(mod._wired_raw())
    assert replug["device_id"] == mod.CANONICAL_WIRED_ID
    assert replug["identity_is_new"] is False
    assert replug["connection_count"] == 2
    assert replug["resumed"] is True
    assert replug["position"] == 120.0
    assert replug["position_error_seconds"] < 1e-9
    assert p.state == "playing"
    assert p.advance(3.0)["position"] == 123.0
    assert not [e for e in p.events if e["type"] == "restart_from_zero_at_end"]


def test_manual_pause_before_unplug_is_not_overridden_by_replug():
    _, _, _, p = mod.make_world({**mod.default_config(), "initial_position": 0.0})
    p.acquire_focus()
    p.play()
    p.advance(50.0)
    p.pause(reason="user")
    p.on_jack_unplug(mod._wired_raw())
    replug = p.on_jack_replug(mod._wired_raw())
    assert replug["resumed"] is False
    assert p.state == "paused" and p.position == 50.0
    assert p.play()["started"] is True
    assert p.advance(1.0)["position"] == 51.0


# ---------------------------------------------------------------------------
# 3. 设备按唯一标识
# ---------------------------------------------------------------------------

def test_hsp_device_identity_envelope_all_checks_pass():
    result = mod.hsp_device_identity(1)
    assert result["ok"] is True
    assert all(c["ok"] for c in result["checks"])
    assert result["evidence"]["volume_reset_count_fixed"] == 0


def test_bt_reconnect_same_mac_same_device_volume_kept():
    reg = mod.DeviceIdentityRegistry(mod.default_config())
    first = reg.connect({"kind": "bluetooth_headset", "name": mod.CANONICAL_BT_NAME,
                         "mac": mod.CANONICAL_BT_MAC,
                         "platform_id": mod.CANONICAL_BT_PLATFORM_ID_FIRST})
    reg.set_volume(mod.CANONICAL_BT_ID, mod.CANONICAL_BT_VOLUME)
    reg.disconnect({"kind": "bluetooth_headset", "mac": mod.CANONICAL_BT_MAC})
    second = reg.connect({"kind": "bluetooth_headset", "name": mod.CANONICAL_BT_NAME,
                          "mac": mod.CANONICAL_BT_MAC,
                          "platform_id": mod.CANONICAL_BT_PLATFORM_ID_RECONNECT})
    assert first["device_id"] == mod.CANONICAL_BT_ID
    assert second["device_id"] == mod.CANONICAL_BT_ID
    assert second["is_new"] is False and second["connection_count"] == 2
    assert reg.get(mod.CANONICAL_BT_ID).volume == 0.62
    assert len(reg.list_devices("bluetooth_headset")) == 1
    # 换 MAC 才是新设备
    new = reg.connect({"kind": "bluetooth_headset", "name": "Pixel",
                       "mac": mod.CANONICAL_NEW_BT_MAC})
    assert new["device_id"] == mod.CANONICAL_NEW_BT_ID and new["is_new"] is True
    # 旧实现对照：重连即新设备且音量最大
    legacy = mod.legacy_bt_reconnect()
    assert legacy["same_identity"] is False
    assert legacy["volume_reset_to_max"] is True
    assert legacy["volume_after_reconnect"] == 1.0


# ---------------------------------------------------------------------------
# 4. 来电按中断恢复
# ---------------------------------------------------------------------------

def test_hsp_call_resume_envelope_all_checks_pass():
    result = mod.hsp_call_resume(1)
    assert result["ok"] is True
    assert all(c["ok"] for c in result["checks"])
    assert result["evidence"]["position_error_seconds"] == 0.0


def test_call_interruption_pauses_at_240_and_resumes_there():
    _, _, focus, p = mod.make_world({**mod.default_config(), "initial_position": 0.0})
    p.acquire_focus()
    p.play()
    p.advance(240.0)
    start = p.on_call_start({"call_id": "c1"})
    assert start["state"] == "paused" and start["pause_reason"] == "call"
    assert p.focus_state == mod.LOSS_TRANSIENT_EXCLUSIVE
    assert focus.dominant() == "telephony"
    assert p.advance(47.0)["position"] == 240.0  # 通话时长不推进进度
    end = p.on_call_end({"call_id": "c1"})
    assert end["resumed"] is True and end["position"] == 240.0
    assert end["position_error_seconds"] < 1e-9
    assert p.state == "playing"
    assert p.advance(10.0)["position"] == 250.0
    assert mod.legacy_call_restart()["restarted_from_beginning"] is True


# ---------------------------------------------------------------------------
# 5. 线控按真实状态
# ---------------------------------------------------------------------------

def test_hsp_remote_state_envelope_all_checks_pass():
    result = mod.hsp_remote_state(1)
    assert result["ok"] is True
    assert all(c["ok"] for c in result["checks"])
    assert result["evidence"]["ui_audio_desync_count_fixed"] == 0


def test_remote_pause_commands_engine_and_ui_stays_truthful():
    _, _, _, p = mod.make_world({**mod.default_config(), "initial_position": 0.0})
    p.acquire_focus()
    p.play()
    p.advance(300.0)
    cmd = p.handle_media_button({"key": "pause", "event_id": "e1"})
    assert cmd["applied"] is True and cmd["desync"] is False
    assert cmd["state_after"] == "paused"
    assert cmd["ui"]["playing"] is False and cmd["ui"]["icon"] == "play"
    assert cmd["audio_output_active"] is False
    assert p.stream_events[-1]["type"] == "audio_stream_stop"
    # 重复事件去重
    dup = p.handle_media_button({"key": "pause", "event_id": "e1"})
    assert dup["duplicate"] is True and len(p.command_log) == 1
    # toggle 按真实状态恢复到 300
    toggle = p.handle_media_button({"key": "play_pause", "event_id": "e2"})
    assert toggle["action"] == "play" and toggle["desync"] is False
    assert p.render_view()["position"] == 300.0
    assert mod.legacy_remote_ui_desync()["desync"] is True


# ---------------------------------------------------------------------------
# 6. 音频按焦点管理
# ---------------------------------------------------------------------------

def test_hsp_audio_focus_envelope_all_checks_pass():
    result = mod.hsp_audio_focus(1)
    assert result["ok"] is True
    assert all(c["ok"] for c in result["checks"])


def test_focus_duck_exclusive_and_permanent_paths():
    _, _, focus, p = mod.make_world({**mod.default_config(), "initial_position": 0.0})
    p.acquire_focus()
    p.play()
    p.advance(60.0)
    focus.request("notification", mod.FOCUS_GAIN_TRANSIENT_MAY_DUCK)
    assert p.ducked is True
    assert p.effective_volume == pytest.approx(0.7 * 0.2, abs=1e-9)
    assert p.state == "playing" and p.audio_output_active is True
    p.advance(10.0)  # 60 -> 70
    focus.abandon("notification")
    assert p.ducked is False and p.effective_volume == 0.7
    # 独占来电：70 -> 240
    p.advance(170.0)
    p.on_call_start({"call_id": "c"})
    assert p.state == "paused" and p.pause_reason == "call"
    assert p.position == 240.0
    p.on_call_end({"call_id": "c"})
    assert p.state == "playing" and p.position == 240.0
    p.advance(180.0)  # 240 -> 420
    focus.request("music-app", mod.FOCUS_GAIN)
    assert p.focus_state == mod.LOSS_PERMANENT
    assert p.state == "paused" and p.playback_intent is False
    focus.abandon("music-app")
    assert p.state == "paused" and p.position == 420.0
    assert p.play()["started"] is True
    assert p.advance(8.0)["position"] == 428.0


# ---------------------------------------------------------------------------
# 7. 生命周期入口与脚本回放
# ---------------------------------------------------------------------------

def test_render_has_10_consistent_frames_with_key_flags():
    r = mod.render_headset(1)
    assert r["frame_count"] == 10
    assert r["all_frames_ui_projection_consistent"] is True
    assert r["unplug_frame_paused_and_silent"] is True
    assert r["replug_frame_same_position_playing"] is True
    assert r["bt_reconnect_frame_same_identity_volume"] is True
    assert r["call_pause_frame_at_240"] is True
    assert r["call_resume_frame_at_240"] is True
    assert r["remote_pause_frame_ui_matches_audio"] is True
    assert r["focus_permanent_frame_paused"] is True


def test_audit_six_groups_and_hash():
    a = mod.audit_headset(1)
    assert a["ok"] is True and a["all_fixes_verified"] is True
    assert a["all_stages_ran"] is True and a["missing_event_types"] == []
    assert len(a["fix_groups"]) == 6
    assert all(g["status"] == "pass" for g in a["fix_groups"])
    assert len(a["audit_hash"]) >= 16


def test_determinism_three_runs_identical():
    d = mod.determinism_headset(1)
    assert d["deterministic"] is True and len(set(d["hashes"])) == 1


def test_fallback_all_safe():
    f = mod.fallback_headset(1)
    assert f["all_safe"] is True and f["all_errors_structured"] is True


def test_validate_rejects_bad_configs():
    v = mod.validate_headset(1)
    assert v["valid_config"] is True
    assert v["bad_config_rejected"] is True
    assert v["runtime_fallback_all_ok"] is True
    assert v["all_semantics_valid"] is True


def test_golden_event_script_lands_at_133():
    g = mod.replay_event_script(mod.CANONICAL_EVENT_SCRIPT)
    assert g["ok"] is True
    assert g["event_count"] == len(mod.CANONICAL_EVENT_SCRIPT) == 14
    assert g["final_position"] == 133.0
    assert g["final_state"] == "playing"
    assert all(g["invariants"].values())


def test_custom_event_script_interpreter():
    custom = [
        {"type": "acquire_focus"},
        {"type": "play"},
        {"type": "advance", "seconds": 100},
        {"type": "jack_unplug"},
        {"type": "jack_replug"},
        {"type": "advance", "seconds": 7},
    ]
    r = mod.replay_event_script(custom)
    assert r["ok"] is True and r["event_count"] == 6
    assert r["final_position"] == 107.0
    assert r["invariants"]["ui_matches_engine"] is True


def test_cli_check_subprocess_passes():
    proc = subprocess.run([sys.executable, str(REPO / "mobile" / "headset.py"), "check"],
                           cwd=str(REPO), capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-500:]
    payload = json.loads(proc.stdout)
    assert payload["all_entries_ok"] is True
    assert payload["all_checks_met"] is True
    assert payload["golden_ok"] is True
