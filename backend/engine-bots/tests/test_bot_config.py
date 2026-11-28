import shutil

import pytest
import yaml

from core.bot_config import BotConfigError, discover_bots, load_bot_config
from tests.conftest import REAL_BOT_DIR


def _write_bot(root, slug, overrides=None, prompt=True, folder=None):
    folder = root / (folder or slug)
    folder.mkdir(parents=True)
    cfg = {"kb_slug": slug, "display_name": slug.title(), "document_title": "Doc"}
    cfg.update(overrides or {})
    (folder / "config.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
    if prompt:
        (folder / "prompts").mkdir()
        (folder / "prompts" / "system.txt").write_text("You are a bot.", encoding="utf-8")
    return folder


def test_the_real_hr_config_loads(hr_config):
    assert hr_config.kb_slug == "company_hr_policy"
    assert hr_config.chunking.target_tokens == 400 and hr_config.chunking.max_tokens == 500
    assert hr_config.retrieval.final_k == 6 and hr_config.retrieval.min_similarity == 0.30
    assert hr_config.generation.model == "gpt-4o-mini" and hr_config.generation.provider == "openai"
    assert hr_config.history.max_turns == 4
    assert "Answer ONLY" in hr_config.system_prompt


def test_a_minimal_config_gets_defaults(tmp_path):
    cfg = load_bot_config(_write_bot(tmp_path, "shop"))
    assert cfg.chunking.max_tokens == 500 and cfg.retrieval.candidate_k == 20


@pytest.mark.parametrize("overrides, message", [
    ({"chunking": {"min_tokens": 900}}, "min_tokens <= target_tokens <= max_tokens"),
    ({"chunking": {"overlap_tokens": 400}}, "overlap_tokens"),
    ({"retrieval": {"final_k": 25, "candidate_k": 20}}, "final_k"),
    ({"retrieval": {"min_similarity": 3}}, "min_similarity"),
    ({"generation": {"provider": "azure"}}, "generation.provider"),
    ({"chunkng": {}}, "chunkng"),  # typo in a key
])
def test_an_invalid_config_raises_a_clear_error(tmp_path, overrides, message):
    folder = _write_bot(tmp_path, "shop", overrides)
    with pytest.raises(BotConfigError) as exc:
        load_bot_config(folder)
    assert message in str(exc.value) and "config.yaml" in str(exc.value)


def test_missing_required_field_and_missing_files(tmp_path):
    folder = tmp_path / "shop"
    folder.mkdir()
    with pytest.raises(BotConfigError, match="config.yaml not found"):
        load_bot_config(folder)
    (folder / "config.yaml").write_text("display_name: X\n", encoding="utf-8")
    with pytest.raises(BotConfigError, match="kb_slug"):
        load_bot_config(folder)
    (folder / "config.yaml").write_text("kb_slug: shop\ndisplay_name: X\ndocument_title: D\n", encoding="utf-8")
    with pytest.raises(BotConfigError, match="system prompt"):
        load_bot_config(folder)


def test_slug_must_match_the_folder_name(tmp_path):
    folder = _write_bot(tmp_path, "shop", folder="not_shop")
    with pytest.raises(BotConfigError, match="must match the folder name"):
        load_bot_config(folder)


def test_a_new_bot_folder_is_discovered_with_no_code_changes(tmp_path):
    shutil.copytree(REAL_BOT_DIR, tmp_path / "company_hr_policy", ignore=shutil.ignore_patterns("data", "__pycache__"))
    _write_bot(tmp_path, "ecommerce_policy", {"display_name": "E-commerce Policy Assistant"})
    bots = discover_bots(tmp_path)
    assert sorted(bots) == ["company_hr_policy", "ecommerce_policy"]
    assert bots["ecommerce_policy"].display_name == "E-commerce Policy Assistant"


def test_the_hr_prompt_answers_from_partial_context_but_keeps_the_refusal_opening(hr_config):
    """The prompt must not make the model refuse a broad question whose answer IS in the context (a real regression),
    and its refusal opening must match what the bot uses to detect a refusal."""
    prompt = hr_config.system_prompt
    assert "ANSWER with it, even when it only covers part of the question" in prompt and "what is the X policy" in prompt
    opening = hr_config.refusal_message.split(".")[0].strip()
    assert f'"{opening}."' in prompt, "the prompt's refusal opening and refusal_message drifted apart"
    assert "Never guess or fill gaps from outside knowledge" in prompt and "Answer ONLY" in prompt
