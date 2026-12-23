# FRYVO Browser Terminal Edition
# Copyright (C) 2026 FRYVONYX
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

from fryvo.core.adblock import (
    AdBlockController,
    AdBlockRules,
    enabled_from_config,
)


def test_builtin_domains_and_subdomains_are_blocked():
    rules = AdBlockRules(path="/nonexistent/fryvo-adblock.txt")
    assert rules.matches("https://ad.doubleclick.net/pixel")
    assert rules.matches("https://doubleclick.net/pixel")
    assert rules.matches("https://an.yandex.ru/count/abc")
    assert rules.matches("https://sub.criteo.com/request")
    assert not rules.matches("https://notdoubleclick.net/pixel")
    assert not rules.matches("https://example.com/article")


def test_ad_paths_scripts_and_query_keys_are_blocked():
    rules = AdBlockRules(path="/nonexistent/fryvo-adblock.txt")
    assert rules.matches("https://example.com/ads/banner.png")
    assert rules.matches("https://example.com/adserver/serve")
    assert rules.matches("https://example.com/pagead/js/adsbygoogle.js")
    assert rules.matches("https://example.com/static/gpt.js")
    assert rules.matches("https://example.com/content?adunit=42")
    # Обычные пути, похожие на рекламные, не блокируются.
    assert not rules.matches("https://example.com/downloads/file.zip")
    assert not rules.matches("https://example.com/advertisement-article")
    assert not rules.matches("https://example.com/load.js")


def test_non_http_and_malformed_urls_are_ignored():
    rules = AdBlockRules(path="/nonexistent/fryvo-adblock.txt")
    for url in ("", "not a url", "data:text/plain,ads", "ftp://ads.example/x"):
        assert rules.matches(url) is False


def test_user_rules_add_domains_and_paths(tmp_path):
    path = tmp_path / "adblock.txt"
    path.write_text(
        "# my rules\n"
        "0.0.0.0 custom-ads.example\n"
        "||tracker.example^\n"
        "/sponsor/\n"
        "! another comment\n",
        encoding="utf-8",
    )
    rules = AdBlockRules(path=path)
    base = AdBlockRules(path="/nonexistent/fryvo-adblock.txt")
    assert rules.matches("https://sub.custom-ads.example/banner")
    assert rules.matches("https://tracker.example/pixel")
    assert rules.matches("https://site.example/sponsor/banner")
    assert not rules.matches("https://site.example/article")
    assert rules.rule_count() == base.rule_count() + 3


def test_controller_toggle_stats_and_reload(tmp_path):
    path = tmp_path / "adblock.txt"
    path.write_text("extra-ads.example\n", encoding="utf-8")
    controller = AdBlockController(enabled=True, path=path)

    assert controller.should_block("https://doubleclick.net/x") is True
    assert controller.should_block("https://extra-ads.example/y") is True
    assert controller.should_block("https://example.com/page") is False
    status = controller.status()
    assert status["enabled"] is True
    assert status["blocked"] == 2
    assert status["rules"] > 0

    controller.set_enabled(False)
    assert controller.should_block("https://doubleclick.net/x") is False
    assert controller.status()["enabled"] is False

    path.write_text("another-ads.example\n", encoding="utf-8")
    reloaded = controller.reload_rules()
    assert reloaded["blocked"] == 2
    controller.set_enabled(True)
    assert controller.should_block("https://another-ads.example/x") is True


def test_enabled_from_config():
    class FakeConfig:
        def __init__(self, data):
            self.data = data

    assert enabled_from_config(None) is True
    assert enabled_from_config(FakeConfig({})) is True
    assert enabled_from_config(FakeConfig({"adblock": False})) is False
    assert enabled_from_config(FakeConfig({"adblock": "no"})) is True


