"""Unit tests for the Bedrock agent launcher script."""

import json
import sqlite3
from unittest.mock import MagicMock

import bedrock_agents


def _fresh_db():
    conn = sqlite3.connect(":memory:")
    bedrock_agents.init_db(conn)
    return conn


def _agent(agent_id, name, status="PREPARED", aliases=None):
    return {
        "agentId": agent_id,
        "agentName": name,
        "agentStatus": status,
        "aliases": aliases or [],
    }


class TestConsoleUrl:
    class TestWhenGivenRegionAndAgentId:
        def test_should_build_the_bedrock_console_agent_url(self):
            # Arrange
            region = "eu-west-2"
            agent_id = "ABCDEFGHIJ"

            # Act
            url = bedrock_agents.console_url(region, agent_id)

            # Assert
            assert url == (
                "https://eu-west-2.console.aws.amazon.com/bedrock/home"
                "?region=eu-west-2#/agents/ABCDEFGHIJ"
            )


class TestInitDb:
    class TestWhenCalledOnAFreshConnection:
        def test_should_create_the_agents_and_aliases_tables(self):
            # Arrange
            conn = sqlite3.connect(":memory:")

            # Act
            bedrock_agents.init_db(conn)

            # Assert
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            tables = {row[0] for row in rows}
            assert {"agents", "aliases"} <= tables


class TestUpsertAgents:
    class TestWhenGivenAgentsWithAliases:
        def test_should_store_agents_and_their_aliases(self):
            # Arrange
            conn = _fresh_db()
            agents = [
                _agent("AAA111", "Risk Screener", aliases=[{"agentAliasId": "AL1", "agentAliasName": "prod"}]),
                _agent("BBB222", "Doc Parser"),
            ]

            # Act
            bedrock_agents.upsert_agents(conn, "eu-west-2", agents)

            # Assert
            agent_rows = conn.execute(
                "SELECT agent_id, agent_name, region FROM agents ORDER BY agent_id"
            ).fetchall()
            alias_rows = conn.execute(
                "SELECT agent_id, alias_id, alias_name FROM aliases"
            ).fetchall()
            assert agent_rows == [
                ("AAA111", "Risk Screener", "eu-west-2"),
                ("BBB222", "Doc Parser", "eu-west-2"),
            ]
            assert alias_rows == [("AAA111", "AL1", "prod")]

    class TestWhenAnAgentIsUpsertedTwice:
        def test_should_update_in_place_without_duplicating(self):
            # Arrange
            conn = _fresh_db()
            bedrock_agents.upsert_agents(conn, "eu-west-2", [_agent("AAA111", "Old Name")])

            # Act
            bedrock_agents.upsert_agents(conn, "eu-west-2", [_agent("AAA111", "New Name")])

            # Assert
            rows = conn.execute("SELECT agent_id, agent_name FROM agents").fetchall()
            assert rows == [("AAA111", "New Name")]


def _seeded_db():
    conn = _fresh_db()
    bedrock_agents.upsert_agents(
        conn,
        "eu-west-2",
        [
            _agent("AAA111", "Risk Screener", aliases=[{"agentAliasId": "AL9", "agentAliasName": "production"}]),
            _agent("BBB222", "Document Parser"),
            _agent("CCC333", "Sanctions Checker"),
        ],
    )
    return conn


def _ids(results):
    return [r["agent_id"] for r in results]


class TestSearch:
    class TestWhenQueryMatchesAgentNameCaseInsensitively:
        def test_should_return_only_matching_agents(self):
            # Arrange
            conn = _seeded_db()

            # Act
            results = bedrock_agents.search(conn, "parser")

            # Assert
            assert _ids(results) == ["BBB222"]

    class TestWhenQueryMatchesAgentId:
        def test_should_return_the_agent_with_that_id(self):
            # Arrange
            conn = _seeded_db()

            # Act
            results = bedrock_agents.search(conn, "CCC333")

            # Assert
            assert _ids(results) == ["CCC333"]

    class TestWhenQueryMatchesAnAliasName:
        def test_should_return_the_owning_agent(self):
            # Arrange
            conn = _seeded_db()

            # Act
            results = bedrock_agents.search(conn, "production")

            # Assert
            assert _ids(results) == ["AAA111"]

    class TestWhenQueryIsEmpty:
        def test_should_return_all_agents(self):
            # Arrange
            conn = _seeded_db()

            # Act
            results = bedrock_agents.search(conn, "")

            # Assert
            assert set(_ids(results)) == {"AAA111", "BBB222", "CCC333"}


