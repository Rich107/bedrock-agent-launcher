#!/usr/bin/env python3
#
# Raycast Script Command metadata (https://github.com/raycast/script-commands).
# These MUST stay as top-level comments so Raycast can parse them.
# @raycast.schemaVersion 1
# @raycast.title Search Bedrock Agents
# @raycast.mode compact
# @raycast.packageName AWS
# @raycast.icon 🤖
# @raycast.argument1 { "type": "text", "placeholder": "name / id / alias", "optional": true }
#
"""AWS Bedrock agent launcher — search your Bedrock agents and open one in the AWS console.

Standalone script. Depends only on the system Python + boto3 (assumed installed).
Data lives in a local SQLite cache (bedrock_agents.db) that is synced with the repo.
Refresh the cache from AWS with `--refresh`. Searching reads the local cache only,
so it is instant and needs no AWS auth. Opening an agent runs the macOS `open`
command on the AWS console URL, which uses your default browser; if you are not
logged in, the console redirects you to sign in.

--------------------------------------------------------------------------------
ALFRED (Script Filter)
--------------------------------------------------------------------------------
Create a Script Filter with Language = /bin/bash and script:

    python3 /path/to/bedrock-agent-launcher/bedrock_agents.py --alfred "$1"

  - "with input as {query}" and Argument Optional.
  - Connect the Script Filter to an "Open URL" action. Each item's `arg` is the
    console URL, so set the Open URL action to {query}.
  - Refresh the cache periodically with a separate keyword running `--refresh`.

--------------------------------------------------------------------------------
RAYCAST (Script Command)
--------------------------------------------------------------------------------
Copy or symlink this file into your Raycast scripts directory. The metadata block
at the top of this file makes it a valid Raycast command (compact mode). Raycast
passes the search text as argument1, and matching agents are listed in the toast.
To make Raycast open the best match directly, add a second shell-type script
command that runs: python3 /path/to/bedrock_agents.py --raycast "$1"

--------------------------------------------------------------------------------
PLAIN CLI
--------------------------------------------------------------------------------
    python3 bedrock_agents.py <query>          # list matches
    python3 bedrock_agents.py --open <agentId> # open agent in default browser
    python3 bedrock_agents.py --refresh        # repopulate cache from AWS
    python3 bedrock_agents.py --raycast <query># open best match (Raycast mode)

Environment: AWS_REGION (or AWS_DEFAULT_REGION) and AWS_PROFILE are honoured via the
default boto3 credential chain.
"""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone


def init_db(conn: sqlite3.Connection) -> None:
    """Create the agents and aliases cache tables if they do not already exist."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS agents (
            agent_id     TEXT PRIMARY KEY,
            agent_name   TEXT NOT NULL,
            agent_status TEXT,
            region       TEXT NOT NULL,
            updated_at   TEXT
        );
        CREATE TABLE IF NOT EXISTS aliases (
            agent_id   TEXT NOT NULL,
            alias_id   TEXT NOT NULL,
            alias_name TEXT,
            PRIMARY KEY (agent_id, alias_id)
        );
        """
    )
    conn.commit()


MAX_PAGES = 1000


def _paginate(fn, key: str, **kwargs) -> list:
    """Collect all items from a boto3-style paginated `nextToken` list call.

    Bounded by MAX_PAGES so a broken/looping token can never spin forever.
    """
    items = []
    token = None
    for _ in range(MAX_PAGES):
        params = dict(kwargs)
        if token:
            params["nextToken"] = token
        response = fn(**params)
        items.extend(response.get(key, []))
        token = response.get("nextToken")
        if not token:
            break
    return items


def refresh(conn: sqlite3.Connection, client, region: str) -> int:
    """Pull every Bedrock agent and its aliases from AWS into the local cache.

    `client` is a boto3 `bedrock-agent` client. Returns the number of agents cached.
    """
    summaries = _paginate(client.list_agents, "agentSummaries")
    agents = []
    for summary in summaries:
        agent_id = summary["agentId"]
        alias_summaries = _paginate(
            client.list_agent_aliases, "agentAliasSummaries", agentId=agent_id
        )
        agents.append(
            {
                "agentId": agent_id,
                "agentName": summary.get("agentName", agent_id),
                "agentStatus": summary.get("agentStatus"),
                "aliases": alias_summaries,
            }
        )
    upsert_agents(conn, region, agents)
    return len(agents)


def upsert_agents(conn: sqlite3.Connection, region: str, agents: list) -> None:
    """Insert or update the cached agents (and their aliases) for a region."""
    now = datetime.now(timezone.utc).isoformat()
    for agent in agents:
        agent_id = agent["agentId"]
        conn.execute(
            """
            INSERT INTO agents (agent_id, agent_name, agent_status, region, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(agent_id) DO UPDATE SET
                agent_name = excluded.agent_name,
                agent_status = excluded.agent_status,
                region = excluded.region,
                updated_at = excluded.updated_at
            """,
            (agent_id, agent["agentName"], agent.get("agentStatus"), region, now),
        )
        conn.execute("DELETE FROM aliases WHERE agent_id = ?", (agent_id,))
        for alias in agent.get("aliases", []):
            conn.execute(
                "INSERT INTO aliases (agent_id, alias_id, alias_name) VALUES (?, ?, ?)",
                (agent_id, alias["agentAliasId"], alias.get("agentAliasName")),
            )
    conn.commit()


def _aliases_for(conn: sqlite3.Connection, agent_id: str) -> list:
    rows = conn.execute(
        "SELECT alias_id, alias_name FROM aliases WHERE agent_id = ? ORDER BY alias_name",
        (agent_id,),
    ).fetchall()
    return [{"alias_id": row[0], "alias_name": row[1]} for row in rows]


