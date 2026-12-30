# Read every Pod list page before name adoption

* Status: proposed

## Context

* RunPod v2 list results are cursor-paginated. Pod names can repeat.

## Considered Options

* Stop on the first exact match. This reduces calls but can miss a duplicate.
* Scan every page before deciding whether a Pod can be adopted.

## Decision Outcome

* Follow opaque cursors through the paginated Pod list, including during
  create recovery. Fail on malformed pages or a repeated cursor.
* Keep exact-name matching and reject duplicates across pages. A saved ID
  still gives the controller a direct lookup.

## Links

* [RunPod list contract](https://docs.runpod.io/api-reference-v2/pods/list-pods)
