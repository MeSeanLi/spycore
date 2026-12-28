"""截图 + 按图找点：自己截图、自己切模板、再在同一张图里找回来。

跑法::

    python examples/08_capture_template.py

只截屏幕左上角 120×120（不会打扰任何窗口），把这一小块当模板，再在原图里找它，
命中位置应当正好是这块的左上角、分数 1.0 —— 这是模板匹配最干净的**自校验**：
不用预先准备素材，也不依赖屏幕上有什么内容。

写盘的 BMP 落在 `%TEMP%` 下，跑完自己删掉。
"""
import os
import tempfile

from spycore.uiapp import capture

rect = (0, 0, 120, 120)
shot = capture.grab(rect=rect)
print(f'抓图 {shot.width}×{shot.height} @ ({shot.left},{shot.top})')

template = capture.Template(shot.width, shot.height, bytes(shot.bgra))
matches = capture.find_image(template, shot=shot)
if not matches:
    raise SystemExit('自匹配居然没命中，模板匹配有问题')
best = matches[0]
print(f'自匹配命中 ({best.left},{best.top}) 分数 {best.score:.4f}')

path = os.path.join(tempfile.gettempdir(), 'spycore_example_08.bmp')
written = capture.save_bmp(shot, path)
print(f'写 BMP: {written} 字节 -> {path}')
os.remove(path)

expect = (0, 0)
if (best.left, best.top) != expect or best.score < 0.999:
    raise SystemExit(f'自匹配结果不对：期望 {expect} / 1.0，实得 ({best.left},{best.top}) / {best.score:.4f}')

print('OK')
