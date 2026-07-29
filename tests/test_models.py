from evatar_framework.tooling import models


def test_model_cli_routes_wake_download(monkeypatch) -> None:
    called: list[str] = []
    monkeypatch.setattr(models, "download_wake_model", called.append)
    monkeypatch.setattr("sys.argv", ["models", "download-wake", "--name", "hey_jarvis"])
    models.main()
    assert called == ["hey_jarvis"]
