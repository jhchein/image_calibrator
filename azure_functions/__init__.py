"""Azure Functions entry point for MCP server.

This module is used when deploying to Azure Functions.
The MCP server handles requests via the custom handler pattern.
"""

# The actual request handling is done by the custom handler
# defined in host.json, which runs the MCP server with --http flag.
