from gcreative.errors import GCreativeError

from .dashboard import project
from .library import clean, display_name, nonempty, pages, resource, rows
from .protocol import field, guard, hosted


def _agent(r):
    return {
        "id": field(r, 0),
        "resource": field(r, 25),
        "name": clean(field(r, 7)),
        "description": clean(field(r, 6)),
        "model": field(field(r, 11), 0),
    }


def _item(r):
    return {
        "item": field(r, 0),
        "type": field(r, 1),
        "title": clean(field(r, 2)),
        "created": field(r, 6),
        "modified": field(r, 7),
    }


def _space(r):
    if not field(r, 0):
        raise GCreativeError("Missing space ID.")
    return {
        "space": r[0],
        "title": clean(field(r, 1)),
        "description": clean(field(r, 2)),
        "created": field(r, 5),
        "modified": field(r, 6),
    }


def _trigger(r):
    return {
        "id": field(r, 0),
        "name": clean(field(r, 8)),
        "state": field(r, 6),
        "created": field(r, 4),
        "modified": field(r, 5),
        "agent": field(r, 23),
    }


def _template(r):
    return {
        "id": field(r, 0),
        "title": clean(field(r, 1)),
        "description": clean(field(r, 2)),
        "icon": field(r, 3),
        "model": field(r, 4),
    }


def _refs(data):
    return [{"id": clean(field(r, 0))} for r in data if isinstance(field(r, 0), str)]


