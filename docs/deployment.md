# Deployment

The web app runs online at <https://destest-web-app.cloud.run/>. This page explains how it
is built and kept up to date. It describes the method only: project names, account names
and other identifiers of the cloud setup are kept out of this public repository.

## In short

```text
merge into main  ->  Cloud Build trigger  ->  docker build (Dockerfile)  ->  new Cloud Run revision
```

Every merge into the `main` branch on GitHub rebuilds the container image and deploys it
to [Google Cloud Run](https://cloud.google.com/run). Nobody deploys by hand: what is on
`main` is what runs online, usually a few minutes after the merge.

## The workflow

1. **Work on `dev`.** Changes are made and committed on the `dev` branch. The checks run
   locally before each commit (`uv run pre-commit run --all-files`: Ruff, mypy, result
   files) and on GitHub for each push (CI: tests on Python 3.11 to 3.14, docs build).
2. **Pull request `dev` -> `main`.** `main` is protected: changes arrive only through a pull
   request whose checks pass.
3. **Automatic build and deployment.** The merge starts a Cloud Build trigger connected to
   the GitHub repository (branch `^main$`). It builds the image from the `Dockerfile` at
   the root of the repository and deploys it as a new revision of the Cloud Run service.
   Cloud Run then sends the traffic to the new revision. If the build fails, the previous
   revision keeps running.
4. **Bring `dev` back in line** after the merge:

    ```bash
    git checkout main
    git pull
    git checkout dev
    git merge main
    git push
    ```

## The container image

The `Dockerfile` builds a small image with only what the app needs:

- Python 3.13 (slim image) and [uv](https://docs.astral.sh/uv/), at the version of the lock
  file;
- the `destest` package with its own dependencies and the `web` dependency group only
  (Dash, gunicorn). The `dev` and `docs` groups (tests, linters, MkDocs, the reference
  packages of the metric tests) are not installed;
- the `Result data/` folder, so the submissions are part of the image;
- the web server: gunicorn serving `destest.webapp.app:server` on the port given by Cloud
  Run (`$PORT`, 8080 by default), one worker with 8 threads.

`.dockerignore` keeps the tests, scripts, docs and local tool folders out of the image.

To build and run the same image on your own computer (with Docker installed):

```bash
docker build -t destest-web .
docker run -p 8080:8080 destest-web        # http://localhost:8080
```

| Variable | Default | Purpose |
|---|---|---|
| `DESTEST_RESULTS` | `/app/Result data` (in the image) | folder with one sub-folder per CME |
| `PORT` | `8080` | port of the web server (set by Cloud Run) |

## The Cloud Run service

- **Access:** public, no sign-in needed to view the app.
- **Scaling:** from 0 to a few instances. With no visitor, no instance runs; the first
  visit then starts one, so the first page can take a few seconds to load.
- **Resources:** 1 CPU and 1 GiB of memory per instance (the dashboards keep the loaded
  submissions in memory).
- **Accounts:** the service runs under its own service account with no project roles; the
  build runs under a separate build account allowed to deploy that service. No secret,
  storage bucket or environment variable is needed besides those above.

## Adding or updating results online

The submissions are inside the image, so new or corrected result files reach the live app
like any other change: add them to `Result data/<CME>/` on `dev` (checked by
`uv run destest check "Result data"` and the pre-commit hook), then merge into `main`.

## Setting up a similar deployment

To deploy a copy of the app elsewhere (another cloud project, another Docker host):

1. Build the image from the `Dockerfile` (any container platform runs it; nothing in it is
   specific to Google Cloud).
2. On Google Cloud Run: create a service from the repository with continuous deployment
   ("Deploy continuously from a repository", build type Dockerfile, branch `main`), port
   8080, public access, request-based billing, minimum 0 instances. Give the service and
   the build their own service accounts with only the roles they need (the build account:
   deploy to Cloud Run, write to Artifact Registry, write logs, and act as the service's
   account).
3. Elsewhere: run the image with `PORT` set if the platform needs another port, and mount
   a results folder with `DESTEST_RESULTS` pointing to it if the results should be updated
   without a rebuild.
