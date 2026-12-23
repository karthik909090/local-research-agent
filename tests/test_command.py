"""The command, the reports, the follow-up mode and the Ollama messages."""

import json
from types import SimpleNamespace

import httpx
import pytest
from conftest import READY, FakeModel, FakeWeb, fake_engine

from research_agent import reports
from research_agent.agent import Run, Source
from research_agent.cache import Cache
from research_agent.cli import main
from research_agent.llm import ModelProblem, OllamaModel
from research_agent.tools import Tools

GOOD = "FINAL_ANSWER: Water the soil when the top feels dry [1]. Use a pot with drainage holes [2]."


def command(folder, *args, replies=(*READY, GOOD)):
    model = FakeModel(*replies)
    code = main([*args, "-o", str(folder)], model=model, tools=Tools(FakeWeb(), fake_engine, Cache(None)))
    return code, model


def only_run(folder):
    (run,) = [p for p in folder.iterdir() if p.is_dir()]
    return run


def test_a_run_saves_three_files(tmp_path):
    code, _ = command(tmp_path, "How do I keep basil alive?")
    saved = only_run(tmp_path)
    assert code == 0
    assert sorted(p.name for p in saved.iterdir()) == ["log.json", "report.html", "report.md"]
    log = json.loads((saved / "log.json").read_text(encoding="utf-8"))
    assert log["status"] == "answered" and len(log["steps"]) == 6
    assert log["steps"][0]["input"] == "basil care"
    assert log["steps"][4]["sentences"][0]["sources"] == [1]
    assert "https://plants.example/basil" in (saved / "report.md").read_text(encoding="utf-8")


def test_quiet_shows_only_the_answer(tmp_path, capsys):
    command(tmp_path, "Basil?", "--quiet")
    shown = capsys.readouterr().out
    assert shown.startswith("Water the soil") and "plants.example/basil" in shown
    assert "/15" not in shown and "Saved" not in shown


def test_an_unfinished_run_says_so(tmp_path, capsys):
    code, _ = command(tmp_path, "Basil?", "--rounds", "6", replies=["hmm"])
    assert code == 1
    assert "No answer after 6 rounds" in capsys.readouterr().out


@pytest.mark.parametrize("value", ["16", "5", "0", "lots"])
def test_rounds_stay_within_the_limits(tmp_path, value):
    with pytest.raises(SystemExit):
        command(tmp_path, "Basil?", "--rounds", value)


def test_follow_up_continues_the_topic(tmp_path):
    command(tmp_path, "How do I keep basil alive?")
    code, model = command(tmp_path, "What about sunlight?", "--follow-up")
    first = model.shown[0][1]["content"]
    assert code == 0
    assert "Q: How do I keep basil alive?" in first and "drainage holes" in first
    assert "R1: Page about basil" in first  # earlier pages can be opened again


def test_follow_up_needs_an_earlier_answer(tmp_path, capsys):
    code, _ = command(tmp_path, "More?", "--follow-up")
    assert code == 2 and "no earlier answer" in capsys.readouterr().err


def test_the_picture_loads_nothing_from_elsewhere(tmp_path):
    command(tmp_path / "runs", "Basil?", "--save-svg", str(tmp_path / "view.svg"))
    picture = (tmp_path / "view.svg").read_text(encoding="utf-8")
    assert "drainage" in picture and "@font-face" not in picture and "url(http" not in picture


def test_reports_show_hostile_text_as_plain_text():
    run = Run("<script>alert(1)</script>", "fake", status="answered")
    run.sources = [Source(1, "![x](http://track.example/a.png) <b>bold</b>", 'https://a.example/"onclick="x', "t")]
    run.answer = "Fine [1]. <img src=x> ![pic](http://track.example)"
    page, text = reports.html(run), reports.markdown(run)
    assert "<script" not in page and "<img" not in page and '"onclick' not in page
    assert '<a href="#s1">[1]</a>' in page
    assert "![" not in text.replace("\\![", "") and "\\<img" in text


# ---------- Ollama messages ----------


def ollama_with(monkeypatch, answer, name="llama3.1:8b"):
    model = OllamaModel(name)

    def models():
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(models=[SimpleNamespace(model=m) for m in answer])

    monkeypatch.setattr(model.client, "list", models)
    return model


def test_message_when_ollama_is_not_running(monkeypatch):
    with pytest.raises(ModelProblem, match="Ollama isn't running"):
        ollama_with(monkeypatch, ConnectionError()).check()


def test_message_when_the_model_is_missing(monkeypatch):
    with pytest.raises(ModelProblem, match="ollama pull llama3.1:8b"):
        ollama_with(monkeypatch, ["other:1b"]).check()
    ollama_with(monkeypatch, ["llama3.1:8b"]).check()
    ollama_with(monkeypatch, ["mistral:latest"], "mistral").check()


def test_cloud_models_are_refused():
    with pytest.raises(ModelProblem, match="not on this computer"):
        OllamaModel("big-model:120b-cloud")


def test_a_slow_model_gives_a_friendly_message(monkeypatch):
    model = OllamaModel()

    def slow(**kwargs):
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(model.client, "chat", slow)
    with pytest.raises(ModelProblem, match="too long"):
        model.chat([])


def test_the_command_prints_the_message_not_an_error(tmp_path, capsys, monkeypatch):
    def not_running(self):
        raise ModelProblem("Ollama isn't running.")

    monkeypatch.setattr(OllamaModel, "check", not_running)
    assert main(["Basil?", "-o", str(tmp_path)]) == 2
    assert "Ollama isn't running." in capsys.readouterr().err
