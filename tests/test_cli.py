from pathlib import Path

from typer.testing import CliRunner

from timeglass.cli import app


def test_cli_full_local_workflow(tmp_path: Path) -> None:
    runner = CliRunner()
    source = tmp_path / "capture.json"
    reduced = tmp_path / "reduced.json"
    exported = tmp_path / "regression.zip"
    for arguments in [
        ["demo", "-o", str(source)],
        ["verify", str(source)],
        ["replay", str(source)],
        ["minimize", str(source), "-o", str(reduced)],
        ["replay", str(reduced), "--fixed"],
        ["export", str(reduced), "-o", str(exported)],
    ]:
        result = runner.invoke(app, arguments)
        assert result.exit_code == 0, result.output + str(result.exception)
    assert exported.read_bytes().startswith(b"PK")
    original = source.read_bytes()
    assert runner.invoke(app, ["demo", "-o", str(source)]).exit_code != 0
    assert source.read_bytes() == original
