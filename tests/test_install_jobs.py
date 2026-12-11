def test_download_progress_keeps_one_history_line():
    from core import install_jobs

    install_jobs.clear_jobs()
    install_jobs.set_job("x", "installing", "Starting")
    for mb in range(1, 50):
        install_jobs.update_job("x", f"Downloading: {mb}.0 MB of 50.0 MB")
    install_jobs.update_job("x", "Extracting")
    messages = [e["message"] for e in install_jobs.get_job("x")["history"]]
    assert messages == ["Starting", "Downloading: 49.0 MB of 50.0 MB", "Extracting"]
    install_jobs.clear_jobs()