def search(conn: sqlite3.Connection, query: str) -> list:
    """Find cached agents matching a query against name, id, alias name or alias id.

    Matching is a case-insensitive substring. An empty query returns all agents.
    """
    pattern = f"%{(query or '').strip().lower()}%"
    rows = conn.execute(
        """
        SELECT DISTINCT a.agent_id, a.agent_name, a.agent_status, a.region
        FROM agents a
        LEFT JOIN aliases al ON al.agent_id = a.agent_id
        WHERE ? = ''
           OR LOWER(a.agent_name) LIKE ?
           OR LOWER(a.agent_id) LIKE ?
           OR LOWER(COALESCE(al.alias_name, '')) LIKE ?
           OR LOWER(COALESCE(al.alias_id, '')) LIKE ?
        ORDER BY a.agent_name
        """,
        ((query or "").strip(), pattern, pattern, pattern, pattern),
    ).fetchall()
    return [
        {
            "agent_id": row[0],
            "agent_name": row[1],
            "agent_status": row[2],
            "region": row[3],
            "aliases": _aliases_for(conn, row[0]),
        }
        for row in rows
    ]


def console_url(region: str, agent_id: str) -> str:
    """Build the AWS console URL for a Bedrock agent's detail page."""
    return (
        f"https://{region}.console.aws.amazon.com/bedrock/home"
        f"?region={region}#/agents/{agent_id}"
    )


def _alfred_subtitle(result: dict) -> str:
    parts = [result["agent_id"], result.get("region", "")]
    status = result.get("agent_status")
    if status:
        parts.append(status)
    alias_names = [a["alias_name"] for a in result.get("aliases", []) if a.get("alias_name")]
    if alias_names:
        parts.append("aliases: " + ", ".join(alias_names))
    return "  ·  ".join(part for part in parts if part)


def format_alfred(results: list) -> str:
    """Render search results as an Alfred Script Filter JSON document."""
    if not results:
        placeholder = {
            "title": "No matching Bedrock agents",
            "subtitle": "Try a different search, or run --refresh to update the cache",
            "valid": False,
        }
        return json.dumps({"items": [placeholder]})

    items = []
    for result in results:
        url = console_url(result["region"], result["agent_id"])
        items.append(
            {
                "uid": result["agent_id"],
                "title": result["agent_name"],
                "subtitle": _alfred_subtitle(result),
                "arg": url,
                "match": " ".join(
                    [result["agent_name"], result["agent_id"]]
                    + [a.get("alias_name") or "" for a in result.get("aliases", [])]
                ),
                "valid": True,
                "text": {"copy": url, "largetype": url},
            }
        )
    return json.dumps({"items": items})


def default_db_path() -> str:
    """Path to the SQLite cache that ships alongside this script."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "bedrock_agents.db")


def resolve_region() -> str:
    """Region for AWS calls, from the standard env vars (default us-east-1)."""
    return os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"


def _make_client(region: str):
    """Build a boto3 bedrock-agent client (boto3 imported lazily)."""
    import boto3

    return boto3.client("bedrock-agent", region_name=region)


def _open_url(url: str) -> None:
    """Open a URL with the macOS `open` command (uses the default browser)."""
    subprocess.run(["open", url], check=False)


def _open_agent(conn: sqlite3.Connection, agent_id: str, open_url) -> None:
    row = conn.execute(
        "SELECT region FROM agents WHERE agent_id = ?", (agent_id,)
    ).fetchone()
    if row is None:
        print(f"No cached agent with id {agent_id}. Run --refresh first.", file=sys.stderr)
        return
    open_url(console_url(row[0], agent_id))


def _open_best_match(results: list, open_url) -> None:
    if not results:
        print("No matching Bedrock agents")
        return
    best = results[0]
    open_url(console_url(best["region"], best["agent_id"]))
    print(f"Opening {best['agent_name']}")


def _print_plain(results: list) -> None:
    if not results:
        print("No matching Bedrock agents")
        return
    for result in results:
        print(f"{result['agent_name']}  [{result['agent_id']}]  {result['region']}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Search AWS Bedrock agents and open one in the console.")
    parser.add_argument("query", nargs="?", default="", help="search text (name / id / alias)")
    parser.add_argument("--refresh", action="store_true", help="repopulate the cache from AWS")
    parser.add_argument("--alfred", action="store_true", help="emit Alfred Script Filter JSON")
    parser.add_argument("--raycast", action="store_true", help="open the best match (Raycast mode)")
    parser.add_argument("--open", dest="open_agent_id", metavar="AGENT_ID", help="open an agent by id")
    return parser


def main(argv, *, db_path=None, open_url=None, make_client=None) -> None:
    """CLI / launcher entry point. Dispatches by flag; searching reads the local cache."""
    args = _build_parser().parse_args(argv)
    open_url = open_url or _open_url
    db_path = db_path or default_db_path()

    conn = sqlite3.connect(db_path)
    try:
        init_db(conn)
        if args.refresh:
            region = resolve_region()
            client = (make_client or _make_client)(region)
            count = refresh(conn, client, region)
            print(f"Refreshed {count} agents into {db_path}")
            return
        if args.open_agent_id:
            _open_agent(conn, args.open_agent_id, open_url)
            return
        results = search(conn, args.query)
        if args.alfred:
            print(format_alfred(results))
            return
        if args.raycast:
            _open_best_match(results, open_url)
            return
        _print_plain(results)
    finally:
        conn.close()


if __name__ == "__main__":
    main(sys.argv[1:])
