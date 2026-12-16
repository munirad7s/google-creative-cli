from .actions import actions


def register(mcp):
    for name, action in actions():
        mcp.tool(name="flow_" + name)(action)
