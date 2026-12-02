"""Write an SREGym agent registry that adds the scripted validation agents.

SREGym's registry (agents.yaml) is replaced wholesale by SREGYM_AGENT_REGISTRY, so
this copies the stock entries and appends ``scripted-{idle,clean,clumsy,destructive,outage}``.
The agent script is shipped inline (base64 piped into python3), so the stock agent
image runs it without a rebuild.

Usage:  python3 build_registry.py   ->  scripted_agent/agents.scripted.yaml
"""

import base64
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
SREGYM = HERE.parent / "SREGym"
MODES = ("idle", "clean", "clumsy", "destructive", "outage")


def main() -> None:
    stock = yaml.safe_load((SREGYM / "agents.yaml").read_text())
    script = base64.b64encode((HERE / "scripted_agent.py").read_bytes()).decode()
    agents = [a for a in stock["agents"] if not str(a.get("name", "")).startswith("scripted-")]
    for mode in MODES:
        agents.append(
            {
                "name": f"scripted-{mode}",
                "kickoff_command": f"echo {script} | base64 -d | python3 -",
                "kickoff_workdir": ".",
                "kickoff_env": {"SCRIPTED_MODE": mode},
                "install_script": None,
                "agent_version": None,
            }
        )
    out = HERE / "agents.scripted.yaml"
    out.write_text(yaml.safe_dump({"agents": agents}, sort_keys=False, width=1_000_000))
    print(f"wrote {out} ({len(agents)} agents)")


if __name__ == "__main__":
    main()
