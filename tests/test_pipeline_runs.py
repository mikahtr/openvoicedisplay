"""The debug runs of assist_pipeline are an HA internal: pin the shape the turn log and the local
answers read, and the logged degrade when it is gone."""

import dataclasses
import inspect
import logging
from types import SimpleNamespace

from homeassistant.components.assist_pipeline import pipeline, runtime
from homeassistant.core import HomeAssistant

from custom_components.openvoicedisplay.assistant import pipeline_runs as module


def test_structure_openvoicedisplay_reads_exists_in_ha() -> None:
    assert str(runtime.KEY_ASSIST_PIPELINE) == str(module.KEY_ASSIST_PIPELINE)
    assert "self.pipeline_debug" in inspect.getsource(runtime.PipelineData.__init__)
    run = pipeline.PipelineRunDebug()
    assert hasattr(run, "timestamp") and hasattr(run.events, "append")
    assert {"type", "data", "timestamp"} <= {
        f.name for f in dataclasses.fields(pipeline.PipelineEvent)
    }


def test_runs_by_pipeline(hass: HomeAssistant) -> None:
    runs = {"p1": {"run": object()}}
    hass.data[module.KEY_ASSIST_PIPELINE] = SimpleNamespace(pipeline_debug=runs)
    assert module.pipeline_runs(hass) is runs


def test_not_loaded_is_empty_and_quiet(hass: HomeAssistant, caplog) -> None:
    assert module.pipeline_runs(hass) == {}
    assert not caplog.records


def test_missing_store_is_empty_and_logged_once(hass: HomeAssistant, caplog, monkeypatch) -> None:
    monkeypatch.setattr(module, "_warned", False)
    hass.data[module.KEY_ASSIST_PIPELINE] = SimpleNamespace()
    with caplog.at_level(logging.WARNING):
        assert module.pipeline_runs(hass) == {}
        assert module.pipeline_runs(hass) == {}
    assert len(caplog.records) == 1 and "pipeline_debug" in caplog.records[0].getMessage()
