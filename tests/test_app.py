import pytest
from conftest import FakeJudge
from fastapi.testclient import TestClient

from wrongcite import config
from wrongcite.app import create_app
from wrongcite.jobs import Jobs
from wrongcite.judge import ModelDown


@pytest.fixture
def jobs(tmp_path, finder):
    return Jobs(tmp_path, finder, FakeJudge())


@pytest.fixture
def client(jobs):
    with TestClient(create_app(jobs, start_worker=False)) as c:
        yield c


def send(client, data, name="p.pdf"):
    return client.post("/api/jobs", files={"file": (name, data, "application/pdf")})


def test_upload_check_and_result(client, jobs, pdf):
    job = send(client, pdf).json()["id"]
    assert client.get(f"/api/jobs/{job}").json()["state"] == "queued"
    assert jobs.run_next()
    got = client.get(f"/api/jobs/{job}").json()
    assert got["state"] == "done" and len(got["report"]["rows"]) == 7
    assert got["progress"]["judged"] == got["progress"]["to_judge"] == 6
    assert not jobs.upload_path(job).exists()


def test_refuses_bad_uploads(client, monkeypatch):
    assert send(client, b"hello").status_code == 415
    monkeypatch.setattr(config, "MAX_MB", 0)
    assert send(client, b"%PDF" + b"x" * 20_000).status_code == 413


def test_queue_limit(client, pdf, monkeypatch):
    monkeypatch.setattr(config, "MAX_QUEUE", 1)
    assert send(client, pdf).status_code == 201
    assert send(client, pdf).status_code == 503


def test_unreadable_pdf_gets_a_clear_message(client, jobs):
    job = send(client, b"%PDF-1.4 broken").json()["id"]
    jobs.run_next()
    got = client.get(f"/api/jobs/{job}").json()
    assert got["state"] == "failed" and "PDF" in got["error"]


def test_model_outage_can_be_continued(client, jobs, pdf, finder):
    class Down(FakeJudge):
        def fit(self, *a):
            raise ModelDown("The model server isn't responding.")
    jobs.judge = Down()
    job = send(client, pdf).json()["id"]
    jobs.run_next()
    assert client.get(f"/api/jobs/{job}").json()["state"] == "stopped"
    jobs.judge = FakeJudge()
    assert client.post(f"/api/jobs/{job}/retry").status_code == 200
    jobs.run_next()
    assert client.get(f"/api/jobs/{job}").json()["state"] == "done"
    assert len(finder.calls) == 7


def test_running_job_is_queued_again_after_a_restart(tmp_path, jobs, pdf, finder):
    job = jobs.add("p.pdf", pdf)
    jobs._write("UPDATE jobs SET state = 'running'")
    again = Jobs(tmp_path, finder, FakeJudge())
    assert again.get(job)["state"] == "queued"


def test_old_jobs_are_deleted(jobs, pdf):
    job = jobs.add("p.pdf", pdf)
    jobs._write("UPDATE jobs SET created = 0")
    jobs.purge()
    assert jobs.get(job) is None and not jobs.upload_path(job).exists()


def test_page_has_security_headers(client):
    r = client.get("/")
    assert r.status_code == 200 and "script-src 'self'" in r.headers["content-security-policy"]
    assert client.get("/app.js").status_code == 200
    assert client.get("/api/jobs/nope").status_code == 404
