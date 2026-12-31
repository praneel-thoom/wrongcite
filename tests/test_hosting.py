import sqlite3

from conftest import FakeJudge
from fastapi.testclient import TestClient

from wrongcite import config
from wrongcite.app import create_app
from wrongcite.backup import Backup
from wrongcite.jobs import Jobs


def send(client, pdf):
    return client.post("/api/jobs", files={"file": ("p.pdf", pdf, "application/pdf")})


def test_each_visitor_has_a_daily_limit(tmp_path, finder, pdf, monkeypatch):
    monkeypatch.setattr(config, "MAX_PER_VISITOR", 2)
    app = create_app(Jobs(tmp_path, finder, FakeJudge()), start_worker=False)
    with TestClient(app, client=("203.0.113.5", 1)) as one:
        assert [send(one, pdf).status_code for _ in range(3)] == [201, 201, 429]
        # A made-up forwarding header doesn't get around it.
        files = {"file": ("p.pdf", pdf, "application/pdf")}
        assert one.post("/api/jobs", files=files, headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 429
    with TestClient(app, client=("203.0.113.6", 1)) as other:
        assert send(other, pdf).status_code == 201
    stored = sqlite3.connect(tmp_path / "jobs.db").execute("SELECT visitor FROM visits").fetchall()
    assert len(stored) == 3 and "203.0.113" not in str(stored)


def test_ipv6_neighbours_share_a_limit(tmp_path, finder, pdf, monkeypatch):
    monkeypatch.setattr(config, "MAX_PER_VISITOR", 1)
    app = create_app(Jobs(tmp_path, finder, FakeJudge()), start_worker=False)
    with TestClient(app, client=("2001:db8:1:2::5", 1)) as c:
        assert send(c, pdf).status_code == 201
    with TestClient(app, client=("2001:db8:1:2:ffff::9", 1)) as c:
        assert send(c, pdf).status_code == 429


def test_the_site_has_a_daily_limit_that_ends(tmp_path, finder, pdf, monkeypatch):
    monkeypatch.setattr(config, "MAX_PER_DAY", 1)
    jobs = Jobs(tmp_path, finder, FakeJudge())
    with TestClient(create_app(jobs, start_worker=False)) as c:
        assert send(c, pdf).status_code == 201
        assert "today" in send(c, pdf).json()["detail"]
        jobs._write("UPDATE visits SET at = at - 90000")
        assert send(c, pdf).status_code == 201


def test_a_lost_container_continues_from_the_backup(tmp_path, finder, pdf):
    """The first disk is gone. Only the backup, taken mid-check, survives."""
    disk, volume, commits = tmp_path / "disk1", tmp_path / "volume", []
    backup = Backup(disk, volume, lambda: commits.append(1))
    backup.restore()

    class Dies(FakeJudge):
        def fit(self, *a):
            if len(self.calls) == 3:
                backup.save()
                raise KeyboardInterrupt
            return super().fit(*a)

    first = Jobs(disk, finder, Dies())
    job = first.add("p.pdf", pdf)
    config_was, config.CONCURRENCY = config.CONCURRENCY, 1
    try:
        first.run_next()
    except BaseException:
        pass
    finally:
        config.CONCURRENCY = config_was
    assert commits and (volume / "uploads" / f"{job}.pdf").exists()

    again = Backup(tmp_path / "disk2", volume)
    again.restore()
    judge = FakeJudge()
    second = Jobs(tmp_path / "disk2", finder, judge)
    lookups = len(finder.calls)
    assert second.run_next()
    assert second.get(job)["state"] == "done"
    assert len(finder.calls) == lookups  # no lookup is repeated
    assert len(judge.calls) <= 4  # 6 citations, at least 2 were already saved
    again.finish()
    assert not list((volume / "uploads").iterdir())  # the PDF is deleted there too


def test_nothing_is_copied_when_nothing_changed(tmp_path, finder):
    commits = []
    backup = Backup(tmp_path / "a", tmp_path / "b", lambda: commits.append(1))
    backup.restore()
    Jobs(tmp_path / "a", finder, FakeJudge())
    backup.save()
    backup.save()
    assert len(commits) == 1
