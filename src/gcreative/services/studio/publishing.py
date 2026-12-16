import os
import time

from gcreative.errors import GCreativeError

from .protocol import field, guard, hosted, safe_url


class Publishing:
    def github_auth(self) -> dict:
        """Check whether GitHub is connected. No arguments or credits. Does not start OAuth."""
        result = self._call("GetGitHubAuthStatus")
        return {"authenticated": field(result, 0) == 2, "scope_state": field(result, 1)}

    def github_repositories(self, search: str = "", page: int = 1) -> dict:
        """Browse a connected account's GitHub repositories with optional search and page. No credits."""
        result = self._call("ListGitHubRepositories", [page, 30, search] if search else [page, 30])
        return {
            "repositories": [
                {"name": r[2], "description": field(r, 3), "public": bool(field(r, 6))}
                for r in field(result, 0, [])
            ],
            "has_more": bool(field(result, 1)),
            "total": field(result, 2),
        }

    def github_branches(self, repository: str) -> dict:
        """List up to 100 branch names for owner/repo. No Build credits."""
        result = self._call("ListGitHubBranches", [repository, 100])
        return {"branches": field(result, 0, []), "has_more": bool(field(result, 1))}

    def github_diff(self, app_id: str) -> list:
        """List staged file paths and change codes for a linked app ID. No Build credits."""
        result = self._call("ComputeStagedGitHubDiff", [None, None, None, [hosted(app_id)]])
        return [{"path": r[0], "change": field(r, 1)} for r in field(result, 0, [])]

    def github_delta(self, app_id: str) -> dict:
        """Read the commit delta for an app ID and its linked repository. No Build credits."""
        result = self._call("GetGitHubCommitDelta", [[hosted(app_id)]])
        return {"app_id": app_id, "commits": field(result, 0) if field(result, 1) else None}

    def github_message(self, app_id: str) -> dict:
        """Suggest a commit message for a linked app ID. May use generation quota. Does not push."""
        result = self._call("GenerateGitHubCommitMessage", [None, None, None, None, [hosted(app_id)]])
        return {"app_id": app_id, "message": field(result, 0)}

    def github_create(
        self, app_id: str, repository: str, description: str = "", public: bool = False, confirm: str = ""
    ) -> dict:
        """Create a private GitHub repository for the app. Setting public publishes the source.
        Repeat the repository name in confirm. No Build credits."""
        guard(confirm, repository)
        result = self._call(
            "CreateGitHubRepository", [repository, description, None, public, None, [hosted(app_id)]]
        )
        return {"repository": result[0], "public": field(result, 2), "description": field(result, 3)}

    def github_link(self, app_id: str, repository: str, confirm: str = "") -> dict:
        """Link an app to an existing owner/repo. Repeat repository in confirm. No Build credits."""
        guard(confirm, repository)
        self._call("LinkGitHubRepository", [[hosted(app_id)], repository])
        return {"app_id": app_id, "repository": repository}

    def github_status(self, app_id: str) -> dict:
        """Check GitHub synchronization by app ID. No Build credits."""
        result = self._call("CheckGitHubSyncStatus", [[hosted(app_id)]])
        return {"app_id": app_id, "scenario": field(result, 4), "last_sync": field(result, 3)}

    def github_push(self, app_id: str, message: str, confirm: str = "") -> dict:
        """Publish a commit to the linked GitHub repository. Supply a message and repeat app_id in confirm.
        No Build credits."""
        guard(confirm, hosted(app_id))
        self._call("PushNewCommit", [None, None, message, None, [app_id]])
        return {"pushed": app_id}

    def github_pull(self, app_id: str, confirm: str = "") -> dict:
        """Update app files from the linked GitHub repository. Repeat app_id in confirm. No Build credits."""
        guard(confirm, hosted(app_id))
        self._call("PullGitHubChanges", [[app_id]])
        return {"pulled": app_id}

    def deploy_start(
        self,
        app_id: str,
        project: str,
        service: str,
        region: str = "us-west1",
        update: bool = False,
        confirm: str = "",
    ) -> dict:
        """Publish or update a Cloud Run service. May incur charges. Repeat project/service in confirm."""
        guard(confirm, f"{project}/{service}")
        if not project or not service or project == "DEFAULT_GHP_PROJECT":
            raise GCreativeError("Use an existing project and a service name.")
        key = os.getenv("GCREATIVE_STUDIO_DEPLOY_KEY")
        settings = [key, hosted(app_id)]
        if key:
            info = self._call("GetAppletDeploymentInfo", [app_id, True])
            settings.extend([None, field(info, 1)])
        if update:
            self._call("UpdateCloudRunService", [project, region, service, None, settings])
        else:
            settings += [None] * (4 - len(settings))
            settings.append(False)
            result = self._call(
                "CreateCloudRunService", [project, None, service, None, None, None, None, settings, False]
            )
            project, region = field(result, 0, project), field(result, 1, region)
        return {"project": project, "region": region, "service": service}

    def deploy_status(self, project: str, region: str, service: str) -> dict:
        """Check Cloud Run by project, region and service. No Build credits. Hosting may incur charges."""
        result = self._call("CheckCloudRunService", [project, region, service])
        status = {1: "absent", 2: "running", 3: "failed", 4: "completed"}.get(field(result, 0), "unknown")
        if status == "completed" and field(result, 6) == 2:
            status = "running"
        return {
            "project": project,
            "region": region,
            "service": service,
            "status": status,
            "url": safe_url(field(result, 1)),
        }

    def deploy_wait(self, project: str, region: str, service: str, timeout: int = 300) -> dict:
        """Wait for a deployment by project, region and service. No Build credits. Hosting may incur charges."""
        deadline = time.monotonic() + timeout
        while True:
            result = self.deploy_status(project, region, service)
            if result["status"] in ("failed", "completed"):
                return result
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return {**result, "timed_out": True}
            time.sleep(min(2, remaining))
