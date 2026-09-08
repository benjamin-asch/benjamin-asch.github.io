#!/usr/bin/env python3
"""Merge an incremental QuantumPubs dataset into the website dataset.

Example:
    python3 merge_quantum_datasets.py \
      --existing data.json \
      --updates fresh-2025-2026.json \
      --output data.json \
      --output-js data.js

The builder produces a complete-looking dataset even for a restricted year
range.  This script merges that partial result into the historical dataset so
older publications are not discarded.
"""

import argparse
import html
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Dict, Iterable, Tuple


def load_dataset(path: Path) -> Dict[str, Any]:
    with path.open(encoding="utf-8") as source:
        data = json.load(source)
    required = {"venues", "institutions", "authors"}
    if not isinstance(data, dict) or not required.issubset(data):
        raise ValueError(f"{path} is not a QuantumPubs dataset")
    return data


def publication_key(publication: Dict[str, Any]) -> Tuple[Any, str, str]:
    """Return a stable identity even when harmless title formatting differs."""
    title = " ".join(html.unescape(str(publication.get("title", ""))).split()).casefold()
    return publication.get("year"), str(publication.get("venue", "")), title


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as temporary:
        temporary.write(content)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, path)


def merge_datasets(existing: Dict[str, Any], updates: Dict[str, Any]) -> Dict[str, Any]:
    venues = []
    seen_venues = set()
    for venue in list(existing["venues"]) + list(updates["venues"]):
        code = venue.get("code")
        if code and code not in seen_venues:
            venues.append({"code": code, "name": venue.get("name", code)})
            seen_venues.add(code)

    # Dataset-specific inst IDs are assigned afresh on each build, so match by
    # institution metadata instead of reusing those IDs.
    institutions: Dict[Tuple[str, str], Dict[str, str]] = {}
    author_publications: Dict[Tuple[str, Tuple[str, str]], Dict[Tuple[Any, str, str], Dict[str, Any]]] = {}

    def absorb(dataset: Dict[str, Any]) -> None:
        source_institutions = dataset["institutions"]
        for author in dataset["authors"]:
            source_institution = source_institutions.get(author.get("institution"))
            if not source_institution:
                continue
            institution_key = (
                str(source_institution.get("name", "Unknown institution")),
                str(source_institution.get("region", "Other")),
            )
            institutions[institution_key] = {
                "name": institution_key[0],
                "region": institution_key[1],
            }
            author_key = (str(author.get("name", "Unknown")), institution_key)
            publications = author_publications.setdefault(author_key, {})
            for publication in author.get("publications", []):
                if not isinstance(publication, dict):
                    continue
                key = publication_key(publication)
                publications.setdefault(
                    key,
                    {
                        "year": publication.get("year"),
                        "venue": publication.get("venue"),
                        "title": publication.get("title", "(untitled)"),
                    },
                )

    absorb(existing)
    absorb(updates)

    sorted_institutions = sorted(institutions)
    institution_ids = {institution: f"inst{index}" for index, institution in enumerate(sorted_institutions)}
    institutions_out = {
        institution_ids[institution]: institutions[institution] for institution in sorted_institutions
    }

    authors = []
    for (name, institution), publications in sorted(
        author_publications.items(), key=lambda item: (item[0][1], item[0][0])
    ):
        authors.append(
            {
                "name": name,
                "institution": institution_ids[institution],
                "publications": sorted(
                    publications.values(),
                    key=lambda publication: (
                        publication.get("year") or 0,
                        publication.get("venue") or "",
                        publication.get("title") or "",
                    ),
                ),
            }
        )

    return {"venues": venues, "institutions": institutions_out, "authors": authors}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Merge an incremental QuantumPubs dataset.")
    parser.add_argument("--existing", type=Path, default=Path("data.json"))
    parser.add_argument("--updates", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("data.json"))
    parser.add_argument("--output-js", type=Path, default=Path("data.js"))
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    merged = merge_datasets(load_dataset(args.existing), load_dataset(args.updates))
    json_text = json.dumps(merged, ensure_ascii=False)
    atomic_write(args.output, json_text)
    atomic_write(args.output_js, f"window.dataset = {json_text};\n")
    publication_count = sum(len(author["publications"]) for author in merged["authors"])
    print(
        f"Merged {len(merged['venues'])} venues, {len(merged['institutions'])} institutions, "
        f"{len(merged['authors'])} author-institution records, and {publication_count} publications."
    )
    print(f"Wrote {args.output} and {args.output_js}")


if __name__ == "__main__":
    main()
