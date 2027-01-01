"""ファームウェアを書き込み、書いたものを取っておく。うまくいかなければ前の版に戻せる。

    python flash.py new.uf2    書き込む
    python flash.py back       1つ前の版に戻す
    python flash.py list       書いたことのある版を出す
"""
import ctypes
import datetime
import hashlib
import string
import struct
import sys
import time
from pathlib import Path

from serial.tools import list_ports

STORE = Path.home() / ".trackball6" / "firmware"
BOARD = "XIAO nRF52840"
NRF52840 = 0xADA52840  # UF2 に書かれる、対象のマイコンの番号
VID, PID = 0x1D50, 0x615E


def check(data):
    """別のマイコン用や、途中で切れたファイルを、書く前に止める"""
    if not data or len(data) % 512:
        raise ValueError("UF2 の大きさが正しくありません")
    blocks = len(data) // 512
    for i in range(blocks):
        first, second, flags, _, _, number, count, family = struct.unpack_from("<8I", data, i * 512)
        if (first, second) != (0x0A324655, 0x9E5D5157) or number != i or count != blocks:
            raise ValueError("UF2 の中身が壊れています")
        if not flags & 0x2000 or family != NRF52840:
            raise ValueError("このマイコン用のファイルではありません")


def history(store=STORE):
    return sorted(store.glob("*.uf2"))


def keep(data, name, store=STORE, now=None):
    store.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.datetime.now()).strftime("%Y%m%d-%H%M%S")
    path = store / f"{stamp}_{hashlib.sha256(data).hexdigest()[:8]}_{name}.uf2"
    path.write_bytes(data)
    return path


def previous(store=STORE):
    """いちばん新しく書いたものと中身が違う、直前の版"""
    written = history(store)
    for path in reversed(written[:-1]):
        if path.read_bytes() != written[-1].read_bytes():
            return path
    raise ValueError("戻せる版がありません")


def board_drive():
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    for i, letter in enumerate(string.ascii_uppercase):
        if mask >> i & 1:
            try:
                if BOARD in Path(f"{letter}:/INFO_UF2.TXT").read_text(errors="ignore"):
                    return Path(f"{letter}:/")
            except OSError:
                pass
    return None


def wait(find, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = find()
        if found:
            return found
        time.sleep(0.5)
    return None


def connected():
    return any((p.vid, p.pid) == (VID, PID) for p in list_ports.comports())


def write(data):
    print("「スクロール」→「戻る」→「左クリック」の順に、離さずに押してください。5分待ちます。")
    drive = wait(board_drive, 300)
    if not drive:
        raise ValueError("書き込みモードになりませんでした。元のままです")
    print("書き込んでいます。USB を抜かないでください。")
    try:
        (drive / "new.uf2").write_bytes(data)
    except OSError:
        pass  # 書き終わるとドライブが先に消える。成否は、戻ってきたかで見る
    if not wait(lambda: not board_drive(), 30) or not wait(connected, 30):
        raise ValueError("トラックボールが戻りません。USB を一度抜いて差し直してください")


def main(args):
    if args == ["list"]:
        print("\n".join(p.name for p in history()) or "まだありません")
        return
    if len(args) != 1:
        sys.exit(__doc__)
    source = previous() if args == ["back"] else Path(args[0])
    data = source.read_bytes()
    check(data)
    write(data)
    name = source.stem.split("_", 2)[-1] if source.parent == STORE else source.stem
    print(f"書き込みました：{keep(data, name).name}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main(sys.argv[1:])
    except (ValueError, OSError) as e:
        sys.exit(f"書き込めませんでした：{e}")