class Workspace:
    def agent_templates(self) -> list:
        """List agent gallery templates and default models. No arguments or credits."""
        return [_template(r) for r in rows(self._call("ListAgentTemplates"))]

    def agent_template(self, template_id: str) -> dict:
        """Read a gallery template by ID, including its instructions. No credits."""
        row = field(self._call("GetAgentBuilderTemplate", [template_id]), 0)
        if not field(row, 0):
            raise GCreativeError("Template missing.")
        return {**_template(row), "instruction": clean(field(row, 5))}

    def connector_templates(self) -> list:
        """Read available connector names and descriptions. No credentials, connections or credits."""
        return [
            {"id": field(r, 0), "name": clean(field(r, 1)), "description": clean(field(r, 2))}
            for r in rows(self._call("ListConnectorTemplates"))
        ]

    def agent_list(self, project_id: str) -> list:
        """List agents in a project. No executions or credits."""
        return [_agent(r) for r in pages(self._call, "ListAgents", [20, None, project(project_id)], 1)]

    def agent_get(self, project_id: str, agent_id: str) -> dict:
        """Read agent metadata by project and agent name. No executions or credits."""
        return _agent(field(self._call("GetAgent", [resource(agent_id, "agents"), project(project_id)]), 0))

    def agent_create(self, project_id: str, name: str, instruction: str, model: str) -> dict:
        """Create an agent definition in a free-tier project. Does not run the agent or spend credits."""
        target = project(project_id)
        if self.project_tier(target)["tier"] != 20:
            raise GCreativeError("Agent creation requires a free-tier project.")
        definition = [
            None,
            resource(model, "models"),
            nonempty(instruction),
            None,
            None,
            None,
            None,
            display_name(name),
        ]
        agent = _agent(field(self._call("CreateAgent", [definition, target]), 0))
        if not agent["id"]:
            raise GCreativeError("Studio returned no agent ID.")
        return agent

    def agent_delete(self, project_id: str, agent_id: str, confirm: str) -> dict:
        """Delete an agent. Repeat its full bare ID in confirm. No undo command is available. No credits."""
        guard(confirm, agent_id)
        target = project(project_id)
        agent = self.agent_get(target, agent_id)
        if agent["id"] != agent_id:
            raise GCreativeError("Agent ID mismatch.")
        self._call("DeleteAgent", [resource(agent_id, "agents"), target])
        return {"deleted": agent_id}

    def environment_list(self, project_id: str) -> list:
        """List agent environment IDs by project. No environment changes or credits."""
        return _refs(pages(self._call, "ListEnvironments", [20, None, project(project_id)], 1))

    def conversation_list(self, project_id: str) -> list:
        """List conversation IDs for an agent project. No messages sent or credits."""
        return _refs(pages(self._call, "ListConversations", [project(project_id), 20], 2))

    def trigger_list(self, project_id: str, agent_id: str = "", filter: str = "") -> list:
        """List project triggers, optionally by agent and filter. No runs, schedules or credits."""
        args = [20, "", filter, project(project_id)]
        if agent_id:
            args.append(resource(agent_id, "agents"))
        return [_trigger(r) for r in pages(self._call, "ListTriggers", args, 1)]

    def trigger_get(self, project_id: str, trigger_id: str) -> dict:
        """Read trigger state by project and trigger ID. No runs or credits."""
        return _trigger(
            field(self._call("GetTrigger", [resource(trigger_id, "triggers"), project(project_id)]), 0)
        )

    def trigger_history(self, project_id: str, trigger_id: str, kind: str = "executions") -> list:
        """Read executions or deliveries by project and trigger ID. No runs or credits."""
        method = {"executions": "ListTriggerExecutions", "deliveries": "ListTriggerDeliveries"}.get(kind)
        if not method:
            raise GCreativeError("Choose executions or deliveries.")
        return _refs(
            pages(self._call, method, [resource(trigger_id, "triggers"), 20, "", "", project(project_id)], 2)
        )

    def applet_agents(self, app_id: str) -> list:
        """List existing applet agent IDs for a hosted app. No schedules or credits."""
        return _refs(rows(self._call("ListAppletAgents", [hosted(app_id)])))

    def applet_sessions(self, app_id: str) -> list:
        """List agent session IDs for a hosted app. No jobs or credits."""
        return _refs(rows(self._call("ListAppletAgentSessions", [hosted(app_id)])))

    def item_list(self, kind: int = 0, archived: bool = False) -> list:
        """Browse Studio items by kind enum (0 all, 1 conversation, 2 app). No credits."""
        return [_item(r) for r in pages(self._call, "ListItems", [50, None, kind, archived], 1)]

    def item_get(self, item_id: str) -> dict:
        """Read an item title and timestamps by items/ID. No credits."""
        return _item(field(self._call("GetItem", [resource(item_id, "items")]), 0))

    def space_list(self) -> list:
        """List Studio Spaces and descriptions. No arguments or credits."""
        return [_space(r) for r in pages(self._call, "ListSpaces", [50], 1)]

    def space_window(self, space_id: str) -> dict:
        """Read a Space and its visible items by spaces/ID. No credits."""
        data = self._call("GetSpaceWindow", [resource(space_id, "spaces")])
        return {"space": _space(field(data, 0)), "items": [_item(r) for r in rows(data, 1)]}

    def space_conversations(self, space_id: str) -> list:
        """List conversation IDs in one Space. No messages or credits."""
        return _refs(rows(self._call("ListSpaceConversations", [resource(space_id, "spaces")])))

    def space_create(self, name: str) -> dict:
        """Create an empty Space. No sharing or credits."""
        return _space(self._call("CreateSpace", [[None, display_name(name)]]))

    def space_delete(self, space_id: str, confirm: str) -> dict:
        """Delete a Space. Repeat spaces/ID in confirm. No undo command is available. No credits."""
        name = resource(space_id, "spaces")
        guard(confirm, name)
        if not any(r["space"] == name for r in self.space_list()):
            raise GCreativeError("Space is missing from Studio.")
        self._call("DeleteSpace", [name])
        return {"deleted": name}

    def eval_list(self, kind: str = "campaigns") -> list:
        """Read Eval resource IDs by kind, e.g. campaigns or tasks. Restricted accounts may refuse. No credits."""
        suffix = {
            "campaigns": "Campaigns",
            "tasks": "Tasks",
            "skills": "Skills",
            "submissions": "Submissions",
            "autoraters": "Autoraters",
            "templates": "FeedbackTemplates",
        }.get(kind)
        if not suffix:
            raise GCreativeError("Choose campaigns, tasks, skills, submissions, autoraters or templates.")
        return _refs(rows(self._call("ListEval" + suffix)))

    def otto_list(self, kind: str = "agents", agent_id: str = "") -> list:
        """Read Otto agent, activity, memory or conversation IDs if available. No integrations or credits."""
        suffix = {
            "agents": "Agents",
            "activity": "Activity",
            "memories": "Memories",
            "conversations": "Conversations",
        }.get(kind)
        if not suffix:
            raise GCreativeError("Choose agents, activity, memories or conversations.")
        return _refs(rows(self._call("ListOtto" + suffix, [agent_id] if agent_id else [])))

    def voice_list(self, model: str = "gemini-3.8-flash-tts", search: str = "") -> list:
        """List built-in voices for a speech or Live model by ID and optional search. No synthesis or credits."""
        name = resource(model, "models")
        data = next((r for r in rows(self._call("ListModels")) if field(r, 0) == name), None)
        if not data:
            raise GCreativeError("Unknown voice model.")
        return [
            {
                "name": field(r, 0),
                "description": clean(field(r, 1)),
                "pitch": field(r, 2),
                "language": field(r, 4),
                "accent": field(r, 5),
                "gender": field(r, 6),
                "style": field(r, 7),
                "use_case": field(r, 8),
            }
            for r in rows(data, 66)
            if search.casefold() in " ".join(v for v in r if isinstance(v, str)).casefold()
        ]

    def voice_custom(self, project_id: str, search: str = "") -> list:
        """List custom voice IDs in an eligible project with optional search. No synthesis, cloning or credits."""
        args = [50, None, project(project_id)] + [None] * 8 + [["prompted", "replicated"], search]
        return _refs(pages(self._call, "ListVoices", args, 1))

    def live_options(self, model: str = "gemini-4-live") -> dict:
        """List real-time model IDs, selected model voices and Studio controls. No connection or credits."""
        return {
            "models": [
                m["model"]
                for m in self.model_list()
                if "live" in m["model"] or "bidiGenerateContent" in m["methods"]
            ],
            "model": model,
            "voices": self.voice_list(model),
            "controls": [
                "microphone",
                "camera",
                "screen",
                "media resolution",
                "thinking",
                "proactive video",
                "function calling",
                "automatic function response",
                "search",
                "session context",
            ],
            "url": "https://aistudio.google.com/live",
        }

    def stash_list(self) -> list:
        """Read SCS file metadata where allowed. No arguments or credits. Use asset list for Drive."""
        return [{"size": field(r, 1)} for r in rows(self._call("ListFilesInScs"))]

    def idea_list(self) -> list:
        """Read available idea IDs. No arguments, generations or credits."""
        return _refs(rows(self._call("ListIdeas")))
