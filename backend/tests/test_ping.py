"""IP ping command construction and output parsing tests."""

from engine.executors.ping import build_ping_command, parse_rtts


def test_parse_english_rtts():
    output = (
        "Reply from 127.0.0.1: bytes=32 time=1ms TTL=128\n"
        "Reply from 127.0.0.1: bytes=32 time<1ms TTL=128\n"
    )
    assert parse_rtts(output) == [1.0, 1.0]


def test_parse_chinese_rtts():
    output = (
        "来自 127.0.0.1 的回复: 字节=32 时间=2ms TTL=128\n"
        "来自 127.0.0.1 的回复: 字节=32 时间<1ms TTL=128\n"
    )
    assert parse_rtts(output) == [2.0, 1.0]


def test_build_command_windows():
    command = build_ping_command("example.test", 3, 56, 2, system="Windows")
    assert command[:5] == ["ping", "-n", "3", "-w", "2000"]
    assert command[-1] == "example.test"


def test_build_command_linux():
    command = build_ping_command("example.test", 3, 56, 2, system="Linux")
    assert command[:5] == ["ping", "-c", "3", "-W", "2"]
    assert command[-1] == "example.test"
