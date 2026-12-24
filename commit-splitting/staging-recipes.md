# Staging recipes

Non-interactive recipes for `commit-splitting`. Run them from the repository root and replace `<...>` placeholders.

## Snapshot the end state

Before the first commit, write the intended end state as a tree and keep it under a ref. Leave excluded files out of the `git add` pathspec.

```sh
TMP_IDX=$(mktemp); rm -f "$TMP_IDX"
git rev-parse -q --verify HEAD >/dev/null && GIT_INDEX_FILE="$TMP_IDX" git read-tree HEAD
GIT_INDEX_FILE="$TMP_IDX" git add -A -- <in-scope-paths>
TREE=$(GIT_INDEX_FILE="$TMP_IDX" git write-tree); rm -f "$TMP_IDX"
git update-ref refs/commit-splitting/backup "$(git commit-tree "$TREE" -m snapshot)"
```

After the last commit, confirm nothing was lost, then drop the ref:

```sh
git diff --exit-code refs/commit-splitting/backup HEAD && git update-ref -d refs/commit-splitting/backup
```

## Stage part of a file

Write the exact content the file should have after this commit, and stage it as a blob. The working tree keeps all changes. This works for any text: code, prose, config, data.

```sh
OID=$(git hash-object -w --path=<path> --stdin < <intermediate-content-file>)
git update-index --add --cacheinfo <mode>,"$OID",<path>
```

Take `<mode>` from `git ls-files -s -- <path>` (`100644` for a new, non-executable file).

When whole hunks belong to the commit, applying a reduced patch also works:

```sh
git apply --cached --recount <patch-with-selected-hunks>
```

## Commit a rename before its content edits

Stage the unchanged old content at the new path:

```sh
git update-index --add --cacheinfo <mode>,"$(git rev-parse HEAD:<old-path>)",<new-path>
git rm --cached -q -- <old-path>
```

The edited file stays in the working tree for a later commit.
