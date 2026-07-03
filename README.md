# Bedrock Agent Launcher

Search your AWS Bedrock agents by **name, id, or alias** and open the one you pick in the AWS console — from [Alfred](https://www.alfredapp.com/), [Raycast](https://raycast.com/), or the terminal.

A single standalone Python script. No framework, no virtualenv, no build step.

---

## How it works

- Agents are cached locally in a **SQLite file** (`bedrock_agents.db`, created next to the script).
- **Searching reads the cache only** — instant, and needs no AWS credentials.
- **`--refresh`** is the only command that talks to AWS. It pages `ListAgents` + `ListAgentAliases` and rebuilds the cache.
- **Opening** runs the macOS `open` command on the agent's console URL, using your default browser. If you are not signed into the AWS console it redirects you to log in.

The cache is per-machine and git-ignored — run `--refresh` once on each machine (and whenever your agents change).

---

## Requirements

| Requirement | Notes                                                              |
| ----------- | ----------------------------------------------------------------- |
| macOS       | Uses the `open` command to launch the browser                     |
| Python 3    | Standard library only (`sqlite3`, `argparse`, `subprocess`, …)    |
| `boto3`     | Only needed for `--refresh`. Install with `pip3 install boto3`    |
| AWS creds   | Only needed for `--refresh`. Standard boto3 chain (see Config)    |

---

## First-time setup

```bash
cd ~/Projects/bedrock-agent-launcher

# One-off: pull your agents from AWS into the local cache
AWS_REGION=eu-west-2 python3 bedrock_agents.py --refresh
# → "Refreshed N agents into .../bedrock_agents.db"
```

Re-run `--refresh` whenever you add, rename, or remove agents.

---

## Usage

```bash
python3 bedrock_agents.py <query>            # list matches (name / id / alias)
python3 bedrock_agents.py --open <agentId>   # open that agent in your browser
python3 bedrock_agents.py --raycast <query>  # open the best match
python3 bedrock_agents.py --alfred <query>   # emit Alfred Script Filter JSON
python3 bedrock_agents.py --refresh          # rebuild the cache from AWS
python3 bedrock_agents.py --help
```

| Flag         | Behaviour                                                                 |
| ------------ | ------------------------------------------------------------------------- |
| *(none)*     | Print matching agents as a plain list                                     |
| `--open ID`  | Open the agent with that id in the default browser                        |
| `--raycast`  | Open the single best match (used by Raycast)                              |
| `--alfred`   | Print Alfred Script Filter JSON; each item's `arg` is the console URL     |
| `--refresh`  | Fetch every agent + its aliases from AWS and repopulate the cache         |

Search is a case-insensitive substring match against the agent **name**, **id**, **alias name**, and **alias id**. An empty query lists all cached agents.

---

## Config

Resolved via the standard boto3 credential chain — only used by `--refresh`.

| Variable                                | Purpose                                              |
| --------------------------------------- | ---------------------------------------------------- |
| `AWS_REGION` / `AWS_DEFAULT_REGION`     | Region to list agents from (defaults to `us-east-1`) |
| `AWS_PROFILE`                           | Named profile to use                                 |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_...`  | Explicit credentials, if you use them                |

> The console URL is region-specific. Refresh from the same region your agents live in, or the "open" link will point at the wrong region.

---

## Alfred setup

1. Alfred → **Preferences → Workflows → +** → *Blank Workflow*.
2. Add a **Script Filter** input:
   - **Keyword**: e.g. `bedrock` (with argument, *optional*).
   - **Language**: `/bin/bash`.
   - **Script**:
     ```bash
     python3 /Users/richard.ellison/Projects/bedrock-agent-launcher/bedrock_agents.py --alfred "$1"
     ```
3. Connect the Script Filter to an **Open URL** action, with the URL set to `{query}`
   (each result's `arg` is the agent's console URL).
4. *(Optional)* Add a second keyword (e.g. `bedrock-refresh`) running a **Run Script**:
   ```bash
   AWS_REGION=eu-west-2 python3 /Users/richard.ellison/Projects/bedrock-agent-launcher/bedrock_agents.py --refresh
   ```

Now type your keyword + part of an agent name/id/alias, hit ↵, and the console opens.

---

## Raycast setup

The script carries the Raycast metadata block at the top, so it works as a Raycast **Script Command**:

1. Raycast → **Extensions → Script Commands → Add Script Directory**, pointing at this folder
   (or symlink `bedrock_agents.py` into an existing script directory).
2. Run **Search Bedrock Agents** and type your query — matches are listed in compact mode.
3. *(Optional)* To make Raycast **open** the best match directly, add a shell-type script command that runs:
   ```bash
   python3 /Users/richard.ellison/Projects/bedrock-agent-launcher/bedrock_agents.py --raycast "$1"
   ```

---

## Tests

```bash
python3 -m pytest        # 16 unit tests, no network / browser
```

AWS and the browser are dependency-injected in the entry point, so the suite never hits the network or opens a window.

---

## Troubleshooting

| Symptom                                   | Fix                                                                       |
| ----------------------------------------- | ------------------------------------------------------------------------- |
| "No matching Bedrock agents"              | Run `--refresh` first; check you refreshed from the right `AWS_REGION`    |
| `--refresh` errors on `import boto3`      | `pip3 install boto3`                                                       |
| `--refresh` auth error                    | Check your AWS creds / `AWS_PROFILE`; the listing needs `bedrock-agent` read access |
| Opened console shows the wrong region     | Refresh from the region your agents live in                               |
| Browser doesn't open                      | Confirm `open <url>` works in your terminal                               |
