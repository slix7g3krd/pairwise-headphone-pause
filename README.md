# pairwise-headphone-pause

## 领域

应用开发

## 主题

耳机插拔与播放暂停

## 说明

拔出按暂停、插回按进度、设备按标识。

## 目录

- `mobile/__init__.py`
- `mobile/headset.py`：15 个待实现函数，当前全部抛出 `NotImplementedError`
- `tests/test_headset.py`：15 个参数化用例
- `conftest.py`：把仓库根目录加入 `sys.path`

## 运行

```bash
python -m pytest -q
```

初始状态：15 个用例全部失败。
