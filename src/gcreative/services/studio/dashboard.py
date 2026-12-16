import base64
import re
import tempfile

from gcreative import paths
from gcreative.errors import GCreativeError

from . import playground
from .library import clean, display_name, pages, resource, rows
from .protocol import field, guard


def project(value):
    return resource(value, "projects")


def money(value):
    if not value:
        return None
    return {"currency": field(value, 0), "units": field(value, 1, "0"), "nanos": field(value, 2, 0)}


def limit(row):
    return {
        "project": field(row, 0),
        "limit": money(field(row, 1)),
        "usage": money(field(row, 2)),
        "additional_amount": money(field(row, 3)),
    }


def billing(row):
    return {
        "account": field(row, 0),
        "display_name": clean(field(row, 1)),
        "currency": field(row, 2),
        "tier": field(row, 3),
        "amount": field(row, 6),
    }


def dataset(row):
    if not field(row, 0):
        raise GCreativeError("No dataset returned.")
    return {
        "dataset": row[0],
        "name": clean(field(row, 1)),
        "turns": field(row, 2, []),
        "created": field(row, 3),
        "sharing": bool(field(row, 4)),
        "description": clean(field(row, 5)),
    }


def number(value):
    if isinstance(value, (int, float)) or (isinstance(value, str) and re.fullmatch(r"-?\d+(\.\d+)?", value)):
        return value


