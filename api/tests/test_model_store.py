"""Kho tệp mô hình: con trỏ công bố, ứng viên không tự thay bản đang dùng, PSI."""

from api import model_store
from api.services.model_drift import level, psi


def _version(folder, version):
    (folder / f"{version}.joblib").write_bytes(b"x")


def test_candidate_does_not_replace_published(tmp_path):
    folder = tmp_path / "uc8"
    folder.mkdir()
    _version(folder, "a" * 16)
    assert model_store.published("uc8", tmp_path) == "a" * 16
    model_store.pin_current("uc8", tmp_path)
    _version(folder, "b" * 16)
    assert model_store.published("uc8", tmp_path) == "a" * 16
    entry = model_store.publish("uc8", "b" * 16, "tester", tmp_path)
    assert entry["previous"] == "a" * 16
    assert model_store.published("uc8", tmp_path) == "b" * 16
    assert model_store.history("uc8", tmp_path)[0]["version"] == "b" * 16


def test_publish_requires_files(tmp_path):
    (tmp_path / "clusters").mkdir()
    _version(tmp_path / "clusters", "c" * 16)  # thiếu <version>.json
    try:
        model_store.publish("clusters", "c" * 16, "tester", tmp_path)
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("publish must require the cluster assignment file")


def test_psi_levels():
    same = {"a": 0.5, "b": 0.5}
    assert psi(same, same) == 0
    assert level(psi(same, {"a": 0.9, "b": 0.1})) == "retrain"
    assert level(psi(same, {"a": 0.6, "b": 0.4})) == "ok"


def test_admin_only(doctor_client, admin_client):
    assert doctor_client.get("/admin/models").status_code == 403
    body = admin_client.get("/admin/models").json()["data"]
    assert {"uc8", "clusters", "data_min", "data_max"} <= set(body)
