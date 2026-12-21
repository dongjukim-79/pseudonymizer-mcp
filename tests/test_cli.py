import json

from pseudonymizer.cli import main

from conftest import fid


def test_cli_flow(svc, data, cfg, capsys):
    assert main(["init"]) == 0
    assert main(["scan", str(cfg.root / "사대보험_명부.xlsx")]) == 0
    out = capsys.readouterr().out
    assert "병명" in out and "drop" in out
    name = data["people"][0].name
    assert data["people"][0].rrn not in out  # scan은 값을 보여주지 않는다

    r = json.loads(svc.read_file(fid(svc, "사대보험_명부.xlsx")))
    tok = r["rows"][0]["A"]
    assert main(["lookup", name]) == 0
    assert tok in capsys.readouterr().out
    assert main(["lookup", tok]) == 0
    assert name in capsys.readouterr().out  # 터미널에서만 실명

    cid = json.loads(svc.apply_edits(fid(svc, "사대보험_명부.xlsx"), [{"cell": "F2", "value": "팀장"}]))["change_id"]
    assert main(["diff", cid]) == 0
    assert "F2" in capsys.readouterr().out
    assert main(["approve", cid, "--yes"]) == 0
    assert main(["approve", cid, "--yes"]) == 1  # 두 번째는 오류
    assert main(["diff", "../../etc"]) == 1      # 변경 ID 형식 검사
    assert main(["log", "--tail", "3"]) == 0


def test_key_backup_restore(svc, tmp_path, memory_keyring):
    p = tmp_path / "keys.json"
    assert main(["backup-keys", str(p)]) == 0
    assert oct(p.stat().st_mode)[-3:] == "600"
    saved = dict(memory_keyring.store)
    memory_keyring.store.clear()
    assert main(["restore-keys", str(p)]) == 0
    assert memory_keyring.store == saved
