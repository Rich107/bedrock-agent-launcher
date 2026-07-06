# Bedrock Agent Launcher — task orchestration.
#
# Thin wrapper only: every recipe delegates to a worker
# (bedrock_agents.py, pytest, or pip3). No logic lives here.

# Interpreter + script paths (override on the command line if needed).
python := "python3"
script := "bedrock_agents.py"
scripts_dir := justfile_directory() + "/scripts"

# Region for all AWS-touching recipes; honours AWS_REGION from the environment,
# else defaults to eu-west-2. Exported so refresh / aws-configure / whoami inherit it.
export AWS_REGION := env_var_or_default("AWS_REGION", "eu-west-2")

# List available recipes.
default:
    @just --list

# Install the only runtime dependency (needed for `refresh`).
deps:
    pip3 install boto3

# Pull AWS creds from 1Password into ~/.aws (run before `refresh`).
aws-configure region=AWS_REGION output="json":
    @{{scripts_dir}}/aws-configure.sh {{region}} {{output}}

# Verify the configured AWS credentials (who am I?).
whoami:
    aws sts get-caller-identity

# Rebuild the local cache from AWS (the only command that hits AWS).
refresh:
    {{python}} {{script}} --refresh

# Interactive fzf picker (seeded with optional query); opens the chosen agent.
search query="":
    @{{scripts_dir}}/search.sh "{{query}}"

# Plain, non-interactive list of matching agents. Empty query lists all.
list query="":
    {{python}} {{script}} "{{query}}"

# Open an agent in the browser by its id.
open agent_id:
    {{python}} {{script}} --open {{agent_id}}

# Open the single best match (Raycast mode).
raycast query="":
    {{python}} {{script}} --raycast "{{query}}"

# Emit Alfred Script Filter JSON for a query.
alfred query="":
    {{python}} {{script}} --alfred "{{query}}"

# Run the unit test suite (no network / browser).
test:
    {{python}} -m pytest
