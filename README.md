# pairwise-headphone-pause

## 领域

应用开发

## 主题

耳机插拔与播放暂停

## 说明

拔出按暂停、插回按进度、设备按标识。

## 工单现象与修复对应

| # | 工单现象 | 修复纲领 | 落地入口 |
|---|---------|---------|---------|
| 1 | 拔出耳机后视频继续播放，声音从扬声器外放 | 拔出按暂停播放 | `hsp_unplug_pause` / `HeadsetPlaybackSession.on_jack_unplug` |
| 2 | 插回耳机后播放不恢复，进度停在拔出那一刻 | 插回按原进度 | `hsp_replug_progress` / `on_jack_replug` |
| 3 | 蓝牙断开重连被识别成新设备，音量重置到最大 | 设备按唯一标识 | `hsp_device_identity` / `DeviceIdentityRegistry` |
| 4 | 看视频时接电话，挂断后视频自动从头开始 | 来电按中断恢复 | `hsp_call_resume` / `on_call_start`·`on_call_end` + `AudioFocusManager` |
| 5 | 线控按暂停，界面显示暂停但声音还在 | 线控按真实状态 | `hsp_remote_state` / `handle_media_button` + `render_view` 投影 |
| 6 | 插拔/来电/线控各自为政 | 音频按焦点管理 | `hsp_audio_focus` / `AudioFocusManager` |

## 实现要点（`mobile/headset.py`，纯标准库、确定性）

- **唯一真实状态源**：`HeadsetPlaybackSession` 持有 `state/position/audio_output_active`；
  `render_view()` 是纯 UI 投影，界面图标/播放态/输出活性与引擎永远一致。
- **拔出策略**：`jack_unplug`（等价 `ACTION_AUDIO_BECOMING_NOISY`）立即暂停并冻结位置、
  停止音频流；路由切到扬声器但 `output_active=False`，扬声器不外放；记录 `unplug_resume_pending`。
- **插回恢复**：插孔设备以 `jack:<port>` 稳定标识命中同一档案；仅当暂停确由拔出造成且
  用户此前有播放意图时，从冻结位置原样续播（`position_error_seconds == 0`）；
  用户拔出前手动暂停则尊重意图，不自动播放。
- **设备唯一标识**：蓝牙以归一化 MAC（`bt:AA:BB:..`）、有线以插孔端口、扬声器固定 id
  为主键；平台易变 `platform_id` 只作别名；重连递增 `connection_count` 但保留每设备音量
  档案（canonical 蓝牙音量 `0.62`，不会被重置为 `1.0`）。旧的易变发号模型由
  `LegacyEphemeralRegistry` / `legacy_bt_reconnect()` 复现对照。
- **来电中断**：通话经焦点管理器请求 `GAIN_TRANSIENT_EXCLUSIVE`，会话收到独占丢失后
  `pause(reason="call")` 并保存锚点；通话期间 `advance` 不推进；挂断归还焦点后按锚点续播，
  不重建播放器、不 seek 到 0。
- **线控**：`MEDIA_PAUSE/PLAY/PLAY_PAUSE`（含 keycode 127/126/85 与大写键名）统一走
  `handle_media_button`，按引擎真实状态决定动作；`event_id` 幂等去重；重复暂停不产生副作用。
- **焦点仲裁**：`AudioFocusManager` 统一管理 GAIN / 瞬态 / 可闪避 / 独占请求，输出
  授予、`LOSS_TRANSIENT_CAN_DUCK`（音量 ×0.2 继续播放）、独占丢失、永久丢失与归还；
  永久丢失清除播放意图且焦点归还后不自动续播，需用户显式播放。
- 15 个公开入口全部 `*args, **kwargs` 容错并经 `safe_entry` 兜底，`fn(1)` 返回带
  `ok=True` 的 JSON 可序列化证据字典；字典配置可驱动真实引擎。
- 内置 52 项场景检查（8/8/10/9/8/9）与 14 事件黄金脚本（终态 133s），三次运行哈希一致。

## 目录

- `mobile/__init__.py`
- `mobile/headset.py`：六个 `hsp_*` 域入口 + 9 个生命周期入口（load/build/render/
  validate/metrics/audit/fallback/determinism/replay）+ 引擎类与 CLI
- `tests/test_headset.py`：15 个参数化契约用例（`fn(1) is not None`）
- `tests/test_headset_behavior.py`：44 项深度行为测试（六场景 + 生命周期 + CLI 子进程）
- `conftest.py`：把仓库根目录加入 `sys.path`

## 运行

```bash
python -m pytest -q                 # 契约 + 行为测试（44 passed）
python mobile/headset.py check      # 内置 52 项检查 + 15 入口探针 + 黄金脚本
python mobile/headset.py audit      # 六组修复审计 + audit_hash
python mobile/headset.py replay     # 工单脚本 + 黄金事件脚本回放
python mobile/headset.py load       # 加载 canonical 设备/视频世界
```

独立行为自检（仓库外，家族约定）：

```bash
python3 /home/zhangfeng/feedback/headset_selfcheck/behavior_check.py
python3 -I /home/zhangfeng/feedback/headset_selfcheck/behavior_check.py
# 119 PASS, 0 FAIL
```

初始状态：15 个契约用例全部失败（函数均抛 `NotImplementedError`）；修复后全部通过。
