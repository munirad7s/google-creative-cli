import pytest


@pytest.fixture(autouse=True)
def _isolated_home(request, tmp_path, monkeypatch):
    if request.node.get_closest_marker("live"):
        return
    monkeypatch.setenv("GCREATIVE_HOME", str(tmp_path / "gcreative-home"))
