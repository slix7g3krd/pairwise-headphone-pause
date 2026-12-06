import pytest
import mobile.headset as mod

CASES = [
    ("hsp_unplug_pause", (1,)),
    ("hsp_replug_progress", (1,)),
    ("hsp_device_identity", (1,)),
    ("hsp_call_resume", (1,)),
    ("hsp_remote_state", (1,)),
    ("hsp_audio_focus", (1,)),
    ("load_headset", (1,)),
    ("build_headset", (1,)),
    ("render_headset", (1,)),
    ("validate_headset", (1,)),
    ("metrics_headset", (1,)),
    ("audit_headset", (1,)),
    ("fallback_headset", (1,)),
    ("determinism_headset", (1,)),
    ("replay_headset", (1,)),
]

@pytest.mark.parametrize("fn_name,args", CASES)
def test_contract(fn_name, args):
    fn = getattr(mod, fn_name)
    assert fn(*args) is not None
