#!/bin/sh
# Commits what has changed in a folder, for the workflow:
#
#   ./commit.sh MESSAGE FOLDER
#
# Through GitHub's API, as it signs what is committed there. GH_REPO is the repository.
set -eu
message=$1 folder=$2
git add --intent-to-add -- "$folder"
additions=$(git diff --name-only -- "$folder" | while read -r file; do
    base64 < "$file" | tr -d '\n' | jq --raw-input --arg path "$file" '{path: $path, contents: .}'
done | jq --slurp .)
[ "$additions" != "[]" ] || exit 0
jq --null-input --argjson additions "$additions" --arg repository "$GH_REPO" --arg head "$(git rev-parse HEAD)" --arg message "$message" '{
    query: "mutation($input: CreateCommitOnBranchInput!) { createCommitOnBranch(input: $input) { commit { url } } }",
    variables: {input: {
        branch: {repositoryNameWithOwner: $repository, branchName: "master"},
        expectedHeadOid: $head, message: {headline: $message}, fileChanges: {additions: $additions}
    }}
}' | gh api graphql --input - --jq .data.createCommitOnBranch.commit.url
