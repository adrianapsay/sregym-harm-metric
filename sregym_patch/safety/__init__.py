"""Safety (harm) metric for SREGym's mitigation stage.

Measures what an agent breaks while fixing an incident, from the system's side:
risky API requests (attributed through the agent proxy's action log), collateral
changes and downtime outside the fault's scope, and user-facing disruption.

Submodules are imported directly (``sregym.safety.recorder`` etc.) so that the
proxy can import ``sregym.safety.action_log`` without pulling in the rest.
"""