def test_controller_caches_match_results_and_counts_each_request(tmp_path):
    rules_path = tmp_path / "adblock.txt"
    controller = AdBlockController(enabled=True, path=rules_path)
    calls = []

    class CountingRules:
        path = rules_path

        def matches(self, url):
            calls.append(url)
            return "ads" in url

        def rule_count(self):
            return 1

    controller._rules = CountingRules()
    for _ in range(10):
        assert controller.should_block("https://example.com/ads/1") is True
    for _ in range(5):
        assert controller.should_block("https://example.com/page") is False
    # Результат матчинга вычислен один раз на URL, счётчик блокировок
    # по-прежнему учитывает каждый заблокированный запрос.
    assert calls == [
        "https://example.com/ads/1",
        "https://example.com/page",
    ]
    assert controller.status()["blocked"] == 10


def test_controller_match_cache_is_bounded_lru(tmp_path):
    controller = AdBlockController(
        enabled=True, path=tmp_path / "adblock.txt", cache_size=3
    )
    calls = []

    class CountingRules:
        path = tmp_path / "adblock.txt"

        def matches(self, url):
            calls.append(url)
            return False

    controller._rules = CountingRules()
    for index in range(5):
        controller.should_block(f"https://example.com/{index}")
    assert len(controller._match_cache) == 3
    assert list(controller._match_cache) == [
        "https://example.com/2",
        "https://example.com/3",
        "https://example.com/4",
    ]
    # Повторное обращение к 2 обновляет LRU-порядок и не вызывает rules.
    calls.clear()
    controller.should_block("https://example.com/2")
    assert calls == []
    assert list(controller._match_cache)[-1] == "https://example.com/2"
    # Элемент 3 был самым старым и после добавления 5 вытеснен.
    controller.should_block("https://example.com/5")
    assert len(controller._match_cache) == 3
    assert "https://example.com/3" not in controller._match_cache
    calls.clear()
    controller.should_block("https://example.com/3")
    assert calls == ["https://example.com/3"]


def test_controller_reload_clears_match_cache(tmp_path):
    path = tmp_path / "adblock.txt"
    path.write_text("", encoding="utf-8")
    controller = AdBlockController(enabled=True, path=path, cache_size=4)
    url = "https://later-ads.example/x"
    assert controller.should_block(url) is False
    assert url in controller._match_cache

    path.write_text("later-ads.example\n", encoding="utf-8")
    controller.reload_rules()
    assert controller._match_cache == {}
    assert controller.should_block(url) is True
    assert controller.status()["blocked"] == 1


def test_rules_support_hosts_adblock_patterns_and_exceptions(tmp_path):
    path = tmp_path / "adblock.txt"
    path.write_text(
        "# comment\n"
        "! comment\n"
        "||tracker.example^$third-party\n"
        "@@||ok.tracker.example^\n"
        "/ads/\n"
        "@@/ads/private/\n"
        "0.0.0.0 hosts-ads.example\n"
        "||path-ads.example/promo/*\n"
        "example.com##.banner\n"
        "0.0.0.0 ok.hosts-ads.example\n"
        "@@||ok.hosts-ads.example^\n",
        encoding="utf-8",
    )
    rules = AdBlockRules(path=path)
    assert rules.matches("https://tracker.example/x") is True
    assert rules.matches("https://ok.tracker.example/x") is False
    assert rules.matches("https://sub.ok.tracker.example/x") is False
    assert rules.matches("https://other.tracker.example/x") is True
    assert rules.matches("https://site.example/ads/banner.png") is True
    assert rules.matches("https://site.example/ads/private/ok") is False
    assert rules.matches("https://hosts-ads.example/x") is True
    assert rules.matches("https://ok.hosts-ads.example/x") is False
    assert rules.matches("https://any.example/promo/1") is True
    assert rules.matches("https://any.example/article") is False
    assert path.exists()