class TestFormatAlfred:
    class TestWhenGivenMatchingAgents:
        def test_should_emit_script_filter_items_opening_the_console_url(self):
            # Arrange
            results = [
                {
                    "agent_id": "AAA111",
                    "agent_name": "Risk Screener",
                    "agent_status": "PREPARED",
                    "region": "eu-west-2",
                    "aliases": [{"alias_id": "AL9", "alias_name": "production"}],
                }
            ]

            # Act
            payload = json.loads(bedrock_agents.format_alfred(results))

            # Assert
            item = payload["items"][0]
            assert item["title"] == "Risk Screener"
            assert item["arg"] == bedrock_agents.console_url("eu-west-2", "AAA111")
            assert item["valid"] is True
            assert "AAA111" in item["subtitle"]

    class TestWhenThereAreNoResults:
        def test_should_emit_a_single_invalid_placeholder_item(self):
            # Arrange
            results = []

            # Act
            payload = json.loads(bedrock_agents.format_alfred(results))

            # Assert
            assert len(payload["items"]) == 1
            assert payload["items"][0]["valid"] is False


class TestRefresh:
    class TestWhenAwsReturnsAgentsAndAliases:
        def test_should_populate_the_cache_from_the_client(self):
            # Arrange
            conn = _fresh_db()
            client = MagicMock()
            client.list_agents.return_value = {
                "agentSummaries": [
                    {"agentId": "AAA111", "agentName": "Risk Screener", "agentStatus": "PREPARED"}
                ]
            }
            client.list_agent_aliases.return_value = {
                "agentAliasSummaries": [{"agentAliasId": "AL1", "agentAliasName": "prod"}]
            }

            # Act
            count = bedrock_agents.refresh(conn, client, "eu-west-2")

            # Assert
            client.list_agent_aliases.assert_called_once_with(agentId="AAA111")
            agent_rows = conn.execute("SELECT agent_id, agent_name FROM agents").fetchall()
            alias_rows = conn.execute("SELECT agent_id, alias_id FROM aliases").fetchall()
            assert count == 1
            assert agent_rows == [("AAA111", "Risk Screener")]
            assert alias_rows == [("AAA111", "AL1")]


def _seed_file_db(path):
    conn = sqlite3.connect(path)
    bedrock_agents.init_db(conn)
    bedrock_agents.upsert_agents(
        conn,
        "eu-west-2",
        [
            _agent("AAA111", "Risk Screener"),
            _agent("BBB222", "Document Parser"),
        ],
    )
    conn.close()


class TestMain:
    class TestWhenAlfredModeWithAQuery:
        def test_should_print_script_filter_json_for_matches(self, tmp_path, capsys):
            # Arrange
            db_path = str(tmp_path / "agents.db")
            _seed_file_db(db_path)

            # Act
            bedrock_agents.main(["--alfred", "parser"], db_path=db_path, open_url=lambda url: None)

            # Assert
            payload = json.loads(capsys.readouterr().out)
            assert [item["title"] for item in payload["items"]] == ["Document Parser"]

    class TestWhenOpenModeWithAnAgentId:
        def test_should_open_the_console_url_for_that_agent(self, tmp_path):
            # Arrange
            db_path = str(tmp_path / "agents.db")
            _seed_file_db(db_path)
            opened = []

            # Act
            bedrock_agents.main(["--open", "AAA111"], db_path=db_path, open_url=opened.append)

            # Assert
            assert opened == [bedrock_agents.console_url("eu-west-2", "AAA111")]

    class TestWhenRefreshMode:
        def test_should_refresh_the_cache_using_the_client_factory(self, tmp_path):
            # Arrange
            db_path = str(tmp_path / "agents.db")
            client = MagicMock()
            client.list_agents.return_value = {
                "agentSummaries": [{"agentId": "ZZZ999", "agentName": "Fresh Agent"}]
            }
            client.list_agent_aliases.return_value = {"agentAliasSummaries": []}

            # Act
            bedrock_agents.main(
                ["--refresh"],
                db_path=db_path,
                open_url=lambda url: None,
                make_client=lambda region: client,
            )

            # Assert
            conn = sqlite3.connect(db_path)
            names = [row[0] for row in conn.execute("SELECT agent_name FROM agents").fetchall()]
            conn.close()
            assert names == ["Fresh Agent"]

    class TestWhenPlainQueryMode:
        def test_should_print_the_matching_agent_names(self, tmp_path, capsys):
            # Arrange
            db_path = str(tmp_path / "agents.db")
            _seed_file_db(db_path)

            # Act
            bedrock_agents.main(["parser"], db_path=db_path, open_url=lambda url: None)

            # Assert
            assert "Document Parser" in capsys.readouterr().out

    class TestWhenRaycastModeWithAQuery:
        def test_should_open_the_best_matching_agent(self, tmp_path):
            # Arrange
            db_path = str(tmp_path / "agents.db")
            _seed_file_db(db_path)
            opened = []

            # Act
            bedrock_agents.main(["--raycast", "risk"], db_path=db_path, open_url=opened.append)

            # Assert
            assert opened == [bedrock_agents.console_url("eu-west-2", "AAA111")]
