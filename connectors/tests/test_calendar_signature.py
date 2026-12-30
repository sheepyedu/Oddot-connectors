"""Calendar and foreground share the same signed reader. Never run a real app."""

import plistlib
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from oddot_connectors.oddot import service

FLOW = "local.oddot.desktop"


def chunk(name, data):
    return struct.pack(">4sI", name, 8 + len(data)) + data


def test_compare_by_image_chunk_not_order_or_info():
    a = chunk(b"ic07", b"small")
    b = chunk(b"ic08", b"large")
    info = chunk(b"info", b"index")
    original = service._icons(chunk(b"icns", a + b + info))
    assert original == service._icons(chunk(b"icns", b + a))
    assert original != service._icons(chunk(b"icns", a))
    for invalid in (a + a, info, b"ic07\0\0\0\0", a[:-1]):
        with pytest.raises(ValueError):
            service._icons(chunk(b"icns", invalid))


def test_ordinary_app_requires_one_strict_verification(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        service.subprocess,
        "run",
        lambda args, **kw: calls.append((args, kw)),
    )
    service.verify(tmp_path)
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == [
        "/usr/bin/codesign",
        "--verify",
        "--strict",
        "-R",
        f'=identifier "{service.BUNDLE}"',
        tmp_path,
    ]
    assert kwargs["check"] and kwargs["capture_output"]


@pytest.fixture(scope="module")
def signed(tmp_path_factory):
    if sys.platform != "darwin" or not shutil.which("xcrun"):
        pytest.skip("macOS signing and Finder integration")
    tmp = tmp_path_factory.mktemp("calendar-icon")
    app = tmp / "Test Reader.app"
    contents = app / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    shutil.copy("/usr/bin/true", contents / "MacOS/Oddot")
    (contents / "Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleIdentifier": FLOW,
                "CFBundleExecutable": "Oddot",
                "CFBundlePackageType": "APPL",
            }
        )
    )
    resources = contents / "Resources"
    styles = Path(__file__).resolve().parents[2] / "macOS/Resources/Styles"
    shutil.copytree(styles, resources / "Styles")
    (resources / "test.dat").write_bytes(b"sample")
    subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", app], check=True)
    service._signed(app)
    # Exercise the actual NSWorkspace icon writer using only the disposable fixture.
    source = tmp / "Icon.swift"
    source.write_text(
        """import AppKit
let app = URL(fileURLWithPath: CommandLine.arguments[1])
let icon = NSImage(contentsOf: app.appendingPathComponent("Contents/Resources/Styles/Flow/Oddot.icns"))!
precondition(NSWorkspace.shared.setIcon(icon, forFile: app.path, options: []))
"""
    )
    subprocess.run(["/usr/bin/xcrun", "swift", source, app], check=True)
    with pytest.raises(subprocess.CalledProcessError):
        service._signed(app)
    return app


@pytest.fixture
def styled(tmp_path, signed, monkeypatch):
    app = tmp_path / "Reader.app"
    subprocess.run(["/bin/cp", "-cRp", signed, app], check=True)
    monkeypatch.setattr(service, "BUNDLE", FLOW)
    return app


def test_finder_icon_does_not_break_calendar_or_modify_app(styled, monkeypatch):
    before = service._bundle_stamp(styled)
    service.verify(styled)
    assert before == service._bundle_stamp(styled)
    service._managed_icon(styled)
    monkeypatch.setattr(service, "BUNDLE", FLOW + ".deepseek")
    with pytest.raises(
        service.ReaderSignatureError, match="^reader_signature_invalid$"
    ):
        service.verify(styled)


@pytest.mark.parametrize(
    "case", ["extra", "foreign", "symlink", "sideband", "tampered", "race"]
)
def test_custom_icon_never_masks_unrelated_failures(styled, case, monkeypatch):
    icon = styled / "Icon\r"
    resource = styled / "Contents/Resources/test.dat"
    if case == "extra":
        (styled / "unknown").touch()
    elif case == "foreign":
        fork = icon / "..namedfork/rsrc"
        data = bytearray(fork.read_bytes())
        i = data.index(b"icns") + 20
        data[i] ^= 1
        fork.write_bytes(data)
    elif case == "symlink":
        moved = icon.rename(styled.parent / "link-target")
        icon.symlink_to(moved)
    elif case == "sideband":
        (resource / "..namedfork/rsrc").write_bytes(b"unexpected")
    elif case == "tampered":
        resource.write_bytes(b"changed")
    elif case == "race":
        signed = service._signed

        def replace_during_check(app, *args):
            signed(app, *args)
            if app != styled.resolve():
                executable = styled / "Contents/MacOS/Oddot"
                executable.rename(styled.parent / "old")
                executable.write_bytes(b"changed")

        monkeypatch.setattr(service, "_signed", replace_during_check)
    with pytest.raises(
        service.ReaderSignatureError, match="^reader_signature_invalid$"
    ):
        service.verify(styled)
