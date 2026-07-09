#!/usr/bin/env bash
# Configure AWS CLI with credentials pulled from 1Password.
#
# Reads an access-key item from 1Password and writes it into ~/.aws/credentials
# via `aws configure set`. Run this to refresh the creds that `--refresh` uses.

set -e

# 1Password account + item to read the AWS key from. Override via the
# environment (export OP_ITEM=... / OP_ACCOUNT=...) to match your own vault.
OP_ACCOUNT="${OP_ACCOUNT:-my.1password.com}"
OP_ITEM="${OP_ITEM:-Forsyte - AWS Rich Ellison Keys}"
DEFAULT_REGION="${1:-us-east-1}"
DEFAULT_OUTPUT="${2:-json}"

echo "🔐 Loading AWS credentials from 1Password..."

ACCESS_KEY=$(op item get "$OP_ITEM" --account "$OP_ACCOUNT" --fields label="AWS Access key" --reveal 2>/dev/null || \
             op item get "$OP_ITEM" --account "$OP_ACCOUNT" --fields label="Access Key ID" --reveal 2>/dev/null || \
             op item get "$OP_ITEM" --account "$OP_ACCOUNT" --fields label="username" --reveal)

SECRET_KEY=$(op item get "$OP_ITEM" --account "$OP_ACCOUNT" --fields label="AWS Secret access key" --reveal 2>/dev/null || \
             op item get "$OP_ITEM" --account "$OP_ACCOUNT" --fields label="Secret Access Key" --reveal 2>/dev/null || \
             op item get "$OP_ITEM" --account "$OP_ACCOUNT" --fields label="password" --reveal)

if [ -z "$ACCESS_KEY" ] || [ -z "$SECRET_KEY" ]; then
    echo "❌ Failed to retrieve credentials from 1Password"
    exit 1
fi

echo "✅ Credentials retrieved from 1Password"
echo "⚙️  Configuring AWS CLI..."

aws configure set aws_access_key_id "$ACCESS_KEY"
aws configure set aws_secret_access_key "$SECRET_KEY"
aws configure set region "$DEFAULT_REGION"
aws configure set output "$DEFAULT_OUTPUT"

echo "✅ AWS CLI configured successfully!"
echo ""
echo "Default region: $DEFAULT_REGION"
echo "Default output: $DEFAULT_OUTPUT"
