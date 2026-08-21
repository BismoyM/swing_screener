"""Tests for headless radar-cache rebuild + scheduler wiring (Fix #4).

Nothing used to refresh the radar disk cache headlessly, so it went stale for
days. These tests pin the new orchestration and the cron registration. Fully
offline — the build + disk write are monkeypatched.
"""
import radar_cache


def test_rebuild_forwards_funnel_universe_and_writes(monkeypatch):
    calls = {}
    monkeypatch.setattr("discovery_funnel.get_research_queue_symbols",
                        lambda top_n=80: ["AAA", "BBB", "CCC"])

    def fake_get(universe=None, n=30):
        calls["universe"] = universe
        calls["n"] = n
        return [object(), object()]        # two fake profiles

    monkeypatch.setattr("services.multibagger_service.get_radar_candidates", fake_get)
    monkeypatch.setattr("tab_multibagger_radar._profile_to_dict",
                        lambda p: {"symbol": "X"})
    written = {}
    monkeypatch.setattr("tab_multibagger_radar._write_radar_disk_cache",
                        lambda data: written.update(data=data))

    result = radar_cache.rebuild_radar_cache(n=30, top_n=80)

    assert calls["universe"] == ["AAA", "BBB", "CCC"]   # funnel universe forwarded
    assert calls["n"] == 30
    assert len(result) == 2
    assert written["data"] == result                    # exactly what was persisted


def test_rebuild_falls_back_to_service_default_when_funnel_fails(monkeypatch):
    def boom(top_n=80):
        raise RuntimeError("no discovery queue")

    monkeypatch.setattr("discovery_funnel.get_research_queue_symbols", boom)
    captured = {}

    def fake_get(universe=None, n=30):
        captured["universe"] = universe
        return []

    monkeypatch.setattr("services.multibagger_service.get_radar_candidates", fake_get)
    monkeypatch.setattr("tab_multibagger_radar._profile_to_dict", lambda p: {})
    monkeypatch.setattr("tab_multibagger_radar._write_radar_disk_cache", lambda data: None)

    radar_cache.rebuild_radar_cache()

    # Funnel failure must not abort the rebuild — it falls back to the service
    # default universe (None) rather than raising.
    assert captured["universe"] is None


def test_rebuild_reports_progress(monkeypatch):
    monkeypatch.setattr("discovery_funnel.get_research_queue_symbols",
                        lambda top_n=80: ["AAA"])
    monkeypatch.setattr("services.multibagger_service.get_radar_candidates",
                        lambda universe=None, n=30: [object()])
    monkeypatch.setattr("tab_multibagger_radar._profile_to_dict", lambda p: {})
    monkeypatch.setattr("tab_multibagger_radar._write_radar_disk_cache", lambda data: None)

    msgs = []
    radar_cache.rebuild_radar_cache(progress=msgs.append)

    assert any("rebuilt cache" in m for m in msgs)


# ── Scheduler / CLI registration ─────────────────────────────────────────────
def test_automate_registers_radar_command():
    import automate
    assert automate._COMMANDS.get("radar") is automate.run_radar


def test_install_schedule_has_radar_cron_line():
    import install_schedule as sched
    radar_jobs = [j for j in sched.JOBS if j[1] == "radar"]
    assert radar_jobs, "expected at least one radar cron job"
    line = sched._build_cron_line(radar_jobs[0][0], "radar")
    assert "automate.py radar" in line
