"""확장 패키지: manifest 도구 목록 = 실제 서버 도구, 번들에 허용 목록 밖 파일(workspace·.venv 등) 없음."""

import importlib.util
import json
import zipfile

import anyio

from pseudonymizer.config import PROJECT_ROOT
from pseudonymizer.mcp_server import build

spec = importlib.util.spec_from_file_location("build_mcpb", PROJECT_ROOT / "scripts" / "build_mcpb.py")
bm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bm)


def test_manifest_tools_match_server():
    m = json.loads((PROJECT_ROOT / "manifest.json").read_text(encoding="utf-8"))
    tools = anyio.run(build().list_tools)
    assert {t["name"] for t in m["tools"]} == {t.name for t in tools}
    env = m["server"]["mcp_config"]["env"]
    assert env["PSEUDO_WORKSPACE"] == "${user_config.workspace_dir}"  # 작업 폴더는 반드시 바깥에서 받는다
    assert m["user_config"]["workspace_dir"]["required"] is True
    assert m["version"] == __import__("pseudonymizer").__version__


def test_stage_allowlist(tmp_path, monkeypatch):
    monkeypatch.setattr(bm, "STAGE", tmp_path / "stage")
    s = bm.stage()
    z = tmp_path / "x.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for f in s.rglob("*"):
            if f.is_file():
                zf.write(f, f.relative_to(s).as_posix())
    assert bm.check_zip(z) == []
    names = zipfile.ZipFile(z).namelist()
    assert "manifest.json" in names and "uv.lock" in names
    assert not [n for n in names if n.startswith(("workspace", ".venv", "tests", "reference")) or "__pycache__" in n]


def test_is_bundle_only_inside_claude_extensions(tmp_path):
    """GitHub ZIP으로 받은 소스(.git 없음)는 번들이 아니다. Desktop 확장 폴더 안일 때만 번들."""
    from pseudonymizer import config as cfgmod

    src = tmp_path / "pseudonymizer-mcp-main"
    src.mkdir()
    (src / "manifest.json").write_text("{}", encoding="utf-8")
    assert not cfgmod._in_extensions_dir(src)
    ext = tmp_path / "Claude Extensions" / "local.mcpb.pseudonymizer-contributors.pseudonymizer"
    ext.mkdir(parents=True)
    (ext / "manifest.json").write_text("{}", encoding="utf-8")
    assert cfgmod._in_extensions_dir(ext)
