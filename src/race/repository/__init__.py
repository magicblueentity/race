"""Repository package re-exports."""
from race.repository.discovery import (
    classify_file,
    detect_language,
    detect_project_types,
    find_repo_root,
    git_head,
    git_worktrees,
    iter_repo_files,
)
from race.repository.indexer import index_repository, load_records, lookup_symbol, read_snippet

__all__ = ["find_repo_root", "git_worktrees", "git_head", "detect_project_types",
           "detect_language", "classify_file", "iter_repo_files",
           "index_repository", "load_records", "lookup_symbol", "read_snippet"]