class Dashboard:
    def project_list(self) -> list:
        """List imported projects, IDs, tier and billing links. Read only, no arguments or credits."""
        names = [r[0] for r in rows(self._call("ListImportedProjects"), 4) if field(r, 0)]
        if not names:
            return []
        return [
            {
                "project": field(r, 0),
                "project_id": field(r, 1),
                "name": clean(field(r, 2)),
                "billing_account": field(field(r, 3), 0),
                "tier": field(r, 5),
                "created": field(r, 8),
            }
            for r in pages(self._call, "ListCloudProjects", [None, None, None, 1, None, names], 1)
        ]

    def project_default(self) -> dict:
        """Read the default Studio project. No arguments, settings changes or credits."""
        row = field(field(self._call("GetDefaultCloudProject"), 1), 0)
        return {"project": field(row, 0), "project_id": field(row, 1)}

    def key_list(self) -> list:
        """List only display names and project references via Studio's browser. No arguments or credits."""
        return playground.dashboard(self.profile, "ListCloudApiKeys")

    def key_names(self, project_id: str, uids: list[str]) -> list:
        """Resolve existing key UIDs to display names for a project. No key values or credits."""
        if not uids or not all(re.fullmatch(r"[\w-]{1,128}", v) and clean(v) == v for v in uids):
            raise GCreativeError("Supply key UIDs, never credentials.")
        name = project(project_id)
        return [
            {"project": name, "name": clean(field(r, 1))}
            for r in rows(self._call("FetchApiKeyNames", [name, uids, False]))
        ]

    def project_tier(self, project_id: str) -> dict:
        """Look up a project's quota tier by project resource name. No credits."""
        return {"tier": field(self._call("GetCloudProjectQuotaTier", [project(project_id)]), 0)}

    def project_limit(self, project_id: str) -> dict:
        """Read the usage limit and money fields for one project. No credits."""
        return limit(self._call("GetProjectUsageLimit", [project(project_id)]))

    def project_limits(self, project_ids: list[str]) -> list:
        """Batch read usage limits by project resource names. No credits."""
        return [
            limit(r)
            for r in rows(self._call("BatchGetProjectUsageLimits", [[project(p) for p in project_ids]]))
        ]

    def project_rates(self, project_id: str, model: str = "") -> list:
        """List model rate limits by project and optional model substring. No credits."""
        return [
            {
                "model": field(r, 0),
                "tier": field(r, 1),
                "metric": field(r, 2),
                "window": field(r, 3),
                "value": number(field(field(r, 4), 0)),
                "group": field(r, 5),
                "model_id": field(r, 7),
            }
            for r in rows(self._call("ListModelRateLimits", [project(project_id)]))
            if model in field(r, 0, "") or model in field(r, 7, "")
        ]

    def quota_models(self) -> list:
        """List quota model names and available metrics. No arguments or credits."""
        return [
            {
                "model": field(r, 0),
                "group": field(r, 2),
                "label": field(r, 3),
                "model_id": field(r, 6),
                "metrics": [
                    {"name": field(m, 0), "metrics": field(m, 1, []), "tiers": field(m, 2, [])}
                    for m in rows(r, 4)
                ],
            }
            for r in rows(self._call("ListQuotaModels"))
        ]

    def usage_metrics(
        self,
        project_id: str,
        metric: int = 1,
        period: int = 3,
        aggregation: int = 2,
        timezone_minutes: int = -480,
    ) -> dict:
        """Read Studio metric time series by project, metric enum and dashboard period. No credits."""
        if aggregation not in (1, 2) or not -840 <= timezone_minutes <= 840 or not 1 <= metric <= 22:
            raise GCreativeError("Use aggregation 1/2, a valid UTC offset and metric 1-22.")
        special = metric in (14, 15, 16, 17)
        args = (
            [None] * 4
            + [
                period,
                None,
                aggregation,
                project(project_id),
                3 if special else 2 if aggregation == 1 else None,
                [30] if special else [20, 30],
                [metric],
            ]
            + [None] * 5
            + [timezone_minutes]
        )
        data = self._call("FetchMetricTimeSeries", args)
        return {
            "metric": metric,
            "start": field(data, 1),
            "end": field(data, 2),
            "interval": field(data, 3),
            "series": [
                {
                    "model": field(r, 1),
                    "method": field(r, 3),
                    "service": field(r, 5),
                    "model_id": field(r, 6),
                    "points": [
                        {
                            "time": field(pt, 0),
                            "value": number(field(field(pt, 1), 0, field(field(pt, 1), 1))),
                        }
                        for pt in rows(r)
                    ],
                }
                for r in rows(data)
            ],
        }

    def billing_list(self) -> list:
        """Read linked billing account summaries. No arguments, billing changes or credits."""
        return [billing(r) for r in rows(self._call("ListBillingAccounts"))]

    def billing_get(self, account: str) -> dict:
        """Read one billingAccounts/ID from billing list. No billing changes or credits."""
        return billing(self._call("GetBillingAccount", [resource(account, "billingAccounts")]))

    def billing_credits(self, projects: list[str]) -> list:
        """Read credits for project resource names. No claims, purchases or credits spent."""
        return [
            {"project": field(r, 0), "credit": money(field(r, 1))}
            for r in rows(self._call("BatchGetCredits", [[project(p) for p in projects]]))
        ]

    def account_status(self) -> dict:
        """Read Studio benefit tier and restrictions. No arguments, claims or credits."""
        tier = self._call("GetAiStudioBenefitTier")
        restrictions = self._call("GetUserRestrictions")
        return {
            "benefit_tier": field(tier, 0),
            "restriction_code": field(restrictions, 1),
            "flags": field(restrictions, 2, []),
        }

    def service_incidents(self) -> list:
        """List service status incidents and severity codes. No arguments or credits."""
        return [
            {"id": field(r, 0), "title": clean(field(r, 1)), "state": field(r, 2), "severity": field(r, 4)}
            for r in rows(field(self._call("ListIncidentsHistory"), 0))
        ]

    def trace_status(self, project_id: str) -> dict:
        """Read trace logging state and preset by project. Never enables logging. No credits."""
        data = self._call("GetTracesLoggingStatus", [project(project_id), ""])
        preset = field(data, 0)
        return {
            "enabled": bool(field(data, 1)),
            "preset": field(preset, 0),
            "label": clean(field(preset, 1)),
            "state": field(data, 2),
        }

    def log_functions(self, project_id: str) -> list:
        """List logged function names by project ID. No payloads or credits."""
        return [clean(v) for v in field(self._call("ListFunctionNames", [project(project_id)]), 0, [])]

    def log_list(self) -> list:
        """Read log metadata on the current dashboard via browser if already enabled. No arguments or credits."""
        return playground.dashboard(self.profile, "ListSessionTurns")

    def log_count(self, project_id: str, filter: str = "") -> dict:
        """Count existing session turns by project and optional Studio filter. No credits."""
        data = self._call("CountSessionTurns", [project(project_id), filter])
        return {"count": number(field(data, 0, 0))}

    def log_get(self, project_id: str, turn_id: str) -> dict:
        """Read a log by resource name and project. Only ID, time and model are returned. No credits."""
        return playground.log_info(self._call("GetSessionTurn", [turn_id, project(project_id)]))

    def dataset_list(self, project_id: str) -> list:
        """List existing datasets for a project. No sharing, logging changes or credits."""
        return [dataset(r) for r in pages(self._call, "ListDatasets", [project(project_id)], 2)]

    def dataset_get(self, project_id: str, dataset_id: str) -> dict:
        """Read a dataset by project and dataset ID. No credits."""
        return dataset(self._call("GetDataset", [resource(dataset_id, "datasets"), project(project_id)]))

    def dataset_create(self, project_id: str, name: str) -> dict:
        """Create an empty private dataset in a free-tier project. No logs shared or credits spent."""
        if self.project_tier(project_id)["tier"] != 20:
            raise GCreativeError("Dataset creation requires a free-tier project.")
        return dataset(
            self._call("CreateDataset", [project(project_id), [None, display_name(name), [], None, False]])
        )

    def dataset_delete(self, project_id: str, dataset_id: str, confirm: str) -> dict:
        """Delete a private dataset. Repeat datasets/ID in confirm. No undo command is available. No credits."""
        name = resource(dataset_id, "datasets")
        guard(confirm, name)
        item = self.dataset_get(project_id, name)
        if item["dataset"] != name or item["sharing"]:
            raise GCreativeError("Expected a matching private dataset.")
        self._call("DeleteDataset", [name, project(project_id)])
        return {"deleted": name}

    def dataset_export(self, project_id: str, dataset_id: str, format: str = "jsonl") -> dict:
        """Export a dataset by project and ID to local JSONL or CSV. May contain private logs. No credits."""
        if format not in ("jsonl", "csv"):
            raise GCreativeError("Choose jsonl or csv.")
        name = resource(dataset_id, "datasets")
        data = self._call(
            "ExportDataset", [project(project_id), "dataset_id=" + name, "", 2 if format == "jsonl" else 1]
        )
        try:
            content = base64.b64decode(field(data, 0), altchars=b"-_", validate=True)
            text = content.decode("utf-8")
        except (ValueError, TypeError):
            raise GCreativeError("Invalid dataset file.") from None
        if clean(text) != text or re.search(
            r'(?i)authorization|(?:access|refresh|api)[_-]?(?:key|token)|cookie[":]', text
        ):
            raise GCreativeError("Export withheld because it may contain credentials.")
        with tempfile.NamedTemporaryFile(
            dir=paths.downloads_dir(), prefix="studio-", suffix="." + format, delete=False
        ) as out:
            out.write(content)
        return {"path": out.name, "bytes": len(content)}