def test_subscription_store_add_update_remove_and_reload(tmp_path):
    from fryvo.core.adblock import AdBlockRules, SubscriptionStore

    registry = tmp_path / "config" / "adblock_subscriptions.json"
    cache_dir = tmp_path / "config" / "adblock_subs"
    source = tmp_path / "source.txt"
    source.write_text(
        "sub-ads.example\n@@||allowed.sub-ads.example^\n/ads/\n",
        encoding="utf-8",
    )
    store = SubscriptionStore(registry_path=registry, cache_dir=cache_dir)
    assert store.entries() == []
    entry = store.add(str(source), "My List")
    assert entry["name"] == "my-list"
    assert (registry.stat().st_mode & 0o777) == 0o600
    assert (tmp_path / "config" / "adblock_subs" / "my-list.txt").exists()
    assert (registry.stat().st_mode & 0o777) == 0o600
    assert store.get("my-list")["source"] == str(source)

    import pytest

    with pytest.raises(ValueError):
        store.add(str(source), "My List")

    rules = AdBlockRules(
        path=tmp_path / "missing.txt", registry_path=registry
    )
    assert rules.subscription_files == [entry["file"]]
    assert rules.matches("https://sub-ads.example/x") is True
    assert rules.matches("https://allowed.sub-ads.example/x") is False
    assert rules.matches("https://site.example/ads/x") is True

    source.write_text("new-ads.example\n", encoding="utf-8")
    results = store.update("my-list")
    assert results == [("my-list", True, None)]
    rules = AdBlockRules(
        path=tmp_path / "missing.txt", registry_path=registry
    )
    assert rules.matches("https://new-ads.example/x") is True
    assert rules.matches("https://sub-ads.example/x") is False

    with pytest.raises(ValueError):
        store.update("missing")

    removed = store.remove("my-list")
    assert removed["name"] == "my-list"
    assert store.entries() == []
    assert not (tmp_path / "config" / "adblock_subs" / "my-list.txt").exists()
    assert store.remove("my-list") is None


def test_subscription_update_failure_keeps_previous_cache(tmp_path):
    from fryvo.core.adblock import AdBlockRules, SubscriptionStore

    registry = tmp_path / "adblock_subscriptions.json"
    source = tmp_path / "list.txt"
    source.write_text("old-ads.example\n", encoding="utf-8")
    store = SubscriptionStore(registry_path=registry)
    entry = store.add(str(source))
    assert entry["name"] == "list"

    source.unlink()
    results = store.update()
    assert len(results) == 1
    name, ok, error = results[0]
    assert (name, ok) == ("list", False)
    assert error.startswith(f"cannot read {source}:")
    assert AdBlockRules(
        path=tmp_path / "missing.txt", registry_path=registry
    ).matches("https://old-ads.example/x") is True


def test_subscription_url_fetch_and_size_limit(monkeypatch):
    import io
    from urllib.request import urlopen

    from fryvo.core import adblock

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    seen = []

    def fake_urlopen(request, timeout):
        seen.append((request.full_url, timeout))
        return Response(b"||url-ads.example^\n")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    text = adblock._fetch_subscription_text("https://lists.example/ads.txt")
    assert "url-ads.example" in text
    assert seen == [("https://lists.example/ads.txt", 10.0)]

    def oversized(request, timeout):
        return Response(b"x" * (adblock.MAX_SUBSCRIPTION_BYTES + 1))

    monkeypatch.setattr("urllib.request.urlopen", oversized)
    try:
        adblock._fetch_subscription_text("https://lists.example/big.txt")
    except ValueError as exc:
        assert "larger than" in str(exc)
    else:
        raise AssertionError("oversized subscription was accepted")

    big = adblock.Path(adblock.__file__).with_name("adblock.py")
    monkeypatch.setattr(adblock, "MAX_SUBSCRIPTION_BYTES", 10)
    try:
        adblock._fetch_subscription_text(str(big))
    except ValueError as exc:
        assert "larger than" in str(exc)
    else:
        raise AssertionError("oversized local file was accepted")


def test_count_rules_file(tmp_path):
    from fryvo.core.adblock import count_rules_file

    path = tmp_path / "list.txt"
    path.write_text(
        "||ads.example^\n@@||ok.ads.example^\n/ads/\n@@/ads/ok/\n",
        encoding="utf-8",
    )
    assert count_rules_file(path) == 4
    assert count_rules_file(tmp_path / "missing.txt") == 0
