# HarborForge Live

A web front for HarborForge: browse the five generated Harbor tasks and grade any
solution live with each task's exact contract (pass_to_pass over all 2,459 Click
regression nodes, fail_to_pass over the feature tests, same reward formula as
`tests/grade.py`). Runs without Docker by applying the patch to a fresh copy of
the pinned Click 8.5.1 tree with the task's offline `git apply` shim.

Run locally:

```bash
pip install -r web/requirements.txt
cd web && uvicorn server:app --port 7860
```

Or with Docker from the repo root:

```bash
docker build -f web/Dockerfile -t harborforge-live .
docker run -p 7860:7860 harborforge-live
```
