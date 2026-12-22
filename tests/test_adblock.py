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
